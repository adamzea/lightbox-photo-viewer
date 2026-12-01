"""The Gtk.Application.

Lightbox runs as one process. Starting it again (from the menu, the taskbar's
"Launch new instance", or a file manager) opens another window in that process,
so each window can show a different folder.
"""

import os

from gi.repository import Gio, GLib, Gtk

from .. import APP_ID, APP_NAME
from ..constants import photo_kind
from ..settings import Settings
from . import theme
from .window import MainWindow


class LightboxApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_OPEN)
        GLib.set_application_name(APP_NAME)
        self.settings = None
        self.window = None            # the most recently opened window

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.settings = Settings()
        theme.remember_desktop_theme()
        theme.apply(self.settings)
        Gtk.Window.set_default_icon_name("image-x-generic")

    def main_windows(self):
        return [w for w in self.get_windows() if isinstance(w, MainWindow)]

    def new_window(self, folder=None, select_path=None):
        """Open another window, showing folder (or the last folder used)."""
        window = MainWindow(self, self.settings)
        self.window = window
        window.present()
        if folder:
            GLib.idle_add(lambda: window.open_folder(folder, select_path=select_path) and False)
        else:
            GLib.idle_add(lambda: window.open_initial() and False)
        return window

    def do_activate(self):
        # Every launch without a file, including the taskbar's "Launch new
        # instance", gets its own window.
        self.new_window()

    def do_open(self, files, n_files, hint):
        path = files[0].get_path() if files else None
        if path and os.path.isfile(path):
            self.new_window(os.path.dirname(path), path if photo_kind(path) else None)
        elif path and os.path.isdir(path):
            self.new_window(path)
        else:
            self.new_window()
