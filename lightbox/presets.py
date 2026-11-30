"""Copy/move and export presets: named, one-click actions stored in settings."""

import dataclasses
import os
from dataclasses import dataclass, field

from .export import FORMAT_ORDER, ExportOptions

ACTIONS = (("copy", "Copy"), ("move", "Move"))
CONFLICTS = (
    ("number", "Add a number to the new file's name"),
    ("skip", "Skip that photo"),
    ("replace", "Replace the existing file"),
)

# The starting presets are in settings.DEFAULTS ("transfer_presets", "export_presets").


def short_path(path):
    home = os.path.expanduser("~")
    path = os.path.expanduser(path)
    if path == home or path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


@dataclass
class TransferPreset:
    name: str
    action: str = "copy"
    folder: str = ""
    conflict: str = "number"

    def to_dict(self):
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data):
        try:
            preset = cls(str(data["name"]).strip(), str(data.get("action", "copy")),
                         str(data["folder"]).strip(), str(data.get("conflict", "number")))
        except (KeyError, TypeError, AttributeError):
            return None
        if (not preset.name or not preset.folder or preset.action not in dict(ACTIONS)
                or preset.conflict not in dict(CONFLICTS)):
            return None
        return preset

    def describe(self):
        return "%s the selected photos to %s" % (dict(ACTIONS)[self.action],
                                                 short_path(self.folder))


_EXPORT_FIELDS = [f for f in dataclasses.fields(ExportOptions) if f.name != "dng_mode"]


@dataclass
class ExportPreset:
    name: str
    options: ExportOptions = field(default_factory=ExportOptions)

    def to_dict(self):
        return {"name": self.name,
                "options": {f.name: getattr(self.options, f.name) for f in _EXPORT_FIELDS}}

    @classmethod
    def from_dict(cls, data):
        try:
            name = str(data["name"]).strip()
            stored = dict(data.get("options") or {})
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
        values = {}
        defaults = ExportOptions()
        for f in _EXPORT_FIELDS:
            default = getattr(defaults, f.name)
            value = stored.get(f.name, default)
            if isinstance(default, bool):
                ok = isinstance(value, bool)
            elif isinstance(default, int):
                ok = isinstance(value, int) and not isinstance(value, bool)
            else:
                ok = isinstance(value, type(default))
            values[f.name] = value if ok else default
        options = ExportOptions(**values)
        if not name or not options.dest_folder or options.format not in FORMAT_ORDER:
            return None
        return cls(name, options)

    def describe(self):
        o = self.options
        parts = [o.format]
        parts.append("longest side %d px" % o.longest_side if o.limit_size else "original size")
        if o.format in ("JPEG", "WebP"):
            parts.append("quality %d" % o.quality)
        return "Export as %s, to %s" % (", ".join(parts), short_path(o.dest_folder))


def _load(settings, key, cls):
    found = []
    for entry in settings.get(key) or []:
        preset = cls.from_dict(entry) if isinstance(entry, dict) else None
        if preset is not None:
            found.append(preset)
    return found


def load_transfer_presets(settings):
    return _load(settings, "transfer_presets", TransferPreset)


def save_transfer_presets(settings, presets):
    settings.set("transfer_presets", [p.to_dict() for p in presets])
    settings.save()


def load_export_presets(settings):
    return _load(settings, "export_presets", ExportPreset)


def save_export_presets(settings, presets):
    settings.set("export_presets", [p.to_dict() for p in presets])
    settings.save()


def runnable_options(preset, dng_mode):
    """A copy of an export preset's options, ready to run."""
    return dataclasses.replace(preset.options,
                               dest_folder=os.path.expanduser(preset.options.dest_folder),
                               dng_mode=dng_mode)
