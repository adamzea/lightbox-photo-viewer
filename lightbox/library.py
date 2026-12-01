"""Finding photos in folders and sorting them."""

import datetime as dt
import os
import re
from dataclasses import dataclass
from typing import Any, Optional

from .constants import KINDS, photo_kind
from .labels import COLORS
from .metadata import PhotoMeta

SORT_KEYS = (
    ("name", "Filename"),
    ("date", "Date taken"),
    ("rating", "Rating"),
    ("label", "Label"),
    ("type", "File type"),
    ("modified", "Date modified"),
)


@dataclass(eq=False)
class PhotoItem:
    path: str
    name: str
    kind: str
    size: int
    mtime: float
    folder: str = ""                 # subfolder relative to the opened folder
    meta: Optional[PhotoMeta] = None
    serial: int = 0                  # bumped on every metadata write
    thumb: Any = None                # display pixbuf (UI side)
    thumb_failed: bool = False


def scan_folder(folder, recursive=False, show_hidden=False, max_depth=20):
    """All JPG, DNG and RAW photos in a folder, sorted by name."""
    items = []

    def walk(directory, relative, depth):
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return
        for entry in entries:
            if not show_hidden and entry.name.startswith("."):
                continue
            try:
                if entry.is_file():
                    kind = photo_kind(entry.name)
                    if kind:
                        st = entry.stat()
                        items.append(PhotoItem(entry.path, entry.name, kind,
                                               st.st_size, st.st_mtime, relative))
                elif recursive and depth < max_depth and entry.is_dir(follow_symlinks=False):
                    walk(entry.path, os.path.join(relative, entry.name), depth + 1)
            except OSError:
                continue

    walk(folder, "", 0)
    return sort_items(items, "name")


def natural_key(text):
    """Sort key where "IMG_2" comes before "IMG_10"."""
    return [int(part) if part.isdigit() else part.casefold()
            for part in re.split(r"(\d+)", text)]


def _name_key(item):
    return (natural_key(item.folder), natural_key(item.name))


def sort_items(items, key="name", reverse=False, scheme=None):
    if key == "date":
        def sort_key(item):
            taken = item.meta.date_taken if item.meta else None
            return (taken or dt.datetime.fromtimestamp(item.mtime), _name_key(item))
    elif key == "rating":
        def sort_key(item):  # highest first
            return (-(item.meta.rating if item.meta else 0), _name_key(item))
    elif key == "label":
        order = {color: i for i, color in enumerate(COLORS + ("other", "none"))}

        def sort_key(item):
            text = item.meta.label if item.meta else ""
            color = scheme.filter_key(text) if scheme else ("none" if not text else "other")
            return (order[color], _name_key(item))
    elif key == "type":
        def sort_key(item):
            return (KINDS.index(item.kind), _name_key(item))
    elif key == "modified":
        def sort_key(item):
            return (item.mtime, _name_key(item))
    else:
        sort_key = _name_key
    return sorted(items, key=sort_key, reverse=reverse)
