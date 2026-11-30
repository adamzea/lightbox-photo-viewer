import sys

from . import APP_NAME, VERSION

USAGE = """Usage: lightbox-photo-viewer [FOLDER or PHOTO]

Opens the folder (or the folder holding the photo) in %s.
""" % APP_NAME


def run(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if "--version" in argv[1:]:
        print("%s %s" % (APP_NAME, VERSION))
        return 0
    if "--help" in argv[1:] or "-h" in argv[1:]:
        print(USAGE)
        return 0
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("GExiv2", "0.10")
    except (ImportError, ValueError) as e:
        sys.stderr.write(
            "%s needs GTK 3 and GExiv2 for Python (%s).\n"
            "On Debian, install them with:\n"
            "  sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 "
            "gir1.2-gexiv2-0.10 python3-pil libraw-bin\n" % (APP_NAME, e))
        return 1
    from .ui.app import LightboxApp
    return LightboxApp().run(argv)


if __name__ == "__main__":
    sys.exit(run())
