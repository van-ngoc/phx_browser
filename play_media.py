#!/usr/bin/env python3
"""Vue WebKit enfant du canevas GLFW de Phoenix, sous X11/XWayland."""
import json
import os
import ipaddress
import socket
import struct
import subprocess
import sys
from urllib.parse import quote_plus, urlsplit


# Une ouverture de menu brève ne doit pas interrompre le décodage.
MEDIA_SCHEDULING = """
(() => {
    // Laisser les images principales prioritaires. Décoder les miniatures
    // différées sans bloquer la présentation des autres éléments.
    document.addEventListener('DOMContentLoaded', () => {
        for (const image of document.querySelectorAll('img[loading="lazy"]:not([decoding])')) {
            if (!image.complete && image.fetchPriority !== 'high') image.decoding = 'async';
        }
    }, {once: true});
    const suspended = new Map();
    let timer;
    function suspend(media) {
        if (media.paused || media.ended || media.srcObject ||
            media === document.pictureInPictureElement ||
            !Number.isFinite(media.duration)) return;
        suspended.set(media, media.currentSrc);
        media.pause();
    }
    function update() {
        clearTimeout(timer);
        if (document.hidden) {
            timer = setTimeout(() => {
                if (document.hidden) document.querySelectorAll('video,audio').forEach(suspend);
            }, 2000);
            return;
        }
        for (const [media, source] of suspended) {
            if (media.isConnected && media.currentSrc === source && media.paused && !media.ended)
                media.play().catch(() => {});
        }
        suspended.clear();
    }
    document.addEventListener('visibilitychange', update);
    document.addEventListener('playing', () => { if (document.hidden) update(); }, true);
    window.addEventListener('pagehide', () => { clearTimeout(timer); suspended.clear(); });
})();
"""


def update(pid, args):
    address = f"\0phoenix-webkit-{os.getuid()}-{pid}"
    if args in (["--sites"], ["--screenshot"]):
        payload_cmd = args[0][2:].encode()
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            try:
                sender.sendto(payload_cmd, address)
            except (ConnectionRefusedError, FileNotFoundError):
                return 1
        return 0
    if args in (["--back"], ["--forward"]):
        payload_cmd = args[0][2:].encode()
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.bind(f"\0phoenix-nav-{os.getpid()}")
            sender.settimeout(0.4)
            try:
                sender.sendto(payload_cmd, address)
                resp, _ = sender.recvfrom(16)
                return 0 if resp == b"1" else 1
            except (ConnectionRefusedError, FileNotFoundError, socket.timeout, OSError):
                return 1
    tabs = {}
    for i in range(0, len(args), 4):
        key, revision, visible, url = args[i:i+4]
        target = urlsplit(url)
        # Les moteurs ajoutés dans les paramètres utilisent uniquement HTTPS.
        if not target.hostname or target.username is not None or (
            target.scheme != "https" and not (
                target.scheme == "http" and target.hostname in (
                    "youtube.com", "www.youtube.com", "m.youtube.com",
                    "music.youtube.com", "youtu.be", "www.youtu.be"
                )
            )
        ):
            return 1
        tabs[key] = (visible == "1", url, revision)

    # Le socket disparaît avec le processus. Aucun fichier partagé entre sessions.
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
        settings = os.environ.get("PHX_FORMS", "00000")
        appearance = os.environ.get("PHX_APPEARANCE", "0,100,0")
        transfers = [os.environ.get("PHX_FOLDER", ""), os.environ.get("PHX_DOWNLOADS", "")]
        data = json.dumps([os.environ.get("PHX_SHIELD", "1") == "1", settings, tabs, appearance, transfers,
                           os.environ.get("PHX_LANGUAGE", "1,fr,fr-FR,en-US,en"),
                           os.environ.get("PHX_PERMS", "000000000|11|"),
                           os.environ.get("PHX_CUTOUT", ""),
                           os.environ.get("PHX_LAYOUT", "0,0,0")]).encode()
        try:
            sender.sendto(data, address)
        except (ConnectionRefusedError, FileNotFoundError):
            if not tabs:
                return 0
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
                receiver.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
                receiver.bind(address)
                sender.sendto(data, address)
                process = subprocess.Popen(
                    [sys.executable, __file__, "--serve", str(pid), str(receiver.fileno())],
                    pass_fds=(receiver.fileno(),), stdout=subprocess.PIPE)
                return 0 if process.stdout.readline() == b"ready\n" else 1
    return 0


def set_web_scheme(settings, scheme):
    # Ce processus ne dessine que les vues WebKit. Ne pas modifier le bureau.
    if scheme == 0:
        settings.reset_property("gtk-theme-name")
        settings.reset_property("gtk-application-prefer-dark-theme")
    else:
        settings.props.gtk_theme_name = "Adwaita"
        settings.props.gtk_application_prefer_dark_theme = scheme == 2


# Monde JavaScript isolé de la page, partagé avec le gestionnaire multimédia.
ACCESS_INPUT = """
(() => {
    let origin, speed = 0, frame;
    function stop() {
        origin = undefined;
        cancelAnimationFrame(frame);
    }
    function scroll() {
        window.scrollBy(0, speed);
        frame = requestAnimationFrame(scroll);
    }
    document.addEventListener('mousedown', e => {
        if (origin !== undefined) { stop(); return; }
        if (!e.isTrusted || e.button !== 1 || !(globalThis.phxAccess & 4) ||
            e.target.closest('a,button,input,textarea,select,[contenteditable],video,audio')) return;
        e.preventDefault();
        origin = e.clientY;
        speed = 0;
        frame = requestAnimationFrame(scroll);
    });
    document.addEventListener('mousemove', e => {
        if (origin !== undefined && e.isTrusted)
            speed = Math.trunc((e.clientY - origin) / 12);
    });
    window.addEventListener('blur', stop);
    window.addEventListener('pagehide', stop);
    window.addEventListener('phx-access', stop);
    document.addEventListener('keydown', e => {
        if (!e.isTrusted) return;
        stop();
        if (!(globalThis.phxAccess & 2) || e.repeat || e.defaultPrevented ||
            !['MediaPlayPause','MediaPlay','MediaPause'].includes(e.key)) return;
        const items = [...document.querySelectorAll('video,audio')];
        const player = items.find(m => !m.paused) || items[0];
        if (!player) return;
        e.preventDefault();
        if (e.key === 'MediaPlay' || (e.key === 'MediaPlayPause' && player.paused))
            player.play().catch(() => {});
        else player.pause();
    });
})();
"""


def access_css(flags, mode, palette):
    css = []
    if flags & 8:
        css.append("html { overflow: scroll !important; scrollbar-width: auto !important; }")
    if flags & 16:
        css.append("a[href] { text-decoration-line: underline !important; }")
    if not flags & 32:
        css.append("* { scroll-behavior: auto !important; }")
    if (flags & 64) and mode == 1:
        css.append("""
            :root, html, body {
                background-color: #161a22 !important;
                color: #e2e7f0 !important;
                color-scheme: dark !important;
            }
            main, article, section, header, footer, nav, aside, div, table, tr, td, th, ul, ol, li, form, fieldset {
                background-color: #161a22 !important;
                color: #e2e7f0 !important;
                border-color: #2c3444 !important;
            }
            input, textarea, select, button {
                background-color: #202634 !important;
                color: #eef2f8 !important;
                border-color: #384358 !important;
            }
            a[href], a[href] * { color: #7cb7ff !important; }
        """)
    if mode == 0:
        fg, bg, link = "CanvasText", "Canvas", "LinkText"
    elif mode == 2:
        fg, bg, link = [("white", "black", "cyan"), ("black", "white", "blue"),
                        ("yellow", "black", "cyan")][palette]
    else:
        return "\n".join(css)
    css.append(f"""
        html, body, input, button, select, textarea {{
            background-color: {bg} !important;
        }}
        body :where(*):not(input,button,select,textarea) {{
            background-color: transparent !important;
        }}
        html, body, body * {{ color: {fg} !important; text-shadow: none !important; }}
        a[href], a[href] * {{ color: {link} !important; }}
    """)
    return "\n".join(css)


def apply_access(view, webkit, options):
    if getattr(view, "access_options", None) == options:
        return
    flags, size, family, mode, palette = options
    settings = view.get_settings()
    if not hasattr(view, "original_font"):
        view.original_font = settings.get_default_font_family()
    settings.set_default_font_family((view.original_font, "serif", "sans-serif", "monospace")[family])
    settings.set_default_font_size(size)
    settings.set_zoom_text_only(bool(flags & 1))
    settings.set_enable_smooth_scrolling(bool(flags & 32))
    manager = view.get_user_content_manager()
    if getattr(view, "access_sheet", None):
        manager.remove_style_sheet(view.access_sheet)
        view.access_sheet = None
    css = access_css(flags, mode, palette)
    if css:
        view.access_sheet = webkit.UserStyleSheet.new(
            css, webkit.UserContentInjectedFrames.ALL_FRAMES, webkit.UserStyleLevel.USER, None, None)
        manager.add_style_sheet(view.access_sheet)
    config = f"globalThis.phxAccess = {flags};"
    if hasattr(view, "access_script"):
        manager.remove_script(view.access_script)
        view.evaluate_javascript(config + "window.dispatchEvent(new Event('phx-access'));",
                                 -1, "phoenix-media", None, None, None)
    view.access_script = webkit.UserScript.new_for_world(
        config, webkit.UserContentInjectedFrames.TOP_FRAME,
        webkit.UserScriptInjectionTime.START, "phoenix-media", None, None)
    manager.add_script(view.access_script)
    view.access_options = options


def apply_languages(context, config):
    spell, *languages = config.split(",")
    context.set_preferred_languages(languages)
    dictionaries = [tag.replace("-", "_") for tag in languages]
    context.set_spell_checking_languages(dictionaries)
    context.set_spell_checking_enabled(spell == "1")


PERM_KEYS = (
    "location", "camera", "device_apps", "local_network",
    "microphone", "speaker", "notifications", "autoplay", "vr",
)


def is_private_host(hostname):
    if not hostname:
        return False
    h = hostname.lower().strip("[]")
    if h in ("localhost", "localhost.localdomain") or h.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return False


class SitePermissions:
    def __init__(self, webkit, gtk):
        self.webkit = webkit
        self.gtk = gtk
        self.defaults = "000000000"
        self.block_popups = True
        self.warn_extensions = True
        self.rules = {}

    def configure(self, raw):
        parts = (raw or "000000000|11|").split("|", 2)
        if len(parts) >= 1 and len(parts[0]) == 9 and set(parts[0]) <= set("012"):
            self.defaults = parts[0]
        if len(parts) >= 2 and len(parts[1]) >= 2:
            self.block_popups = parts[1][0] == "1"
            self.warn_extensions = parts[1][1] == "1"
        rules = {}
        if len(parts) == 3 and parts[2]:
            for entry in parts[2].split(";"):
                items = entry.split(",")
                if len(items) == 3 and items[2] in ("0", "1", "2"):
                    rules[(items[0].lower(), items[1])] = int(items[2])
        self.rules = rules

    def policy_for(self, host, perm_name):
        h = (host or "").lower()
        if h:
            if (h, perm_name) in self.rules:
                return self.rules[(h, perm_name)]
            if h.startswith("www.") and (h[4:], perm_name) in self.rules:
                return self.rules[(h[4:], perm_name)]
        if perm_name in PERM_KEYS:
            return int(self.defaults[PERM_KEYS.index(perm_name)])
        return 0

    def autoplay_policy(self, host=""):
        code = self.policy_for(host, "autoplay") if host else int(self.defaults[7])
        if code == 1:
            return self.webkit.AutoplayPolicy.ALLOW
        if code == 2:
            return self.webkit.AutoplayPolicy.DENY
        return self.webkit.AutoplayPolicy.ALLOW_WITHOUT_SOUND

    def ask_user(self, title, detail):
        box = self.gtk.MessageDialog(text=title, modal=True)
        box.format_secondary_text(detail)
        box.add_button("Refuser", self.gtk.ResponseType.REJECT)
        box.add_button("Autoriser", self.gtk.ResponseType.ACCEPT)
        ans = box.run() == self.gtk.ResponseType.ACCEPT
        box.destroy()
        return ans

    def on_permission_request(self, view, request):
        host = urlsplit(view.get_uri() or "").hostname or "ce site"
        wk = self.webkit
        kinds = []
        label = "accéder à une fonctionnalité protégée"
        if isinstance(request, wk.GeolocationPermissionRequest):
            kinds, label = ["location"], "accéder à votre localisation"
        elif isinstance(request, wk.UserMediaPermissionRequest):
            if wk.user_media_permission_is_for_video_device(request):
                kinds.append("camera")
            if wk.user_media_permission_is_for_audio_device(request):
                kinds.append("microphone")
            if not kinds:
                kinds.append("camera")
            label = "utiliser votre caméra ou microphone"
        elif isinstance(request, wk.DeviceInfoPermissionRequest):
            kinds, label = ["speaker"], "lister vos haut-parleurs et périphériques audio/vidéo"
        elif isinstance(request, wk.NotificationPermissionRequest):
            kinds, label = ["notifications"], "afficher des notifications"
        elif hasattr(wk, "XRPermissionRequest") and isinstance(request, wk.XRPermissionRequest):
            kinds, label = ["vr"], "utiliser un casque de réalité virtuelle (WebXR)"
        else:
            request.deny()
            return True

        codes = [self.policy_for(host, k) for k in kinds]
        if 2 in codes:
            request.deny()
        elif all(c == 1 for c in codes):
            request.allow()
        elif self.ask_user(f"Autorisation demandée par {host}", f"Autoriser {host} à {label} ?"):
            request.allow()
        else:
            request.deny()
        return True

    def decide_navigation(self, view, decision, kind, downloads):
        wk = self.webkit
        current_host = urlsplit(view.get_uri() or "").hostname or ""
        if kind == wk.PolicyDecisionType.NEW_WINDOW_ACTION:
            nav = decision.get_navigation_action()
            allowed_exc = self.rules.get((current_host.lower(), "popups")) == 1
            if self.block_popups and not allowed_exc and not nav.is_user_gesture():
                decision.ignore()
                return True
            target_uri = nav.get_request().get_uri()
            if target_uri.startswith(("https://", "http://")):
                decision.ignore()
                view.load_uri(target_uri)
                return True
            return False

        if kind == wk.PolicyDecisionType.NAVIGATION_ACTION:
            nav = decision.get_navigation_action()
            target_uri = nav.get_request().get_uri()
            if target_uri.startswith("phx://"):
                decision.ignore()
                if getattr(self, "on_phx_link", None) is not None:
                    self.on_phx_link(view, target_uri)
                return True
            uri = nav.get_request().get_uri() or ""
            parsed = urlsplit(uri)
            scheme = (parsed.scheme or "").lower()
            target_host = parsed.hostname or ""

            # Applications et services de l'appareil (mailto:, tel:, schémas externes)
            if scheme and scheme not in ("http", "https", "about", "data", "blob", "javascript"):
                app_pol = self.policy_for(current_host, "device_apps")
                if app_pol == 2:
                    decision.ignore()
                    return True
                if scheme != "mailto":
                    decision.ignore()
                    if nav.is_user_gesture() and (
                        app_pol == 1 or self.ask_user("Ouvrir une application de l'appareil ?", uri[:160])
                    ):
                        from gi.repository import Gio, GLib
                        try:
                            Gio.AppInfo.launch_default_for_uri(uri, None)
                        except GLib.Error:
                            pass
                    return True

            # Appareils du réseau local : site public accédant au LAN privé / localhost
            if current_host and target_host and not is_private_host(current_host) and is_private_host(target_host):
                lan_pol = self.policy_for(current_host, "local_network")
                if lan_pol == 2 or (
                    lan_pol == 0 and not self.ask_user(
                        "Accès au réseau local détecté",
                        f"Autoriser {current_host} à contacter {target_host} sur votre réseau local ?",
                    )
                ):
                    decision.ignore()
                    return True

            # Avertissement d'installation d'extensions (.xpi / .crx)
            path_low = (parsed.path or "").lower()
            if path_low.endswith((".xpi", ".crx")) and self.warn_extensions:
                if self.rules.get((current_host.lower(), "extensions")) != 1:
                    decision.ignore()
                    warn = self.gtk.MessageDialog(
                        text="Installation d'extension bloquée par Phoenix",
                        buttons=self.gtk.ButtonsType.CLOSE,
                        modal=True,
                    )
                    warn.format_secondary_text(
                        f"{current_host or target_host} a tenté de proposer une extension ({os.path.basename(path_low)}). "
                        "Phoenix désactive l'exécution d'extensions tierces pour préserver l'isolation Zero-GC."
                    )
                    warn.run()
                    warn.destroy()
                    return True

        handled = downloads.decide(view, decision, kind)
        if not handled and kind == wk.PolicyDecisionType.NAVIGATION_ACTION and hasattr(decision, "use_with_policies"):
            target_h = urlsplit(decision.get_navigation_action().get_request().get_uri() or "").hostname or ""
            decision.use_with_policies(wk.WebsitePolicies(autoplay=self.autoplay_policy(target_h)))
            return True
        return handled


def serve(pid, fd):
    import cairo
    from Xlib import X, display
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkX11", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GdkX11, Gio, GLib, Gtk, WebKit2

    channel = socket.socket(fileno=fd)
    x = display.Display()
    root = x.screen().root
    clients = root.get_full_property(x.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType)
    parent = None
    for xid in clients.value:
        candidate = x.create_resource_object("window", int(xid))
        owner = candidate.get_full_property(x.intern_atom("_NET_WM_PID"), X.AnyPropertyType)
        if owner and owner.value[0] == pid:
            parent = candidate
            break
    if parent is None:
        raise RuntimeError(f"Fenêtre X11 de Phoenix introuvable (PID {pid})")

    from download_handler import Downloads
    context = WebKit2.WebContext.new_ephemeral()
    downloads = Downloads(context)
    site_perms = SitePermissions(WebKit2, Gtk)
    # Cache partagé en mémoire, détruit à la fermeture de la dernière vue.
    context.set_cache_model(WebKit2.CacheModel.WEB_BROWSER)
    active_languages = None
    active_cutout = ""
    active_layout = "0,0,0"
    views = {}

    # Marges du contenu Phoenix, en pixels de la fenêtre cliente.
    left, top, right, bottom = 20, 134, 20, 50
    parent.change_attributes(event_mask=X.StructureNotifyMask)
    geometry = parent.get_geometry()
    size_file = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "phx-win-size.txt")
    nav_file = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "phx-nav.txt")
    title_file = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "phx-title.txt")
    open_file = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "phx-open.txt")

    def on_phx_link(src_view, phx_url):
        for k, (_pw, v, _h) in views.items():
            if v is src_view:
                try:
                    with open(open_file, "w", encoding="utf-8") as fh:
                        fh.write(f"{k},{phx_url}")
                except OSError:
                    pass
                break

    site_perms.on_phx_link = on_phx_link

    def render_wallpaper_html(page_url):
        home_dir = os.environ.get("HOME", "")
        wp_png = os.path.join(home_dir, ".local", "share", "phx_browser", "wallpaper.png") if home_dir else "/tmp/wallpaper.png"
        bg_css = f"url('file://{wp_png}') center/cover no-repeat fixed" if os.path.exists(wp_png) else "#12151b"
        base_css = (
            f"body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
            f"font-family:system-ui,-apple-system,sans-serif;background:{bg_css};color:#f4f6fa;}}"
            ".card{background:rgba(18,21,27,0.74);backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,0.16);"
            "border-radius:16px;padding:34px 38px;max-width:560px;width:90%;text-align:center;box-shadow:0 18px 50px rgba(0,0,0,0.45);}"
            ".badge{width:62px;height:62px;border-radius:14px;background:#f45b2a;color:#fff;font-weight:700;"
            "font-size:20px;display:inline-flex;align-items:center;justify-content:center;margin-bottom:14px;}"
            "h1{margin:0 0 6px;font-size:26px;} p.sub{margin:0 0 22px;color:#cbd5e1;font-size:14px;}"
            ".row{display:flex;gap:8px;} input{flex:1;padding:12px 14px;border-radius:10px;border:1px solid #f45b2a;"
            "background:rgba(15,18,24,0.9);color:#fff;font-size:15px;outline:none;}"
            "button.go{padding:12px 20px;border-radius:10px;border:none;background:#f45b2a;color:#fff;font-weight:700;cursor:pointer;}"
            ".tabs{display:flex;gap:8px;justify-content:center;margin-top:14px;flex-wrap:wrap;}"
            ".tab{padding:7px 14px;border-radius:8px;background:rgba(255,255,255,0.08);border:1px solid rgba(255,255,255,0.15);"
            "color:#e2e8f0;cursor:pointer;font-size:13px;} .tab.active{border-color:#f45b2a;color:#fff;background:rgba(244,91,42,0.22);}"
            ".grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:10px;text-align:left;}"
            "a.ql{display:block;padding:14px 16px;border-radius:10px;background:rgba(255,255,255,0.08);"
            "border:1px solid rgba(255,255,255,0.15);color:#fff;text-decoration:none;}"
            "a.ql:hover{border-color:#f45b2a;background:rgba(244,91,42,0.18);} a.ql small{display:block;color:#cbd5e1;margin-top:4px;}"
        )
        if page_url == "phx://home":
            links = [
                ("Parametres", "phx://settings"),
                ("Favoris", "phx://bookmarks"),
                ("Historique", "phx://history"),
                ("Telechargements", "phx://downloads"),
                ("Themes", "phx://themes"),
                ("Extensions", "phx://addons"),
            ]
            items = "".join(f"<a class='ql' href='{u}'><b>{t}</b><small>{u}</small></a>" for t, u in links)
            return f"<!doctype html><html><head><meta charset='utf-8'><title>Phoenix Browser</title><style>{base_css}</style></head><body><div class='card'><div class='badge'>P</div><h1>Phoenix Browser</h1><p class='sub'>phx://home &bull; Local &amp; Zero-GC</p><div class='grid'>{items}</div></div></body></html>"
        return (
            f"<!doctype html><html><head><meta charset='utf-8'><title>DuckDuckGo</title><style>{base_css}</style></head>"
            "<body><div class='card'><div class='badge'>DDG</div><h1>DuckDuckGo</h1>"
            "<p class='sub'>Recherche Web &bull; Sans suivi publicitaire</p>"
            "<form class='row' onsubmit='event.preventDefault();let q=document.getElementById(\"q\").value.trim();if(!q)return;"
            "if(q.startsWith(\"http://\")||q.startsWith(\"https://\"))location.href=q;"
            "else if(q.includes(\".\")&&!q.includes(\" \"))location.href=\"https://\"+q;"
            "else location.href=\"https://duckduckgo.com/?q=\"+encodeURIComponent(q)+(window._ia?\"&ia=\"+window._ia:\"\");'>"
            "<input id='q' placeholder='Rechercher avec DuckDuckGo ou saisir une URL...' autofocus>"
            "<button class='go' type='submit'>GO</button></form>"
            "<div class='tabs'>"
            "<button class='tab active' type='button' onclick='window._ia=\"web\";sel(this)'>Web</button>"
            "<button class='tab' type='button' onclick='window._ia=\"images\";sel(this)'>Images</button>"
            "<button class='tab' type='button' onclick='window._ia=\"news\";sel(this)'>Actualites</button>"
            "<button class='tab' type='button' onclick='window._ia=\"videos\";sel(this)'>Videos</button>"
            "</div><script>function sel(b){document.querySelectorAll('.tab').forEach(x=>x.classList.remove('active'));b.classList.add('active');}</script>"
            "</div></body></html>"
        )

    def write_nav_state(tab_key=None, src_view=None):
        try:
            if src_view is None:
                for k, (pw, v, _h) in views.items():
                    if getattr(pw, "last_visible", False):
                        tab_key, src_view = k, v
                        break
            elif tab_key is None:
                for k, (_pw, v, _h) in views.items():
                    if v is src_view:
                        tab_key = k
                        break
            if src_view is not None and tab_key is not None:
                cb = 1 if src_view.can_go_back() else 0
                cf = 1 if src_view.can_go_forward() else 0
                cur_uri = src_view.get_uri() or ""
                if cur_uri.startswith("file://"):
                    cur_uri = ""
                cur_title = (src_view.get_title() or "").replace("\n", " ").replace("\r", " ").strip()
                with open(nav_file, "w", encoding="utf-8") as fh:
                    fh.write(f"{tab_key},{cb},{cf},{cur_uri}")
                with open(title_file, "w", encoding="utf-8") as fh:
                    fh.write(f"{tab_key},{cur_title}")
        except Exception:
            pass

    def write_size():
        try:
            with open(size_file, "w", encoding="utf-8") as fh:
                fh.write(f"{int(geometry.width)},{int(geometry.height)}")
        except OSError:
            pass

    write_size()

    def content_bounds(bounds):
        try:
            dt_h, rw, rh = map(int, active_layout.split(","))
        except ValueError:
            dt_h, rw, rh = 0, 0, 0
        t_cur = top + (36 if rw > 0 else 0)
        b_cur = bottom + dt_h
        if dt_h > 0:
            # Le canevas GLFW/DevTools est dans 0..1280x0..800 : DevTools commence à y=524.
            b_cur = max(b_cur, bounds.height - 522)
        avail_w = max(1, bounds.width - left - right)
        avail_h = max(1, bounds.height - t_cur - b_cur)
        if rw > 0 and rh > 0:
            vw = min(avail_w, rw)
            vh = min(avail_h, rh)
            vx = left + max(0, (avail_w - vw) // 2)
            return vx, t_cur, max(1, vw), max(1, vh)
        return left, t_cur, avail_w, avail_h

    def content_size(bounds):
        _, _, w_c, h_c = content_bounds(bounds)
        return w_c, h_c

    def apply_cutout(panel):
        native = panel.get_window()
        if native is None or native.is_destroyed():
            return
        dpy = Gdk.Display.get_default()
        dpy.error_trap_push()
        try:
            if not active_cutout:
                native.shape_combine_region(None, 0, 0)
                return
            vx, vy, w_p, h_p = content_bounds(geometry)
            region = cairo.Region(cairo.RectangleInt(0, 0, w_p, h_p))
            for part in active_cutout.split(";"):
                if not part:
                    continue
                try:
                    rx, ry, rw, rh = map(int, part.split(","))
                except ValueError:
                    continue
                lx, ly = rx - vx, ry - vy
                x0 = max(0, lx)
                y0 = max(0, ly)
                x1 = min(w_p, lx + rw)
                y1 = min(h_p, ly + rh)
                if x1 > x0 and y1 > y0:
                    region.subtract(cairo.RectangleInt(x0, y0, x1 - x0, y1 - y0))
            native.shape_combine_region(region, 0, 0)
        finally:
            dpy.error_trap_pop_ignored()

    def resize_views(*_):
        nonlocal geometry
        if not os.path.exists(f"/proc/{pid}"):
            Gtk.main_quit()
            return False
        resized = False
        while x.pending_events():
            event = x.next_event()
            if event.type == X.DestroyNotify:
                Gtk.main_quit()
                return False
            if event.type == X.ConfigureNotify:
                geometry = event
                resized = True
        if resized:
            write_size()
        dpy = Gdk.Display.get_default()
        dpy.error_trap_push()
        try:
            for panel, _, _host in views.values():
                native = panel.get_window()
                if native is not None and not native.is_destroyed():
                    vx, vy, vw, vh = content_bounds(geometry)
                    panel.resize(vw, vh)
                    native.move(vx, vy)
                    apply_cutout(panel)
        finally:
            dpy.error_trap_pop_ignored()
        return True

    preferences = [False] * 5

    def copy_to_clipboard(text):
        if not text:
            return
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(text, -1)
        cb.store()

    def run_js(view, script, on_done=None):
        def _cb(src, res):
            try:
                val = src.run_javascript_finish(res)
                if on_done is not None:
                    js_val = val.get_js_value() if hasattr(val, "get_js_value") else None
                    on_done(js_val.to_string() if js_val is not None else "")
            except Exception:
                if on_done is not None:
                    on_done("")
        view.run_javascript(script, None, _cb if on_done is not None else None)

    def open_media_selector(view):
        extract_js = """
        (() => {
            const sel = (window.getSelection ? window.getSelection().toString() : '') || '';
            const seen = new Set();
            const items = [];
            const push = (type, url, label) => {
                if (!url || seen.has(type + '|' + url)) return;
                seen.add(type + '|' + url);
                items.push({type, url, label: (label || '').trim()});
            };
            document.querySelectorAll('img').forEach(e => push('image', e.currentSrc || e.src, e.alt || e.title || 'Image'));
            document.querySelectorAll('video').forEach(e => {
                push('video', e.currentSrc || e.src, e.title || 'Video');
                e.querySelectorAll('source').forEach(s => push('video', s.src, e.title || 'Video'));
            });
            document.querySelectorAll('audio').forEach(e => {
                push('audio', e.currentSrc || e.src, e.title || 'Son');
                e.querySelectorAll('source').forEach(s => push('audio', s.src, e.title || 'Son'));
            });
            return JSON.stringify({selection: sel, items});
        })()
        """

        def _show(raw):
            try:
                data = json.loads(raw or "{}")
            except Exception:
                data = {}
            sel_text = data.get("selection", "") or ""
            items = data.get("items", []) or []

            dlg = Gtk.Dialog(title="Sélectionner textes, images, vidéos et sons", flags=Gtk.DialogFlags.DESTROY_WITH_PARENT)
            dlg.set_default_size(760, 480)
            box = dlg.get_content_area()
            box.set_spacing(8)
            box.set_border_width(10)

            filter_bar = Gtk.Box(spacing=6)
            active_filter = ["all"]
            store = Gtk.ListStore(bool, str, str, str)

            def refill(kind):
                active_filter[0] = kind
                store.clear()
                for it in items:
                    t = it.get("type", "")
                    if kind == "all" or t == kind:
                        store.append([False, t, it.get("label", ""), it.get("url", "")])

            for lbl, key in [("Tout", "all"), ("Images", "image"), ("Vidéos", "video"), ("Son", "audio")]:
                btn = Gtk.Button(label=lbl)
                btn.connect("clicked", lambda _b, k=key: refill(k))
                filter_bar.pack_start(btn, False, False, 0)
            box.pack_start(filter_bar, False, False, 0)

            if sel_text:
                lbl_sel = Gtk.Label(label="Texte sélectionné :")
                lbl_sel.set_xalign(0.0)
                box.pack_start(lbl_sel, False, False, 0)
                tv = Gtk.TextView()
                tv.get_buffer().set_text(sel_text)
                tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
                sw_txt = Gtk.ScrolledWindow()
                sw_txt.set_min_content_height(70)
                sw_txt.add(tv)
                box.pack_start(sw_txt, False, True, 0)

            tree = Gtk.TreeView(model=store)
            r_tog = Gtk.CellRendererToggle()
            def _on_tog(_cell, path):
                store[path][0] = not store[path][0]
            r_tog.connect("toggled", _on_tog)
            tree.append_column(Gtk.TreeViewColumn("Sel.", r_tog, active=0))
            tree.append_column(Gtk.TreeViewColumn("Type", Gtk.CellRendererText(), text=1))
            tree.append_column(Gtk.TreeViewColumn("Libellé", Gtk.CellRendererText(), text=2))
            col_url = Gtk.TreeViewColumn("URL", Gtk.CellRendererText(), text=3)
            col_url.set_expand(True)
            tree.append_column(col_url)
            refill("all")

            sw = Gtk.ScrolledWindow()
            sw.set_vexpand(True)
            sw.add(tree)
            box.pack_start(sw, True, True, 0)

            actions_bar = Gtk.Box(spacing=6)
            btn_all = Gtk.Button(label="Tout cocher")
            btn_none = Gtk.Button(label="Tout décocher")
            btn_copy_txt = Gtk.Button(label="Copier le texte")
            btn_copy_urls = Gtk.Button(label="Copier les URLs")
            btn_dl = Gtk.Button(label="Télécharger la sélection")

            def _set_all(val):
                for row in store:
                    row[0] = val

            def _selected_urls():
                return [row[3] for row in store if row[0] and row[3]]

            btn_all.connect("clicked", lambda _b: _set_all(True))
            btn_none.connect("clicked", lambda _b: _set_all(False))
            btn_copy_txt.connect("clicked", lambda _b: copy_to_clipboard(sel_text))
            btn_copy_urls.connect("clicked", lambda _b: copy_to_clipboard("\n".join(_selected_urls())))
            btn_dl.connect("clicked", lambda _b: [view.download_uri(u) for u in _selected_urls()])

            for b in (btn_all, btn_none, btn_copy_txt, btn_copy_urls, btn_dl):
                actions_bar.pack_start(b, False, False, 0)
            box.pack_start(actions_bar, False, False, 0)
            dlg.add_button("Fermer", Gtk.ResponseType.CLOSE)
            dlg.show_all()
            dlg.run()
            dlg.destroy()

        run_js(view, extract_js, _show)

    def add_menu_item(menu, name, label, callback):
        act = Gio.SimpleAction.new(name, None)
        act.connect("activate", callback)
        menu.append(WebKit2.ContextMenuItem.new_from_gaction(act, label, None))

    def form_menu(view, menu, event, hit):
        if any(preferences):
            try:
                from form_vault import populate
                populate(view, menu, event, hit, preferences)
            except (ImportError, ValueError):
                pass
        menu.append(WebKit2.ContextMenuItem.new_separator())
        if hit.context_is_selection():
            add_menu_item(menu, "phx_copy_sel", "Phoenix — Copier le texte sélectionné",
                          lambda _a, _p: run_js(view, "window.getSelection ? window.getSelection().toString() : ''", copy_to_clipboard))
            add_menu_item(menu, "phx_search_sel", "Phoenix — Rechercher la sélection (DuckDuckGo)",
                          lambda _a, _p: run_js(view, "window.getSelection ? window.getSelection().toString() : ''",
                                                lambda t: view.load_uri("https://duckduckgo.com/?q=" + quote_plus(t.strip())) if t and t.strip() else None))
        add_menu_item(menu, "phx_select_all", "Phoenix — Tout sélectionner (texte)",
                      lambda _a, _p: run_js(view, "document.execCommand && document.execCommand('selectAll')"))
        add_menu_item(menu, "phx_unlock_select", "Phoenix — Débloquer la sélection de texte",
                      lambda _a, _p: run_js(view, "(() => { const s = document.createElement('style'); s.textContent = '*,*::before,*::after{-webkit-user-select:text!important;user-select:text!important;}'; (document.head||document.documentElement).appendChild(s); })()"))
        if hit.context_is_image():
            img_uri = hit.get_image_uri() or ""
            if img_uri:
                add_menu_item(menu, "phx_copy_img_url", "Phoenix — Copier l'adresse de l'image",
                              lambda _a, _p, u=img_uri: copy_to_clipboard(u))
                add_menu_item(menu, "phx_dl_img", "Phoenix — Télécharger l'image",
                              lambda _a, _p, u=img_uri: view.download_uri(u))
        if hit.context_is_media():
            med_uri = hit.get_media_uri() or ""
            if med_uri:
                js_u = json.dumps(med_uri)
                add_menu_item(menu, "phx_media_play_pause", "Phoenix — Lire / Pause (Vidéo / Son)",
                              lambda _a, _p, u=js_u: run_js(view, f"document.querySelectorAll('video,audio').forEach(m => {{ if ((m.currentSrc||m.src)==={u}) m.paused ? m.play() : m.pause(); }})"))
                add_menu_item(menu, "phx_media_mute", "Phoenix — Couper / Rétablir le son",
                              lambda _a, _p, u=js_u: run_js(view, f"document.querySelectorAll('video,audio').forEach(m => {{ if ((m.currentSrc||m.src)==={u}) m.muted = !m.muted; }})"))
                add_menu_item(menu, "phx_copy_media_url", "Phoenix — Copier l'adresse (Vidéo / Son)",
                              lambda _a, _p, u=med_uri: copy_to_clipboard(u))
                add_menu_item(menu, "phx_dl_media", "Phoenix — Télécharger (Vidéo / Son)",
                              lambda _a, _p, u=med_uri: view.download_uri(u))
        add_menu_item(menu, "phx_media_selector", "Phoenix — Sélectionner textes, images, vidéos, sons...",
                      lambda _a, _p: open_media_selector(view))
        return False

    def create_view():
        # Réaliser puis rattacher avant le premier affichage, sans fenêtre autonome.
        panel = Gtk.Window(type=Gtk.WindowType.POPUP)
        panel.set_default_size(*content_size(geometry))
        policies = WebKit2.WebsitePolicies(autoplay=site_perms.autoplay_policy())
        view = WebKit2.WebView(web_context=context, website_policies=policies)
        settings = view.get_settings()
        settings.set_media_playback_requires_user_gesture(int(site_perms.defaults[7]) == 2)
        settings.set_javascript_can_open_windows_automatically(not site_perms.block_popups)
        settings.set_enable_fullscreen(False)
        settings.set_enable_page_cache(True)
        settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.ALWAYS)
        if hasattr(settings, "set_enable_mediasource"):
            settings.set_enable_mediasource(True)
        if hasattr(settings, "set_enable_media"):
            settings.set_enable_media(True)
        if hasattr(settings, "set_enable_webgl"):
            settings.set_enable_webgl(True)
        if hasattr(settings, "set_user_agent"):
            settings.set_user_agent("Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0")
        view.get_user_content_manager().add_script(WebKit2.UserScript.new_for_world(
            MEDIA_SCHEDULING + "\n" + ACCESS_INPUT, WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START, "phoenix-media", None, None))
        view.connect("context-menu", form_menu)
        view.connect("permission-request", site_perms.on_permission_request)
        view.connect("decide-policy", lambda v, d, k: site_perms.decide_navigation(v, d, k, downloads))
        panel.add(view)
        panel.realize()
        native = panel.get_window()
        # Une vue enfant X11 ne reçoit pas les confirmations de rendu du
        # gestionnaire de fenêtres. Les attendre bloque les animations de WebKit.
        native.set_frame_sync_enabled(False)
        host = GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(), parent.id)
        native.reparent(host, left, top)
        view.connect("button-press-event", lambda *_: native.focus(Gdk.CURRENT_TIME))
        view.connect("load-changed", lambda v, _ev: write_nav_state(None, v))
        view.connect("notify::uri", lambda v, _ps: write_nav_state(None, v))
        view.connect("notify::title", lambda v, _ps: write_nav_state(None, v))
        return panel, view, host

    manager = context.get_website_data_manager()
    policy = None
    active_scheme = None
    site_dialog = None
    types = WebKit2.WebsiteDataTypes
    site_types = (types.COOKIES | types.LOCAL_STORAGE | types.SESSION_STORAGE |
                  types.INDEXEDDB_DATABASES | types.DOM_CACHE | types.DISK_CACHE |
                  types.MEMORY_CACHE | types.SERVICE_WORKER_REGISTRATIONS)

    def manage_sites():
        nonlocal site_dialog
        if site_dialog:
            site_dialog.present()
            return
        dialog = Gtk.Dialog(title="Phoenix — Données des sites WebKit")
        site_dialog = dialog
        dialog.set_default_size(540, 200)
        box = dialog.get_content_area()
        box.set_border_width(18)
        box.set_spacing(14)
        status = Gtk.Label(label="Lecture des données de la session…")
        box.add(status)
        selector = Gtk.ComboBoxText()
        box.add(selector)
        box.add(Gtk.Label(label="Effacer les cookies et le stockage peut vous déconnecter."))
        dialog.add_button("Annuler", Gtk.ResponseType.CANCEL)
        erase = dialog.add_button("Effacer la sélection", Gtk.ResponseType.ACCEPT)
        erase.set_sensitive(False)
        sites = []

        def loaded(source, result):
            if site_dialog is not dialog:
                return
            try:
                sites.extend(source.fetch_finish(result))
            except GLib.Error as error:
                status.set_text(str(error))
                return
            status.set_text(f"{len(sites)} site(s) dans cette session WebKit")
            for site in sites:
                selector.append_text(site.get_name())
            if sites:
                selector.append_text("Tous les sites")
                selector.set_active(0)
                erase.set_sensitive(True)

        def removed(source, result):
            try:
                source.remove_finish(result)
                message = "Données supprimées. Les pages ouvertes peuvent en recréer."
            except GLib.Error as error:
                message = str(error)
            if site_dialog is dialog:
                status.set_text(message)
                erase.hide()

        def respond(widget, response):
            nonlocal site_dialog
            if response != Gtk.ResponseType.ACCEPT:
                site_dialog = None
                dialog.destroy()
                return
            idx = selector.get_active()
            if idx < 0:
                return
            erase.set_sensitive(False)
            selector.set_sensitive(False)
            manager.remove(site_types, sites if idx == len(sites) else [sites[idx]], None, removed)

        dialog.connect("response", respond)
        dialog.show_all()
        manager.fetch(site_types, None, loaded)

    def receive(*_):
        nonlocal policy, active_scheme, left, active_languages, active_cutout, active_layout
        data, info, flags, peer = channel.recvmsg(65536, socket.CMSG_SPACE(12))
        if flags or not any(level == socket.SOL_SOCKET and kind == socket.SCM_CREDENTIALS
                            and struct.unpack("3i", value)[1] == os.getuid()
                            for level, kind, value in info):
            return True
        if data == b"sites":
            manage_sites()
            return True
        if data in (b"back", b"forward"):
            target_key, target_view = None, None
            for k, (panel_w, candidate_v, _h) in views.items():
                if getattr(panel_w, "last_visible", False):
                    target_key, target_view = k, candidate_v
                    break
            ok = b"0"
            if target_view is not None:
                if data == b"back" and target_view.can_go_back():
                    target_view.go_back()
                    ok = b"1"
                elif data == b"forward" and target_view.can_go_forward():
                    target_view.go_forward()
                    ok = b"1"
                write_nav_state(target_key, target_view)
            if peer:
                try:
                    channel.sendto(ok, peer)
                except OSError:
                    pass
            return True
        if data == b"screenshot":
            target_view = None
            for panel_w, candidate_v, _h in views.values():
                if getattr(panel_w, "last_visible", False):
                    target_view = candidate_v
                    break
                if target_view is None:
                    target_view = candidate_v
            if target_view is not None:
                import time
                folder = downloads.folder or os.path.expanduser("~/Téléchargements")
                if not os.path.isdir(folder):
                    folder = os.path.expanduser("~/Downloads")
                if not os.path.isdir(folder):
                    folder = "/tmp"
                out_path = os.path.join(folder, f"phoenix-capture-{int(time.time())}.png")

                def on_snapshot(src_view, res):
                    try:
                        surface = src_view.get_snapshot_finish(res)
                        surface.write_to_png(out_path)
                    except Exception:
                        pass

                target_view.get_snapshot(
                    WebKit2.SnapshotRegion.VISIBLE,
                    WebKit2.SnapshotOptions.NONE,
                    None,
                    on_snapshot,
                )
            return True
        payload = json.loads(data)
        shield, flags, tabs, appearance, transfers, languages = payload[:6]
        perms_raw = payload[6] if len(payload) > 6 else "000000000|11|"
        cutout_raw = payload[7] if len(payload) > 7 else ""
        layout_raw = payload[8] if len(payload) > 8 else "0,0,0"
        cutout_changed = cutout_raw != active_cutout
        layout_changed = layout_raw != active_layout
        active_cutout = cutout_raw
        active_layout = layout_raw
        site_perms.configure(perms_raw)
        if languages != active_languages:
            apply_languages(context, languages)
            active_languages = languages
        downloads.configure(*transfers)
        scheme, zoom, font, *options = map(int, appearance.split(","))
        display_flags = options[0] if options else 8
        margin = 72 if display_flags & 1 else 20
        if left != margin:
            left = margin
            for panel, _, _host in views.values():
                panel.resize(*content_size(geometry))
                panel.get_window().move(left, top)
        if scheme != active_scheme:
            set_web_scheme(Gtk.Settings.get_default(), scheme)
            active_scheme = scheme
        preferences[:] = [flag == "1" for flag in flags]
        if policy != shield:
            manager.set_itp_enabled(shield)
            policy = shield
        for key in views.keys() - tabs.keys():
            views.pop(key)[0].destroy()
        for key, (visible, url, revision) in tabs.items():
            if key not in views:
                views[key] = create_view()
            panel, view, host = views[key]
            settings = view.get_settings()
            apply_access(view, WebKit2, tuple(options[1:]) or (38, 16, 0, 1, 0))
            settings.set_enable_caret_browsing(bool(display_flags & 2))
            settings.set_media_playback_requires_user_gesture(int(site_perms.defaults[7]) == 2)
            settings.set_javascript_can_open_windows_automatically(not site_perms.block_popups)
            if hasattr(settings, "set_enable_encrypted_media"):
                settings.set_enable_encrypted_media(bool(display_flags & 4))
            settings.set_enable_page_cache(bool(display_flags & 8))
            if view.get_zoom_level() != zoom / 100:
                view.set_zoom_level(zoom / 100)
            if view.get_settings().get_minimum_font_size() != font:
                view.get_settings().set_minimum_font_size(font)
            if getattr(view, "requested", None) == url and view.revision != revision:
                if url in ("phx://home", "phx://duckduck"):
                    view.load_html(render_wallpaper_html(url), "file:///")
                else:
                    view.reload()
            elif getattr(view, "requested", None) != url:
                view.requested = url
                if url in ("phx://home", "phx://duckduck"):
                    view.load_html(render_wallpaper_html(url), "file:///")
                else:
                    view.load_uri(url)
            view.revision = revision
            dpy = Gdk.Display.get_default()
            dpy.error_trap_push()
            try:
                if layout_changed:
                    native = panel.get_window()
                    if native is not None and not native.is_destroyed():
                        vx, vy, vw, vh = content_bounds(geometry)
                        panel.resize(vw, vh)
                        native.move(vx, vy)
                if cutout_changed or layout_changed:
                    apply_cutout(panel)
                if getattr(panel, "last_visible", None) == visible:
                    continue
                panel.last_visible = visible
                view.set_is_muted(not visible)
                if visible:
                    panel.show_all()
                    native = panel.get_window()
                    if native is not None and not native.is_destroyed():
                        vx, vy, vw, vh = content_bounds(geometry)
                        panel.resize(vw, vh)
                        native.move(vx, vy)
                    apply_cutout(panel)
                    write_nav_state(key, view)
                else:
                    panel.hide()
            finally:
                dpy.error_trap_pop_ignored()
        if not tabs and not downloads.active:
            Gtk.main_quit()
        return True

    def check_parent():
        if (not views and not downloads.active) or not os.path.exists(f"/proc/{pid}"):
            Gtk.main_quit()
            return False
        write_nav_state()
        return True

    receive()
    GLib.io_add_watch(x.fileno(), GLib.IO_IN, resize_views)
    GLib.io_add_watch(channel.fileno(), GLib.IO_IN, receive)
    GLib.timeout_add(500, check_parent)
    print("ready", flush=True)
    try:
        Gtk.main()
    finally:
        try:
            os.remove(size_file)
        except OSError:
            pass
        try:
            os.remove(nav_file)
        except OSError:
            pass


if __name__ == "__main__":
    if sys.executable != "/usr/bin/python3" and os.path.exists("/usr/bin/python3"):
        try:
            import Xlib  # noqa: F401
            import gi  # noqa: F401
        except ImportError:
            os.execv("/usr/bin/python3", ["/usr/bin/python3"] + sys.argv)
    if sys.argv[1] == "--serve":
        try:
            serve(int(sys.argv[2]), int(sys.argv[3]))
        except KeyboardInterrupt:
            sys.exit(0)
    else:
        sys.exit(update(int(sys.argv[1]), sys.argv[2:]))
