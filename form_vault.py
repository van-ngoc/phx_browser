"""Gestion manuelle des fiches Phoenix via Secret Service. Aucun fichier de secours."""
import json
import re
import secrets
import sys
from urllib.parse import urlsplit

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Secret", "1")
from gi.repository import Gtk, GLib, Secret

SCHEMA = Secret.Schema.new("org.phoenixbrowser.Forms", Secret.SchemaFlags.NONE,
                           {"group": Secret.SchemaAttributeType.STRING})
FIELDS = {
    "login": ("Site HTTPS", "Identifiant", "Mot de passe"),
    "exception": ("Site HTTPS",),
    "address": ("Nom complet", "Adresse", "Ville", "Code postal", "Pays", "Courriel"),
    "payment": ("Titulaire", "Quatre derniers chiffres", "Expiration MM/AA"),
}
TITLES = {"login": "Mots de passe", "exception": "Sites exclus",
          "address": "Adresses", "payment": "Moyens de paiement"}


def origin(url):
    try:
        parts = urlsplit(url.strip())
        if parts.scheme != "https" or not parts.hostname or parts.username is not None:
            return ""
        host = parts.hostname.encode("idna").decode("ascii")
        if not re.fullmatch(r"[a-z0-9.-]+", host):
            return ""
        port = parts.port
        return "https://" + host + ("" if port in (None, 443) else f":{port}")
    except (ValueError, UnicodeError):
        return ""


def load(group):
    raw = Secret.password_lookup_sync(SCHEMA, {"group": group}, None)
    return json.loads(raw) if raw else []


def save(group, entries):
    attrs = {"group": group}
    if not entries:
        return Secret.password_clear_sync(SCHEMA, attrs, None)
    return Secret.password_store_sync(SCHEMA, attrs, Secret.COLLECTION_DEFAULT,
                                      "Phoenix Browser — " + TITLES[group],
                                      json.dumps(entries), None)


def message(text, parent=None, confirm=False):
    box = Gtk.MessageDialog(transient_for=parent, modal=True, text=text,
                            buttons=Gtk.ButtonsType.OK_CANCEL if confirm else Gtk.ButtonsType.OK)
    result = box.run()
    box.destroy()
    return result == Gtk.ResponseType.OK


def describe(group, row):
    if group == "login":
        return row[0] + " — " + row[1]
    if group == "payment":
        return row[0] + " •••• " + row[1]
    return row[0]


def validate(group, row):
    if not row[0]:
        return "Renseignez le premier champ."
    if group in ("login", "exception"):
        row[0] = origin(row[0])
        if not row[0]:
            return "Saisissez un site HTTPS valide."
    if group == "login" and not all(row):
        return "Renseignez un identifiant et un mot de passe."
    if group == "payment" and (not re.fullmatch(r"[0-9]{4}", row[1]) or
                               not re.fullmatch(r"(0[1-9]|1[0-2])/[0-9]{2}", row[2])):
        return "Vérifiez les quatre chiffres et la date MM/AA."
    return ""


def editor(group, parent, previous=None, site="", generate=True):
    dialog = Gtk.Dialog(title=TITLES[group], transient_for=parent, modal=True)
    dialog.add_button("Annuler", Gtk.ResponseType.CANCEL)
    dialog.add_button("Enregistrer", Gtk.ResponseType.OK)
    area = dialog.get_content_area()
    area.set_border_width(18)
    area.set_spacing(8)
    inputs = []
    for i, label in enumerate(FIELDS[group]):
        area.add(Gtk.Label(label=label, xalign=0))
        field = Gtk.Entry()
        field.set_width_chars(44)
        if group == "login" and i == 2:
            field.set_visibility(False)
            field.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        if group == "payment" and i == 1:
            field.set_max_length(4)
        if previous:
            field.set_text(previous[i])
        if site and i == 0:
            field.set_text(site)
            field.set_editable(False)
        area.add(field)
        inputs.append(field)
    if group == "login" and generate:
        button = Gtk.Button(label="Générer un mot de passe aléatoire")
        button.connect("clicked", lambda *_: inputs[2].set_text(secrets.token_urlsafe(24)))
        area.add(button)
    if group == "payment":
        area.add(Gtk.Label(label="Aucun numéro complet ni cryptogramme."))
    dialog.show_all()
    try:
        while dialog.run() == Gtk.ResponseType.OK:
            row = [f.get_text() for f in inputs]
            error = validate(group, row)
            if error:
                message(error, dialog)
                continue
            entries = load(group)
            if previous is not None:
                if previous not in entries:
                    message("Fiche modifiée dans une autre fenêtre.", dialog)
                    return
                entries.remove(previous)
            if any(describe(group, item) == describe(group, row) for item in entries):
                message("Cette fiche existe déjà.", dialog)
                continue
            if save(group, entries + [row]):
                return
            message("Le trousseau a refusé la modification.", dialog)
    finally:
        dialog.destroy()


def manage(group, generate=True):
    dialog = Gtk.Dialog(title="Phoenix — " + TITLES[group])
    dialog.add_button("Fermer", Gtk.ResponseType.CLOSE)
    dialog.add_button("Supprimer", 1)
    dialog.add_button("Modifier", 2)
    dialog.add_button("Ajouter", 3)
    area = dialog.get_content_area()
    area.set_border_width(18)
    area.set_spacing(12)
    area.add(Gtk.Label(label="Trousseau système • " + TITLES[group], xalign=0))
    selector = Gtk.ComboBoxText()
    area.add(selector)
    dialog.show_all()
    try:
        while True:
            entries = load(group)
            selector.remove_all()
            for item in entries:
                selector.append_text(describe(group, item))
            if not entries:
                selector.append_text("Aucune fiche enregistrée")
            selector.set_active(0)
            for code in (1, 2):
                dialog.set_response_sensitive(code, bool(entries))
            action = dialog.run()
            if action == 3:
                editor(group, dialog, generate=generate)
            elif action in (1, 2):
                item = entries[selector.get_active()]
                if action == 2:
                    editor(group, dialog, previous=item, generate=generate)
                elif message("Supprimer cette fiche du trousseau ?", dialog, True):
                    latest = load(group)
                    if item in latest:
                        latest.remove(item)
                        if not save(group, latest):
                            message("Suppression refusée.", dialog)
            else:
                return
    finally:
        dialog.destroy()


def choose(group, site):
    entries = [item for item in load(group) if group != "login" or item[0] == site]
    if not entries:
        message("Aucune fiche disponible pour ce site.")
        return None
    dialog = Gtk.Dialog(title="Phoenix — " + TITLES[group])
    dialog.add_button("Annuler", Gtk.ResponseType.CANCEL)
    dialog.add_button("Remplir", Gtk.ResponseType.OK)
    area = dialog.get_content_area()
    area.set_border_width(18)
    area.set_spacing(12)
    area.add(Gtk.Label(label="Partager les champs avec " + site + " ?"))
    selector = Gtk.ComboBoxText()
    for entry in entries:
        selector.append_text(describe(group, entry))
    selector.set_active(0)
    area.add(selector)
    dialog.show_all()
    result = dialog.run()
    item = entries[selector.get_active()] if result == Gtk.ResponseType.OK else None
    dialog.destroy()
    return item


if __name__ == "__main__":
    try:
        manage(sys.argv[1], sys.argv[2] == "1")
    except (GLib.Error, ValueError):
        message("Trousseau système inaccessible ou verrouillé.")
        sys.exit(1)


# Dans le document principal uniquement, sans envoi du formulaire.
FILL = """
if (location.origin !== site || window !== window.top) return 0;
const input = document.activeElement;
if (!(input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement)) return 0;
const form = input.form;
if (form && new URL(form.action, document.baseURI).origin !== site) return 0;
const fields = form ? [...form.elements] : [input];
const values = JSON.parse(payload);
let count = 0;
for (const el of fields) {
    if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) ||
        el.disabled || el.readOnly || el.value || el.type === 'hidden' ||
        !el.getClientRects().length || getComputedStyle(el).visibility !== 'visible') continue;
    const token = el.autocomplete.split(' ').pop();
    if (token === 'off' || token === 'new-password') continue;
    const key = el.type === 'password' && el === input ? 'current-password' : token;
    if (key === 'current-password' && (el !== input || el.type !== 'password')) continue;
    if (!Object.hasOwn(values, key) || !values[key]) continue;
    el.value = values[key];
    el.dispatchEvent(new Event('input', {bubbles:true}));
    count++;
}
return count;
"""


def fill(view, group, site):
    if origin(view.get_uri() or "") != site:
        return
    row = choose(group, site)
    if not row or origin(view.get_uri() or "") != site:
        return
    if group == "login":
        values = {"username": row[1], "current-password": row[2]}
    elif group == "payment":
        values = {"cc-name": row[0], "cc-exp": row[2]}
    else:
        values = dict(zip(("name", "street-address", "address-level2", "postal-code",
                           "country-name", "email"), row))
        values["address-line1"] = row[1]

    def finished(widget, result):
        try:
            if widget.call_async_javascript_function_finish(result).to_int32() > 0:
                return
        except GLib.Error:
            pass
        message("Aucun champ compatible vide. Pour un mot de passe, cliquez dans le champ du mot de passe.")

    args = GLib.Variant("a{sv}", {"site": GLib.Variant("s", site),
                                  "payload": GLib.Variant("s", json.dumps(values))})
    view.call_async_javascript_function(FILL, -1, args, "phoenix-forms", None, None, finished)


def populate(view, menu, event, hit, preferences):
    if not hit.context_is_editable():
        return False
    site = origin(view.get_uri() or "")
    if not site:
        return False
    from gi.repository import Gio, WebKit2
    save_login, login, generate, payment, address = preferences
    choices = [(save_login, "save", "Ajouter un identifiant"),
               (login, "login", "Remplir un identifiant"),
               (address, "address", "Remplir une adresse"),
               (payment, "payment", "Remplir le titulaire et l’expiration")]

    def activate(action, parameter):
        try:
            kind = action.get_name()
            if site != origin(view.get_uri() or ""):
                return
            if kind in ("save", "login") and [site] in load("exception"):
                message("Ce site est exclu des identifiants dans les paramètres.")
                return
            if kind == "save":
                editor("login", None, site=site, generate=generate)
            else:
                fill(view, kind, site)
        except (GLib.Error, ValueError):
            message("Trousseau système inaccessible ou verrouillé.")

    for enabled, kind, label in choices:
        if enabled:
            action = Gio.SimpleAction.new(kind, None)
            action.connect("activate", activate)
            menu.append(WebKit2.ContextMenuItem.new_from_gaction(action, "Phoenix — " + label, None))
    return False
