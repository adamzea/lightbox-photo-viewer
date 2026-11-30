"""The Gtk.Application."""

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
        self.window = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.settings = Settings()
        theme.remember_desktop_theme()
        theme.apply(self.settings)
        Gtk.Window.set_default_icon_name("image-x-generic")

    def _ensure_window(self):
        if self.window is None:
            self.window = MainWindow(self, self.settings)
        return self.window

    def do_activate(self):
        first = self.window is None
        window = self._ensure_window()
        window.present()
        if first:
            GLib.idle_add(lambda: window.open_initial() and False)

    def do_open(self, files, n_files, hint):
        first = self.window is None
        window = self._ensure_window()
        window.present()
        path = files[0].get_path() if files else None
        if path and os.path.isfile(path):
            folder = os.path.dirname(path)
            select = path if photo_kind(path) else None
            GLib.idle_add(lambda: window.open_folder(folder, select_path=select) and False)
        elif path and os.path.isdir(path):
            GLib.idle_add(lambda: window.open_folder(path) and False)
        elif first:
            GLib.idle_add(lambda: window.open_initial() and False)
