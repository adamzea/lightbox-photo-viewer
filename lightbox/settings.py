"""User settings, stored as JSON in ~/.config/lightbox-photo-viewer/."""

import copy
import json
import os

DEFAULTS = {
    # Appearance
    "theme": "",                 # "" = use the desktop (XFCE) theme
    "prefer_dark": False,
    # Labels and saving
    "label_set": "lightroom",
    "custom_label_names": ["Red", "Yellow", "Green", "Blue", "Purple"],
    # "auto": a DNG's .xmp file when it has one, else inside the DNG;
    # "embedded": always inside; "sidecar": always a .xmp file
    "dng_metadata_mode": "auto",
    # Browsing
    "show_hidden_folders": False,
    "last_folder": "",
    "thumb_size": "medium",
    "sort_key": "name",
    "sort_reverse": False,
    "include_subfolders": False,
    "shared_thumbnail_cache": True,
    # Window
    "show_folders_panel": True,
    "show_side_panel": True,
    "show_toolbar": True,
    "show_addressbar": True,
    "window_width": 1280,
    "window_height": 820,
    "window_maximized": False,
    "folders_pane_width": 240,
    "side_pane_width": 360,
    # Export
    "export_format": "JPEG",
    "export_limit_size": True,
    "export_longest_side": 2048,
    "export_no_enlarge": True,
    "export_quality": 85,
    "export_folder": "",
    "export_suffix": "",
    "export_conflict": "number",       # "number", "replace" or "skip"
    "export_use_adobe_preview": True,
    "export_raw_source": "camera_jpeg",  # "camera_jpeg" or "convert"
    "export_apply_crop": True,
    "export_include_info": True,
    "export_include_gps": False,
    "last_transfer_folder": "",
    # Open With programs (see openwith.py); installed editors are added once.
    "open_with": [],
    "open_with_detected": False,
    # Presets (see presets.py)
    "transfer_presets": [
        {"name": "Copy to Temp folder", "action": "copy", "folder": "~/Temp",
         "conflict": "number"},
    ],
    "export_presets": [
        {"name": "Export for Web", "options": {
            "format": "JPEG", "limit_size": True, "longest_side": 2048, "no_enlarge": True,
            "quality": 85, "dest_folder": "~/Pictures/Exported/Web", "suffix": "",
            "conflict": "number", "use_adobe_preview": True, "raw_source": "camera_jpeg",
            "apply_crop": True, "include_info": True, "include_gps": False}},
    ],
}


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "lightbox-photo-viewer")


def _compatible(default, value):
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, list):
        return isinstance(value, list)
    return isinstance(value, type(default))


class Settings:
    def __init__(self, path=None):
        self.path = path or os.path.join(config_dir(), "settings.json")
        self._data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                stored = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(stored, dict):
            return
        for key, default in DEFAULTS.items():
            if key in stored and _compatible(default, stored[key]):
                self._data[key] = stored[key]
        # Version 1.0 had "dng_write_mode" ("embedded" or "sidecar"). "embedded"
        # was simply the default then, so it becomes the new default, "auto".
        if "dng_metadata_mode" not in stored and stored.get("dng_write_mode") == "sidecar":
            self._data["dng_metadata_mode"] = "sidecar"
        if self._data["dng_metadata_mode"] not in ("auto", "embedded", "sidecar"):
            self._data["dng_metadata_mode"] = "auto"

    def get(self, key):
        return self._data.get(key, DEFAULTS.get(key))

    def set(self, key, value):
        self._data[key] = value

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, sort_keys=True)
            os.replace(tmp, self.path)
        except OSError:
            pass
