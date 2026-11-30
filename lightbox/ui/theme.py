"""GTK 3 themes. XFCE themes are GTK 3 themes, so by default the app simply
follows whatever theme XFCE's Appearance settings select. Preferences can pick
another installed theme or ask for its dark variant."""

import os

from gi.repository import GLib, Gtk

BUILT_IN = ("Adwaita", "HighContrast")
_desktop_theme = None


def remember_desktop_theme():
    """Call once at start-up, before any theme is applied."""
    global _desktop_theme
    if _desktop_theme is None:
        _desktop_theme = Gtk.Settings.get_default().props.gtk_theme_name or "Adwaita"
    return _desktop_theme


def desktop_theme():
    return _desktop_theme or remember_desktop_theme()


def theme_dirs():
    dirs = [os.path.expanduser("~/.themes"),
            os.path.join(GLib.get_user_data_dir(), "themes")]
    for base in GLib.get_system_data_dirs():
        dirs.append(os.path.join(base, "themes"))
    return dirs


def list_themes():
    """Names of installed themes that have a GTK 3 part."""
    names = set(BUILT_IN)
    for folder in theme_dirs():
        try:
            entries = os.listdir(folder)
        except OSError:
            continue
        for name in entries:
            if os.path.isdir(os.path.join(folder, name, "gtk-3.0")):
                names.add(name)
    return sorted(names, key=str.casefold)


def apply(settings):
    gtk_settings = Gtk.Settings.get_default()
    remember_desktop_theme()
    name = settings.get("theme")
    if name:
        gtk_settings.set_property("gtk-theme-name", name)
    else:
        gtk_settings.reset_property("gtk-theme-name")
    if settings.get("prefer_dark"):
        gtk_settings.set_property("gtk-application-prefer-dark-theme", True)
    else:
        gtk_settings.reset_property("gtk-application-prefer-dark-theme")


def env_override():
    """The GTK_THEME environment variable overrides every setting."""
    return os.environ.get("GTK_THEME", "")
