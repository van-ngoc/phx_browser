#!/usr/bin/env python3
"""Gestion du presse-papiers X11/GTK3 pour Phoenix Browser."""
import os
import signal
import sys

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk


def main():
    if len(sys.argv) < 3:
        return 1
    mode = sys.argv[1]
    base_dir = sys.argv[2]
    clip_file = os.path.join(base_dir, "phx-clip.txt")
    in_file = os.path.join(base_dir, "phx-clip-in.txt")
    pid_file = os.path.join(base_dir, "phx-clip.pid")

    if mode == "paste":
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        if cb is None:
            return 1
        text = cb.wait_for_text() or ""
        with open(in_file, "w", encoding="utf-8") as fh:
            fh.write(text)
        return 0

    if mode == "copy":
        if os.path.exists(pid_file):
            try:
                old_pid = int(open(pid_file, "r", encoding="utf-8").read().strip())
                if old_pid > 0 and old_pid != os.getpid():
                    os.kill(old_pid, signal.SIGTERM)
            except Exception:
                pass
        with open(pid_file, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
        try:
            text = open(clip_file, "r", encoding="utf-8").read()
        except OSError:
            text = ""
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        pr = Gtk.Clipboard.get(Gdk.SELECTION_PRIMARY)
        if cb is None or pr is None:
            return 1
        cb.set_text(text, -1)
        pr.set_text(text, -1)
        cb.store()
        ppid = os.getppid()

        def check_parent():
            if not os.path.exists(f"/proc/{ppid}"):
                Gtk.main_quit()
                return False
            return True

        GLib.timeout_add(2000, check_parent)
        Gtk.main()
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
