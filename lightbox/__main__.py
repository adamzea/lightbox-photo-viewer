import os
import sys

from . import APP_NAME, VERSION

USAGE = """Usage: lightbox-photo-viewer [FOLDER or PHOTO]

Opens the folder (or the folder holding the photo) in %s.
""" % APP_NAME

APP_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _move_to_runtime(argv):
    """Continue on Lightbox's own copy of Python (see runtime.py), so XFCE's
    taskbar "Launch new instance" can start Lightbox. Returns only if that
    isn't possible; Lightbox then simply runs on the system Python."""
    if os.environ.get("LIGHTBOX_NO_RUNTIME"):
        return
    from . import runtime
    if runtime.in_runtime():
        return
    exe = runtime.ensure_runtime(APP_BASE)
    if exe:
        try:
            os.execv(exe, runtime.launch_command(exe, argv[1:]))
        except OSError:
            pass  # e.g. a cache folder that doesn't allow running programs


def run(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if "--version" in argv[1:]:
        print("%s %s" % (APP_NAME, VERSION))
        return 0
    if "--help" in argv[1:] or "-h" in argv[1:]:
        print(USAGE)
        return 0
    _move_to_runtime(argv)
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("GExiv2", "0.10")
        from gi.repository import GLib
    except (ImportError, ValueError) as e:
        sys.stderr.write(
            "%s needs GTK 3 and GExiv2 for Python (%s).\n"
            "On Debian, install them with:\n"
            "  sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 "
            "gir1.2-gexiv2-0.10 python3-pil libraw-bin\n" % (APP_NAME, e))
        return 1
    # The window class (WM_CLASS) taskbars use to group windows and find the
    # menu entry; without this it would be "__main__.py".
    GLib.set_prgname("lightbox-photo-viewer")
    from .ui.app import LightboxApp
    return LightboxApp().run(argv)


if __name__ == "__main__":
    sys.exit(run())
