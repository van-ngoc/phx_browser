"""Choix de destination et règles de téléchargement pour WebKitGTK."""
from pathlib import Path
import os
import sys
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, Gtk, WebKit2

# Ordre commun avec settings_page.phx. 0 demander, 1 afficher, 2 enregistrer.
TYPES = {"application/xml": 0, "text/xml": 0, "image/avif": 1,
         "image/webp": 2, "application/pdf": 4, "image/svg+xml": 5}
DEFAULTS = "01101010"


def directory(value):
    default = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
    return Path(value or default or "~/Downloads").expanduser()


def available_path(folder, suggested):
    name = Path(suggested.replace("\\", "/")).name.lstrip(". ")
    name = "".join(c for c in name if c.isprintable()).strip().lstrip(". ") or "telechargement"
    file = folder / name
    candidate = file
    number = 1
    while os.path.lexists(candidate):
        candidate = folder / f"{file.stem} ({number}){file.suffix}"
        number += 1
    return candidate


def choose_directory(output, current):
    dialog = Gtk.FileChooserNative.new("Dossier de téléchargement", None,
                                      Gtk.FileChooserAction.SELECT_FOLDER, "Choisir", "Annuler")
    dialog.set_current_folder(str(directory(current)))
    dialog.set_local_only(True)
    selected = dialog.run() == Gtk.ResponseType.ACCEPT
    with open(output, "x", encoding="utf-8") as result:
        if selected:
            path = dialog.get_filename()
            if path and all(c.isprintable() for c in path):
                result.write(path)


def prompt(title, detail, options):
    box = Gtk.MessageDialog(text=title, modal=True)
    box.format_secondary_text(detail)
    box.add_button("Annuler", Gtk.ResponseType.CANCEL)
    for code, label in options:
        box.add_button(label, code)
    choice = box.run()
    box.destroy()
    return choice


class Downloads:
    def __init__(self, context):
        self.rules = DEFAULTS
        self.folder = directory("")
        self.active = set()
        context.connect("download-started", self.started)

    def configure(self, folder, rules):
        self.folder = directory(folder)
        self.rules = rules if len(rules) == 8 and set(rules) <= set("012") else DEFAULTS

    def decide(self, view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            nav = decision.get_navigation_action()
            uri = nav.get_request().get_uri()
            if not uri.lower().startswith("mailto:"):
                return False
            decision.ignore()
            if nav.is_user_gesture() and (self.rules[3] == "1" or prompt(
                    "Ouvrir la messagerie système ?", uri[:160], [(1, "Ouvrir")]) == 1):
                try:
                    Gio.AppInfo.launch_default_for_uri(uri, None)
                except GLib.Error:
                    prompt("Messagerie indisponible", "Vérifiez votre application par défaut.", [])
            return True
        if kind != WebKit2.PolicyDecisionType.RESPONSE or not decision.is_main_frame_main_resource():
            return False
        response = decision.get_response()
        mime = response.get_mime_type()
        headers = response.get_http_headers()
        disposition = (headers.get_one("Content-Disposition") if headers else "") or ""
        attachment = disposition.lower().strip().startswith("attachment")
        supported = decision.is_mime_type_supported()
        if mime in TYPES:
            rule = self.rules[TYPES[mime]]
        elif attachment or not supported:
            rule = self.rules[7]
        else:
            return False
        if rule == "0" or (rule == "1" and (attachment or not supported)):
            options = [(2, "Enregistrer")]
            if supported and not attachment:
                options.insert(0, (1, "Ouvrir dans Phoenix"))
            rule = str(prompt("Que faire de ce fichier ?", mime or "Fichier", options))
        if rule == "1" and supported and not attachment:
            decision.use()
        elif rule in ("1", "2"):
            decision.download()
        else:
            decision.ignore()
        return True

    def started(self, context, download):
        self.active.add(download)
        download.set_allow_overwrite(False)
        download.connect("decide-destination", self.destination)
        download.connect("failed", self.failed)
        download.connect("finished", self.finished)

    def destination(self, download, suggested):
        try:
            path = available_path(self.folder, suggested or "telechargement")
            if self.rules[6] == "1" or not self.folder.is_dir():
                dialog = Gtk.FileChooserNative.new("Enregistrer sous", None,
                    Gtk.FileChooserAction.SAVE, "Enregistrer", "Annuler")
                dialog.set_local_only(True)
                dialog.set_current_folder(str(self.folder))
                dialog.set_current_name(path.name)
                if dialog.run() != Gtk.ResponseType.ACCEPT:
                    download.cancel()
                    return True
                chosen = Path(dialog.get_filename())
                path = available_path(chosen.parent, chosen.name)
            download.set_destination(path.as_uri())
        except (ValueError, OSError, GLib.Error):
            download.cancel()
            prompt("Enregistrement impossible", "Vérifiez le dossier de destination.", [])
        return True

    def failed(self, download, error):
        self.active.discard(download)
        if not error.matches(WebKit2.download_error_quark(), WebKit2.DownloadError.CANCELLED_BY_USER):
            prompt("Échec du téléchargement", error.message, [])

    def finished(self, download):
        if download not in self.active:
            return
        self.active.remove(download)
        notice = Gtk.MessageDialog(text="Téléchargement terminé", buttons=Gtk.ButtonsType.CLOSE)
        notice.format_secondary_text(GLib.filename_from_uri(download.get_destination())[0])
        notice.connect("response", lambda widget, _: widget.destroy())
        notice.show_all()


if __name__ == "__main__":
    if sys.argv[1] == "--folder":
        choose_directory(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "--open":
        Gio.AppInfo.launch_default_for_uri(directory(sys.argv[2]).as_uri(), None)
