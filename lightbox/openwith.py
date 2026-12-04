"""Programs photos can be opened in: File > Open With, and the right-click menu.

A program is either an installed application, found by its desktop file (for
example rawtherapee.desktop), or a command. A command gets the photos' paths
added at the end. "%f" in a command means one start per photo, and "%F" means
all photos in one start, as in desktop files.
"""

import shlex
from dataclasses import asdict, dataclass

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

# Editors added automatically the first time, if they are installed.
KNOWN_EDITORS = (
    ("RawTherapee", ("rawtherapee.desktop", "com.rawtherapee.RawTherapee.desktop")),
    ("ART", ("ART.desktop", "art.desktop", "us.pixls.art.ART.desktop")),
    ("darktable", ("org.darktable.darktable.desktop", "darktable.desktop")),
    ("GIMP", ("org.gimp.GIMP.desktop", "gimp.desktop")),
    ("digiKam", ("org.kde.digikam.desktop", "digikam.desktop")),
    ("Krita", ("org.kde.krita.desktop", "krita.desktop")),
)
IMAGE_TYPES = ("image/jpeg", "image/x-adobe-dng", "image/x-nikon-nef", "image/x-canon-cr2",
               "image/x-canon-cr3", "image/x-sony-arw", "image/x-fuji-raf",
               "image/x-olympus-orf", "image/x-panasonic-rw2", "image/x-dcraw")
OWN_ID = "lightbox-photo-viewer.desktop"


class OpenWithError(Exception):
    """A program couldn't be started. The message is written for people."""


@dataclass
class OpenWithProgram:
    name: str
    command: str = ""
    desktop_id: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        try:
            program = cls(str(data["name"]).strip(), str(data.get("command", "")).strip(),
                          str(data.get("desktop_id", "")).strip())
        except (KeyError, TypeError, AttributeError):
            return None
        if not program.name or bool(program.command) == bool(program.desktop_id):
            return None
        if program.command:
            try:
                if not shlex.split(program.command):
                    return None
            except ValueError:
                return None
        return program

    def describe(self):
        if self.desktop_id:
            return "Installed program: %s" % self.desktop_id
        return "Command: %s" % self.command


def load_programs(settings):
    found = []
    for entry in settings.get("open_with") or []:
        program = OpenWithProgram.from_dict(entry) if isinstance(entry, dict) else None
        if program is not None:
            found.append(program)
    return found


def save_programs(settings, programs):
    settings.set("open_with", [p.to_dict() for p in programs])
    settings.save()


def command_argvs(command, paths):
    """The command lines to run for a command and some photo paths."""
    words = shlex.split(command)
    if "%f" in words:
        return [[path if w == "%f" else w for w in words] for path in paths]
    if "%F" in words:
        i = words.index("%F")
        return [words[:i] + list(paths) + words[i + 1:]]
    return [words + list(paths)]


def _app_info(desktop_id):
    try:
        return Gio.DesktopAppInfo.new(desktop_id)
    except TypeError:
        return None


def open_with(program, paths):
    """Open the photos in the program. Raises OpenWithError."""
    if not paths:
        return
    if program.desktop_id:
        info = _app_info(program.desktop_id)
        if info is None:
            raise OpenWithError("%s isn't installed (there is no %s)."
                                % (program.name, program.desktop_id))
        try:
            info.launch([Gio.File.new_for_path(p) for p in paths], None)
        except GLib.Error as e:
            raise OpenWithError("%s couldn't be started (%s)." % (program.name, e.message))
        return
    try:
        argvs = command_argvs(program.command, paths)
    except ValueError as e:
        raise OpenWithError("The command for %s can't be read (%s)." % (program.name, e))
    for argv in argvs:
        try:
            GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH)
        except GLib.Error as e:
            raise OpenWithError("%s couldn't be started (%s)." % (program.name, e.message))


def detect_known_editors():
    """Known photo editors that are installed, for the first-time list."""
    found = []
    for name, ids in KNOWN_EDITORS:
        for desktop_id in ids:
            if _app_info(desktop_id) is not None:
                found.append(OpenWithProgram(name, desktop_id=desktop_id))
                break
    return found


def image_programs():
    """Every installed program that says it opens JPG or raw photos."""
    found = {}
    for mime in IMAGE_TYPES:
        for info in Gio.AppInfo.get_all_for_type(mime):
            app_id = info.get_id()
            if app_id and app_id != OWN_ID and app_id not in found:
                found[app_id] = OpenWithProgram(info.get_display_name(), desktop_id=app_id)
    return sorted(found.values(), key=lambda p: p.name.casefold())
