#!/usr/bin/env python3
"""Client HTTP/HTTPS local pour Phoenix Browser :
- Recherche privée réelle sur DuckDuckGo (HTML + API Instant Answer)
- Support complet YouTube sans pistage (accueil découverte, recherche vidéo, page watch + suggestions)
- Extraction HTML + JSON-LD lisible pour les pages web générales
- Normalisation ASCII propre pour la police bitmap OpenGL de phxc
"""
import gzip
import html as html_mod
import json
import re
import ssl
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from html.parser import HTMLParser

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

PUNCT_MAP = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u00ab": '"',
    "\u00bb": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2026": "...",
    "\u2022": "*",
    "\u00a0": " ",
    "\u0153": "oe",
    "\u0152": "OE",
    "\u00e6": "ae",
    "\u00c6": "AE",
})


def to_clean_ascii(text: str) -> str:
    if not text:
        return ""
    s = html_mod.unescape(str(text)).translate(PUNCT_MAP)
    s = unicodedata.normalize("NFKD", s)
    out = []
    for ch in s:
        if unicodedata.combining(ch):
            continue
        code = ord(ch)
        if ch in ("\n", "\r", "\t"):
            out.append(" ")
        elif 32 <= code <= 126:
            if ch == "<":
                out.append("(")
            elif ch == ">":
                out.append(")")
            else:
                out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def safe_href(url: str) -> str:
    if not url:
        return ""
    u = url.strip().replace("'", "%27").replace('"', "%22").replace("<", "").replace(">", "")
    if u.startswith(("http://", "https://", "phx://")):
        return u
    return ""


def strip_utm_from_url(raw_url: str):
    try:
        parsed = urllib.parse.urlsplit(raw_url)
        if not parsed.query:
            return raw_url, 0
        q_items = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        kept = []
        removed = 0
        for k, v in q_items:
            kl = k.lower()
            if kl.startswith("utm_") or kl in ("fbclid", "gclid", "mc_eid"):
                removed += 1
            else:
                kept.append((k, v))
        if removed == 0:
            return raw_url, 0
        new_q = urllib.parse.urlencode(kept)
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_q, parsed.fragment)), removed
    except Exception:
        return raw_url, 0


def http_get(url: str, send_dnt: bool, timeout: float = 8.0, extra_headers=None):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept-Encoding": "gzip, deflate",
    }
    if send_dnt:
        headers["DNT"] = "1"
        headers["Sec-GPC"] = "1"
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    ctx = ssl.create_default_context()
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            status = getattr(resp, "status", 200) or 200
            final_url = resp.geturl() or url
            raw = resp.read(2_500_000)
            enc = (resp.headers.get("Content-Encoding") or "").lower()
            if "gzip" in enc:
                raw = gzip.decompress(raw)
            elif "deflate" in enc:
                try:
                    raw = zlib.decompress(raw)
                except zlib.error:
                    raw = zlib.decompress(raw, -zlib.MAX_WBITS)
            ctype = resp.headers.get("Content-Type") or "text/html"
            charset = "utf-8"
            m = re.search(r"charset=([A-Za-z0-9_\-]+)", ctype, re.I)
            if m:
                charset = m.group(1)
            try:
                body = raw.decode(charset, errors="replace")
            except LookupError:
                body = raw.decode("utf-8", errors="replace")
            ms = int((time.monotonic() - t0) * 1000)
            kb = max(1, len(raw) // 1024)
            return status, final_url, body, ms, kb, ""
    except urllib.error.HTTPError as e:
        ms = int((time.monotonic() - t0) * 1000)
        try:
            err_raw = e.read(250_000)
            err_body = err_raw.decode("utf-8", errors="replace")
        except Exception:
            err_body = ""
        return int(e.code), url, err_body, ms, 1, f"HTTP {e.code} ({e.reason})"
    except Exception as e:
        ms = int((time.monotonic() - t0) * 1000)
        return 0, url, "", ms, 0, to_clean_ascii(str(e))


def unwrap_ddg_url(href: str) -> str:
    if not href:
        return ""
    h = html_mod.unescape(href).strip()
    if h.startswith("//"):
        h = "https:" + h
    if "duckduckgo.com/l/?" in h or h.startswith("/l/?"):
        qpos = h.find("?")
        if qpos >= 0:
            qs = urllib.parse.parse_qs(h[qpos + 1 :])
            if "uddg" in qs and qs["uddg"]:
                return qs["uddg"][0]
    if h.startswith("/"):
        return "https://duckduckgo.com" + h
    return h


class DDGHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self._in_title = False
        self._in_snippet = False
        self._cur_href = ""
        self._cur_title = []
        self._cur_snippet = []

    def handle_starttag(self, tag, attrs):
        ad = dict(attrs)
        cls = ad.get("class") or ""
        if tag == "a" and "result__a" in cls:
            self._in_title = True
            self._cur_href = unwrap_ddg_url(ad.get("href") or "")
            self._cur_title = []
        elif tag in ("a", "div", "span") and "result__snippet" in cls:
            self._in_snippet = True
            self._cur_snippet = []

    def handle_endtag(self, tag):
        if tag == "a" and self._in_title:
            self._in_title = False
            title = to_clean_ascii("".join(self._cur_title))
            href = safe_href(self._cur_href)
            if title and href and "duckduckgo.com/y.js" not in href:
                self.results.append({"title": title, "url": href, "snippet": ""})
        elif self._in_snippet and tag in ("a", "div", "span"):
            self._in_snippet = False
            snip = to_clean_ascii("".join(self._cur_snippet))
            if snip and self.results and not self.results[-1]["snippet"]:
                self.results[-1]["snippet"] = snip

    def handle_data(self, data):
        if self._in_title:
            self._cur_title.append(data)
        elif self._in_snippet:
            self._cur_snippet.append(data)


def fetch_ddg_search(query: str, ia_mode: str, safe_kp: str, send_dnt: bool):
    q_clean = query.strip()
    if not q_clean:
        html = (
            "<html><body><h1>DuckDuck Search</h1>"
            "<p>Saisissez un terme de recherche dans l'accueil ou la barre d'URL.</p>"
            "<li><a href='phx://home'>Retourner a l'accueil (phx://home)</a></li>"
            "</body></html>"
        )
        return 200, 1, 1, html

    params = {"q": q_clean, "kl": "fr-fr", "kp": safe_kp or "1"}
    ddg_html_url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(params)
    status, _, body, ms, kb, err = http_get(ddg_html_url, send_dnt, timeout=8.0)

    challenge = status == 202 or "anomaly-modal" in (body or "")
    results = []
    if body:
        parser = DDGHTMLParser()
        try:
            parser.feed(body)
            results = parser.results[:18]
        except Exception:
            results = []

    if not results:
        api_url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode(
            {"q": q_clean, "format": "json", "no_html": "1", "no_redirect": "1"}
        )
        st2, _, jbody, ms2, kb2, err2 = http_get(api_url, send_dnt, timeout=6.0)
        if st2 == 200 and jbody:
            status = 200
            ms = ms + ms2
            kb = max(kb, kb2)
            try:
                data = json.loads(jbody)
                if data.get("AbstractText") and data.get("AbstractURL"):
                    results.append({
                        "title": to_clean_ascii(data.get("Heading") or q_clean),
                        "url": safe_href(data["AbstractURL"]),
                        "snippet": to_clean_ascii(data["AbstractText"]),
                    })
                for r in data.get("Results") or []:
                    if r.get("FirstURL") and r.get("Text"):
                        results.append({
                            "title": to_clean_ascii(r["Text"]),
                            "url": safe_href(r["FirstURL"]),
                            "snippet": "",
                        })
                for topic in data.get("RelatedTopics") or []:
                    if isinstance(topic, dict) and topic.get("FirstURL") and topic.get("Text"):
                        results.append({
                            "title": to_clean_ascii(topic["Text"][:95]),
                            "url": safe_href(topic["FirstURL"]),
                            "snippet": to_clean_ascii(topic["Text"]),
                        })
            except Exception:
                pass
        elif status == 0:
            err = err or err2

    q_disp = to_clean_ascii(q_clean)
    mode_lbl = {"images": "Images", "news": "Actualites", "videos": "Videos"}.get(ia_mode, "Web")

    if challenge and not results:
        return 202, ms, kb, (
            "<html><body><h1>DuckDuck Search</h1>"
            "<p>DuckDuckGo demande une verification. Les resultats sont indisponibles.</p>"
            "<li><a href='phx://duckduck'>Retour a la recherche</a></li></body></html>"
        )

    if status == 0 and not results:
        out = (
            f"<html><body><h1>DuckDuck Search : {q_disp} (Hors-ligne)</h1>"
            f"<p>Impossible de contacter DuckDuckGo ({err or 'reseau indisponible'}).</p>"
            "<li><a href='phx://home'>Retourner a l'accueil (phx://home)</a></li>"
            "<li><a href='phx://network'>Consulter le journal reseau (phx://network)</a></li>"
            "</body></html>"
        )
        return 0, ms, 1, out

    lines = [
        "<html><body>",
        f"<h1>DuckDuck Search : {q_disp} ({mode_lbl})</h1>",
        f"<p>{len(results)} resultat(s) Web en direct | HTTP {status} | {ms} ms | Sans pistage</p>",
    ]
    if not results:
        lines.append(f"<p>Aucun resultat direct extrait pour '{q_disp}' (statut HTTP {status}).</p>")
    else:
        for item in results[:16]:
            t = item["title"][:92]
            u = item["url"]
            host = urllib.parse.urlsplit(u).netloc or u
            lines.append(f"<li><a href='{u}'>{t}  [{to_clean_ascii(host)}]</a></li>")
            if item["snippet"]:
                lines.append(f"<p>{item['snippet'][:180]}</p>")

    lines.append("<li><a href='phx://home'>Retourner au tableau de bord double accueil (phx://home)</a></li>")
    lines.append("</body></html>")
    return status or 200, ms, max(1, kb), "".join(lines)


# =============================================================================
# EXTRACTION COMPLETE YOUTUBE (Accueil, Recherche, Page vidéo & Suggestions)
# =============================================================================

def extract_js_json(body: str, var_names):
    decoder = json.JSONDecoder()
    for marker in var_names:
        idx = body.find(marker)
        if idx < 0:
            continue
        brace = body.find("{", idx + len(marker))
        if brace < 0 or (brace - (idx + len(marker))) > 40:
            continue
        try:
            obj, _ = decoder.raw_decode(body, brace)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def yt_text(node) -> str:
    if not node:
        return ""
    if isinstance(node, str):
        return to_clean_ascii(node)
    if isinstance(node, dict):
        if "simpleText" in node:
            return to_clean_ascii(node["simpleText"])
        if "content" in node and isinstance(node["content"], str):
            return to_clean_ascii(node["content"])
        if "runs" in node and isinstance(node["runs"], list):
            return to_clean_ascii("".join(str(r.get("text", "")) for r in node["runs"] if isinstance(r, dict)))
    return ""


def collect_yt_videos_from_tree(obj, out_list, seen_ids, max_count: int = 24):
    if len(out_list) >= max_count:
        return
    if isinstance(obj, dict):
        for rkey in ("videoRenderer", "compactVideoRenderer", "gridVideoRenderer", "playlistVideoRenderer", "reelItemRenderer"):
            if rkey in obj and isinstance(obj[rkey], dict):
                v = obj[rkey]
                vid = v.get("videoId") or ""
                if len(vid) == 11 and vid not in seen_ids:
                    title = yt_text(v.get("title")) or yt_text(v.get("headline"))
                    author = yt_text(v.get("ownerText")) or yt_text(v.get("longBylineText")) or yt_text(v.get("shortBylineText"))
                    length = yt_text(v.get("lengthText"))
                    views = yt_text(v.get("shortViewCountText")) or yt_text(v.get("viewCountText"))
                    if title:
                        seen_ids.add(vid)
                        meta_parts = [p for p in (author, length, views) if p]
                        out_list.append({
                            "id": vid,
                            "title": title,
                            "meta": " * ".join(meta_parts),
                        })
                        if len(out_list) >= max_count:
                            return

        if "lockupViewModel" in obj and isinstance(obj["lockupViewModel"], dict):
            lv = obj["lockupViewModel"]
            vid = lv.get("contentId") or ""
            if len(vid) == 11 and vid not in seen_ids:
                meta_vm = ((lv.get("metadata") or {}).get("lockupMetadataViewModel") or {})
                title = yt_text(meta_vm.get("title"))
                sub_parts = []
                rows = (((meta_vm.get("metadata") or {}).get("contentMetadataViewModel") or {}).get("metadataRows") or [])
                for r in rows[:2]:
                    if isinstance(r, dict):
                        for p in r.get("metadataParts") or []:
                            if isinstance(p, dict):
                                pt = yt_text(p.get("text"))
                                if pt:
                                    sub_parts.append(pt)
                if title:
                    seen_ids.add(vid)
                    out_list.append({
                        "id": vid,
                        "title": title,
                        "meta": " * ".join(sub_parts[:3]),
                    })
                    if len(out_list) >= max_count:
                        return

        for val in obj.values():
            if isinstance(val, (dict, list)):
                collect_yt_videos_from_tree(val, out_list, seen_ids, max_count)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                collect_yt_videos_from_tree(item, out_list, seen_ids, max_count)


def fetch_youtube_page(url: str, send_dnt: bool):
    # Cookie SOCS minimal "Reject All" conforme RGPD pour éviter la page de blocage consent.youtube.com sans pistage
    yt_headers = {"Cookie": "SOCS=CAESEwgDEgk0ODE3Nzk3MjQaAmZyIAEaBgiA_LyaBg"}
    parsed = urllib.parse.urlsplit(url)
    path = parsed.path or "/"
    qs = urllib.parse.parse_qs(parsed.query)

    status, final_url, body, ms, kb, err = http_get(url, send_dnt, timeout=8.0, extra_headers=yt_headers)
    if status == 0 and not body:
        out = (
            "<html><body><h1>YouTube (Hors-ligne)</h1>"
            f"<p>Impossible de joindre YouTube : {err or 'erreur reseau'}.</p>"
            "<li><a href='phx://home'>Retourner a l'accueil (phx://home)</a></li>"
            "</body></html>"
        )
        return 0, ms, 0, out

    init_data = extract_js_json(body, ("var ytInitialData =", "ytInitialData =", 'window["ytInitialData"] ='))
    player_data = extract_js_json(body, ("var ytInitialPlayerResponse =", "ytInitialPlayerResponse ="))

    videos = []
    seen_ids = set()
    if init_data:
        collect_yt_videos_from_tree(init_data, videos, seen_ids, 22)

    # CAS 1 : Page de lecture d'une vidéo (/watch?v=... ou youtu.be/...)
    is_watch = ("watch" in path and "v" in qs) or ("youtu.be" in (parsed.netloc or "").lower() and len(path) > 1)
    if is_watch:
        vd = (player_data or {}).get("videoDetails") or {}
        vtitle = to_clean_ascii(vd.get("title") or "Video YouTube")
        vauthor = to_clean_ascii(vd.get("author") or "Chaine YouTube")
        vviews = to_clean_ascii(vd.get("viewCount") or "")
        vlen_s = int(vd.get("lengthSeconds") or 0)
        mins, secs = divmod(vlen_s, 60)
        dur_str = f"{mins}:{secs:02d}" if vlen_s > 0 else ""
        short_desc = to_clean_ascii((vd.get("shortDescription") or "")[:280])

        lines = [
            "<html><body>",
            f"<h1>{vtitle[:92]}</h1>",
            f"<p>Chaine : {vauthor} | Duree : {dur_str or 'Direct'} | Vues : {vviews or 'N/A'}</p>",
            "<li><a href='phx://play-current-video'>> LIRE CETTE VIDEO MAINTENANT (Lecteur video Phoenix)</a></li>",
        ]
        if short_desc:
            lines.append(f"<p>{short_desc}</p>")
        lines.append("<li><a href='https://www.youtube.com/'>Retour a l'accueil YouTube</a></li>")
        if videos:
            lines.append("<h2>Videos suggerees sur YouTube</h2>")
            for v in videos[:16]:
                label = v["title"][:78] + (f"  [{v['meta'][:42]}]" if v["meta"] else "")
                lines.append(f"<li><a href='https://www.youtube.com/watch?v={v['id']}'>{label}</a></li>")
        lines.append("</body></html>")
        return status or 200, ms, max(1, kb), "".join(lines)

    # CAS 2 : Recherche YouTube (/results?search_query=...)
    search_q = qs.get("search_query", [""])[0].strip()
    if search_q:
        q_disp = to_clean_ascii(search_q)
        lines = [
            "<html><body>",
            f"<h1>YouTube — Recherche : {q_disp}</h1>",
            f"<p>{len(videos)} video(s) trouvee(s) | HTTP {status} | {ms} ms | Sans cookies de pistage</p>",
        ]
        for v in videos[:20]:
            label = v["title"][:78] + (f"  [{v['meta'][:45]}]" if v["meta"] else "")
            lines.append(f"<li><a href='https://www.youtube.com/watch?v={v['id']}'>[Video] {label}</a></li>")
        lines.append("<li><a href='https://www.youtube.com/'>Retour a l'accueil YouTube</a></li>")
        lines.append("</body></html>")
        return status or 200, ms, max(1, kb), "".join(lines)

    # CAS 3 : Accueil YouTube (youtube.com/) — sans historique de pistage, YouTube renvoie un accueil vide ("Try searching").
    # On charge automatiquement une sélection découverte en direct + des rubriques cliquables !
    if not videos:
        disc_url = "https://www.youtube.com/results?search_query=actualites+musique+tech+france"
        st2, _, body2, ms2, kb2, _ = http_get(disc_url, send_dnt, timeout=7.0, extra_headers=yt_headers)
        if st2 == 200 and body2:
            ms += ms2
            kb = max(kb, kb2)
            init2 = extract_js_json(body2, ("var ytInitialData =", "ytInitialData ="))
            if init2:
                collect_yt_videos_from_tree(init2, videos, seen_ids, 18)

    lines = [
        "<html><body>",
        "<h1>YouTube — Accueil & Decouverte (Sans pistage)</h1>",
        f"<p>Utilisez la barre 'Rechercher sur YouTube...' en haut a droite ou choisissez une rubrique ({ms} ms) :</p>",
        "<h2>Rubriques YouTube</h2>",
        "<li><a href='https://www.youtube.com/results?search_query=tendances+france'>Tendances France — Videos populaires</a></li>",
        "<li><a href='https://www.youtube.com/results?search_query=musique+clips+officiels'>Musique & Clips officiels</a></li>",
        "<li><a href='https://www.youtube.com/results?search_query=actualites+france+direct'>Actualites & Directs</a></li>",
        "<li><a href='https://www.youtube.com/results?search_query=sciences+technologie+documentaire'>Sciences, Tech & Documentaires</a></li>",
        "<li><a href='https://www.youtube.com/results?search_query=linux+open+source+programmation'>Linux, Open Source & Programmation</a></li>",
    ]
    if videos:
        lines.append("<h2>Videos en direct sur YouTube</h2>")
        for v in videos[:16]:
            label = v["title"][:78] + (f"  [{v['meta'][:45]}]" if v["meta"] else "")
            lines.append(f"<li><a href='https://www.youtube.com/watch?v={v['id']}'>[Video] {label}</a></li>")

    lines.append("<li><a href='phx://home'>Retourner a l'accueil Phoenix Browser (phx://home)</a></li>")
    lines.append("</body></html>")
    return status or 200, ms, max(1, kb), "".join(lines)


class GenericWebParser(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.title = ""
        self.meta_desc = ""
        self.items = []
        self._skip_depth = 0
        self._in_title = False
        self._cur_tag = ""
        self._cur_href = ""
        self._buf = []
        self._seen_urls = set()
        self._seen_texts = set()

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg", "template"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        ad = dict(attrs)
        if t == "title":
            self._in_title = True
            self._buf = []
        elif t == "meta":
            name = (ad.get("name") or ad.get("property") or "").lower()
            if name in ("description", "og:description", "twitter:description") and not self.meta_desc:
                self.meta_desc = to_clean_ascii(ad.get("content") or "")
            elif name == "og:title" and not self.title:
                self.title = to_clean_ascii(ad.get("content") or "")
        elif t in ("h1", "h2", "h3", "h4", "p", "li", "blockquote"):
            self._flush_block()
            self._cur_tag = "h2" if t in ("h3", "h4") else ("p" if t == "blockquote" else t)
            self._cur_href = ""
            self._buf = []
        elif t == "a":
            raw_h = (ad.get("href") or "").strip()
            if raw_h and not raw_h.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
                abs_u = safe_href(urllib.parse.urljoin(self.base_url, raw_h))
                if abs_u:
                    if not self._cur_tag:
                        self._cur_tag = "a"
                        self._buf = []
                    if not self._cur_href:
                        self._cur_href = abs_u

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg", "template"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t == "title" and self._in_title:
            self._in_title = False
            cand = to_clean_ascii("".join(self._buf))
            if cand:
                self.title = cand
            self._buf = []
        elif t in ("h1", "h2", "h3", "h4", "p", "li", "blockquote"):
            self._flush_block()
        elif t == "a" and self._cur_tag == "a":
            self._flush_block()

    def handle_data(self, data):
        if self._skip_depth > 0:
            return
        if self._in_title or self._cur_tag:
            self._buf.append(data)

    def _flush_block(self):
        if not self._cur_tag:
            return
        txt = to_clean_ascii("".join(self._buf))
        tag = self._cur_tag
        href = self._cur_href
        self._cur_tag = ""
        self._cur_href = ""
        self._buf = []
        if len(txt) < 3 or len(self.items) >= 75:
            return
        key = txt.lower()[:90]
        if key in self._seen_texts:
            return
        if href:
            if href in self._seen_urls and len(txt) < 18:
                return
            self._seen_urls.add(href)
            self._seen_texts.add(key)
            self.items.append(("a", txt[:130], href))
        else:
            self._seen_texts.add(key)
            self.items.append((tag, txt[:200], ""))


def fetch_generic_page(url: str, send_dnt: bool):
    status, final_url, body, ms, kb, err = http_get(url, send_dnt, timeout=8.0)
    host = to_clean_ascii(urllib.parse.urlsplit(final_url).netloc or url)

    if status == 0 and not body:
        out = (
            f"<html><body><h1>Connexion impossible : {host}</h1>"
            f"<p>Erreur reseau : {err or 'serveur injoignable ou hors-ligne'}.</p>"
            "<li><a href='phx://home'>Retourner a l'accueil (phx://home)</a></li>"
            "<li><a href='phx://network'>Voir le journal reseau (phx://network)</a></li>"
            "</body></html>"
        )
        return 0, ms, 0, out

    parser = GenericWebParser(final_url)
    try:
        parser.feed(body[:700_000])
    except Exception:
        pass

    page_title = parser.title or host
    lines = [
        "<html><body>",
        f"<h1>{page_title[:95]}</h1>",
        f"<p>Source : {to_clean_ascii(final_url)[:110]} | HTTP {status} | {ms} ms | {kb} Ko</p>",
    ]

    if parser.meta_desc:
        lines.append(f"<p>{parser.meta_desc[:220]}</p>")

    added = 0
    for tag, txt, href in parser.items:
        if tag == "h1" and txt == page_title:
            continue
        if tag == "a" and href:
            lines.append(f"<li><a href='{href}'>{txt}</a></li>")
            added += 1
        elif tag == "h2":
            lines.append(f"<h2>{txt[:100]}</h2>")
            added += 1
        elif tag == "p":
            lines.append(f"<p>{txt}</p>")
            added += 1
        elif tag == "li":
            lines.append(f"<li>{txt}</li>")
            added += 1
        if added >= 60:
            break

    if added == 0:
        if err:
            lines.append(f"<p>Reponse du serveur : {to_clean_ascii(err)}</p>")
        else:
            lines.append("<p>Cette page utilise principalement un rendu JavaScript dynamique. Utilisez 'Ouvrir externe' si besoin.</p>")

    lines.append("<li><a href='phx://home'>Retourner a l'accueil Phoenix Browser (phx://home)</a></li>")
    lines.append("</body></html>")
    return status, ms, max(1, kb), "".join(lines)


class BookmarkParser(HTMLParser):
    """Lit les signets d'un export HTML sans charger les pages associées."""

    def __init__(self):
        super().__init__()
        self.entries = {}
        self.href = ""
        self.title = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        self.href = ""
        self.title = []
        url = (dict(attrs).get("href") or "").strip()
        if len(url) > 2048 or any(ord(c) < 33 or c in "<>'\"" for c in url):
            return
        try:
            target = urllib.parse.urlsplit(url)
            if target.scheme in ("https", "http") and target.hostname and not target.username:
                self.href = url
        except ValueError:
            pass

    def handle_data(self, data):
        if self.href:
            self.title.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            title = to_clean_ascii("".join(self.title))[:100]
            self.entries.setdefault(self.href, title or urllib.parse.urlsplit(self.href).hostname)
            self.href = ""


def choose_bookmarks(destination):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    dialog = Gtk.FileChooserNative.new("Importer des favoris HTML", None,
                                      Gtk.FileChooserAction.OPEN, "Importer", "Annuler")
    files = Gtk.FileFilter()
    files.set_name("Favoris HTML")
    files.add_mime_type("text/html")
    dialog.add_filter(files)
    if dialog.run() != Gtk.ResponseType.ACCEPT:
        with open(destination, "x", encoding="utf-8"):
            return
    with open(dialog.get_filename(), encoding="utf-8-sig", errors="replace") as source:
        content = source.read(8_388_609)
    if len(content) > 8_388_608:
        raise ValueError("Export HTML trop volumineux")
    parser = BookmarkParser()
    parser.feed(content)
    parser.close()
    with open(destination, "x", encoding="utf-8") as output:
        for index, (url, title) in enumerate(parser.entries.items()):
            if index >= 128:
                break
            output.write(f"<li><a href='{url}'>{title}</a></li>")


def _clamp8(v):
    return max(0, min(255, int(v)))


def _rgb_int(r, g, b):
    return (_clamp8(r) << 16) | (_clamp8(g) << 8) | _clamp8(b)


def _mix(c1, c2, t):
    r1, g1, b1 = (c1 >> 16) & 255, (c1 >> 8) & 255, c1 & 255
    r2, g2, b2 = (c2 >> 16) & 255, (c2 >> 8) & 255, c2 & 255
    return _rgb_int(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def choose_theme_image(destination):
    import os
    import shutil
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, Gtk
    dialog = Gtk.FileChooserDialog(
        title="Choisir une image pour le theme",
        action=Gtk.FileChooserAction.OPEN,
    )
    dialog.add_buttons("Annuler", Gtk.ResponseType.CANCEL, "Appliquer", Gtk.ResponseType.ACCEPT)
    dialog.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
    flt = Gtk.FileFilter()
    flt.set_name("Images (PNG, JPG, WebP, BMP, GIF)")
    for mime in ("image/png", "image/jpeg", "image/webp", "image/bmp", "image/gif"):
        flt.add_mime_type(mime)
    for pat in ("*.png", "*.PNG", "*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.webp", "*.WEBP", "*.bmp", "*.gif"):
        flt.add_pattern(pat)
    dialog.add_filter(flt)
    flt_all = Gtk.FileFilter()
    flt_all.set_name("Tous les fichiers")
    flt_all.add_pattern("*")
    dialog.add_filter(flt_all)
    dialog.present()
    resp = dialog.run()
    fname = dialog.get_filename() or "" if resp in (Gtk.ResponseType.ACCEPT, Gtk.ResponseType.OK) else ""
    dialog.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()
    if not fname:
        return
    pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(fname, 48, 48, False)
    pixels = pix.get_pixels()
    n_ch = pix.get_n_channels()
    rs = gs = bs = cnt = 0
    best_sat = -1.0
    accent = 0xf45b2a
    for i in range(0, len(pixels) - (n_ch - 1), n_ch):
        r = pixels[i]
        g = pixels[i + 1] if n_ch >= 3 else r
        b = pixels[i + 2] if n_ch >= 3 else r
        rs += r
        gs += g
        bs += b
        cnt += 1
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / float(mx) if mx > 30 else 0.0
        if sat > best_sat and 40 < mx < 245:
            best_sat = sat
            accent = _rgb_int(r, g, b)
    avg = _rgb_int(rs // max(1, cnt), gs // max(1, cnt), bs // max(1, cnt))
    ar, ag, ab = (avg >> 16) & 255, (avg >> 8) & 255, avg & 255
    lum = 0.299 * ar + 0.587 * ag + 0.114 * ab
    if lum >= 135:
        bg = _mix(avg, 0xffffff, 0.35)
        chrome = _mix(avg, 0xd8cfc4, 0.25)
        surface = _mix(avg, 0xffffff, 0.65)
        card = _mix(avg, 0xffffff, 0.82)
        border = _mix(avg, 0x000000, 0.20)
        text = 0x241c1a
        muted = 0x6b5c58
    else:
        bg = _mix(avg, 0x0d1016, 0.45)
        chrome = _mix(avg, 0x141922, 0.35)
        surface = _mix(avg, 0x1c222e, 0.25)
        card = _mix(avg, 0x262f3f, 0.20)
        border = _mix(avg, 0xffffff, 0.18)
        text = 0xf2f4f8
        muted = 0xa8b3c7
    label = os.path.basename(fname).replace(",", " ").replace("\n", " ")[:40]
    info, orig_w, orig_h = GdkPixbuf.Pixbuf.get_file_info(fname)
    max_w, max_h = 2560, 1440
    home = os.environ.get("HOME", "")
    wp_dir = os.path.join(home, ".local", "share", "phx_browser") if home else "/tmp"
    os.makedirs(wp_dir, exist_ok=True)
    wp_img = os.path.join(wp_dir, "wallpaper.png")
    if 0 < orig_w <= max_w and 0 < orig_h <= max_h:
        shutil.copy2(fname, wp_img)
    else:
        wp = GdkPixbuf.Pixbuf.new_from_file_at_scale(fname, max_w, max_h, True)
        wp.savev(wp_img, "jpeg", ["quality"], ["92"])
    with open(os.path.join(wp_dir, "wallpaper_path.txt"), "w", encoding="utf-8") as wout:
        wout.write(wp_img)
    tmp_dest = destination + ".tmp"
    with open(tmp_dest, "w", encoding="utf-8") as out:
        out.write(f"{bg},{chrome},{surface},{card},{border},{text},{muted},{accent},{label}")
    os.replace(tmp_dest, destination)


def choose_ovpn_profile(destination):
    import os
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    dialog = Gtk.FileChooserDialog(
        title="Choisir un profil OpenVPN (.ovpn)",
        action=Gtk.FileChooserAction.OPEN,
    )
    dialog.add_buttons("Annuler", Gtk.ResponseType.CANCEL, "Importer", Gtk.ResponseType.ACCEPT)
    dialog.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
    flt = Gtk.FileFilter()
    flt.set_name("Profils OpenVPN (*.ovpn, *.conf)")
    flt.add_pattern("*.ovpn")
    flt.add_pattern("*.conf")
    dialog.add_filter(flt)
    flt_all = Gtk.FileFilter()
    flt_all.set_name("Tous les fichiers")
    flt_all.add_pattern("*")
    dialog.add_filter(flt_all)
    dialog.present()
    resp = dialog.run()
    fname = dialog.get_filename() or "" if resp in (Gtk.ResponseType.ACCEPT, Gtk.ResponseType.OK) else ""
    dialog.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()
    if not fname:
        return
    home = os.environ.get("HOME", "")
    cfg_dir = os.path.join(home, ".local", "share", "phx_browser") if home else "/tmp"
    os.makedirs(cfg_dir, exist_ok=True)
    with open(os.path.join(cfg_dir, "openvpn_profile.txt"), "w", encoding="utf-8") as pf:
        pf.write(fname)
    tmp_dest = destination + ".tmp"
    with open(tmp_dest, "w", encoding="utf-8") as out:
        out.write(os.path.basename(fname))
    os.replace(tmp_dest, destination)


def choose_wg_profile(destination):
    import os
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    dialog = Gtk.FileChooserDialog(
        title="Choisir un profil WireGuard (.conf)",
        action=Gtk.FileChooserAction.OPEN,
    )
    dialog.add_buttons("Annuler", Gtk.ResponseType.CANCEL, "Importer", Gtk.ResponseType.ACCEPT)
    dialog.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
    flt = Gtk.FileFilter()
    flt.set_name("Profils WireGuard (*.conf)")
    flt.add_pattern("*.conf")
    dialog.add_filter(flt)
    flt_all = Gtk.FileFilter()
    flt_all.set_name("Tous les fichiers")
    flt_all.add_pattern("*")
    dialog.add_filter(flt_all)
    dialog.present()
    resp = dialog.run()
    fname = dialog.get_filename() or "" if resp in (Gtk.ResponseType.ACCEPT, Gtk.ResponseType.OK) else ""
    dialog.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()
    if not fname:
        return
    home = os.environ.get("HOME", "")
    cfg_dir = os.path.join(home, ".local", "share", "phx_browser") if home else "/tmp"
    os.makedirs(cfg_dir, exist_ok=True)
    with open(os.path.join(cfg_dir, "wireguard_profile.txt"), "w", encoding="utf-8") as pf:
        pf.write(fname)
    tmp_dest = destination + ".tmp"
    with open(tmp_dest, "w", encoding="utf-8") as out:
        out.write(os.path.basename(fname))
    os.replace(tmp_dest, destination)


def login_hotspot_shield(destination):
    import json
    import os
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    home = os.environ.get("HOME", "")
    cfg_dir = os.path.join(home, ".local", "share", "phx_browser") if home else "/tmp"
    os.makedirs(cfg_dir, exist_ok=True)
    cfg_file = os.path.join(cfg_dir, "hotspot_shield.json")
    saved = {}
    if os.path.exists(cfg_file):
        try:
            saved = json.loads(open(cfg_file, "r", encoding="utf-8").read() or "{}")
        except Exception:
            saved = {}

    dlg = Gtk.Dialog(title="Hotspot Shield VPN — Connexion")
    dlg.set_default_size(380, 210)
    dlg.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
    box = dlg.get_content_area()
    box.set_spacing(8)
    box.set_border_width(12)

    lbl_e = Gtk.Label(label="Adresse email :")
    lbl_e.set_xalign(0.0)
    ent_e = Gtk.Entry()
    ent_e.set_placeholder_text("exemple@domaine.com")
    ent_e.set_text(saved.get("email", ""))

    lbl_p = Gtk.Label(label="Mot de passe :")
    lbl_p.set_xalign(0.0)
    ent_p = Gtk.Entry()
    ent_p.set_visibility(False)
    ent_p.set_placeholder_text("Mot de passe")
    ent_p.set_activates_default(True)

    box.pack_start(lbl_e, False, False, 0)
    box.pack_start(ent_e, False, False, 0)
    box.pack_start(lbl_p, False, False, 0)
    box.pack_start(ent_p, False, False, 0)

    dlg.add_button("Annuler", Gtk.ResponseType.CANCEL)
    if saved.get("connected"):
        dlg.add_button("Deconnexion", Gtk.ResponseType.REJECT)
    btn_ok = dlg.add_button("Connexion", Gtk.ResponseType.ACCEPT)
    btn_ok.set_can_default(True)
    btn_ok.grab_default()
    dlg.show_all()

    resp = dlg.run()
    email = ent_e.get_text().strip()
    pwd = ent_p.get_text()
    dlg.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()

    result = ""
    if resp == Gtk.ResponseType.REJECT:
        try:
            os.remove(cfg_file)
        except OSError:
            pass
        result = "LOGOUT"
    elif resp in (Gtk.ResponseType.ACCEPT, Gtk.ResponseType.OK) and email and "@" in email and pwd:
        fd = os.open(cfg_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"email": email, "password": pwd, "connected": True}, fh)
        result = email
    if result:
        tmp_dest = destination + ".tmp"
        with open(tmp_dest, "w", encoding="utf-8") as out:
            out.write(result)
        os.replace(tmp_dest, destination)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--login-hotspot":
        login_hotspot_shield(sys.argv[2])
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--pick-wg":
        choose_wg_profile(sys.argv[2])
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--pick-ovpn":
        choose_ovpn_profile(sys.argv[2])
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--pick-theme-image":
        choose_theme_image(sys.argv[2])
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--import-bookmarks":
        choose_bookmarks(sys.argv[2])
        return
    if len(sys.argv) < 6:
        sys.exit(2)
    raw_url = sys.argv[1]
    out_html = sys.argv[2]
    out_meta = sys.argv[3]
    send_dnt = sys.argv[4] == "1"
    strip_utm = sys.argv[5] == "1"

    clean_url = raw_url
    utm_removed = 0
    if strip_utm:
        clean_url, utm_removed = strip_utm_from_url(raw_url)

    parsed = urllib.parse.urlsplit(clean_url)
    host = (parsed.netloc or "").lower()
    qs = urllib.parse.parse_qs(parsed.query)

    if "duckduckgo.com" in host and ("q" in qs or parsed.path in ("", "/", "/html", "/html/")):
        q = qs.get("q", [""])[0]
        ia = qs.get("ia", ["web"])[0]
        kp = qs.get("kp", ["1"])[0]
        status, ms, kb, doc_html = fetch_ddg_search(q, ia, kp, send_dnt)
    elif "youtube.com" in host or "youtu.be" in host:
        status, ms, kb, doc_html = fetch_youtube_page(clean_url, send_dnt)
    else:
        status, ms, kb, doc_html = fetch_generic_page(clean_url, send_dnt)

    with open(out_html, "w", encoding="utf-8") as fh:
        fh.write(doc_html)
    with open(out_meta, "w", encoding="utf-8") as fm:
        fm.write(f"{status}|{ms}|{kb}|{utm_removed}")


if __name__ == "__main__":
    main()
