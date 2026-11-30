"""File types the viewer understands."""

import os

KINDS = ("JPG", "DNG", "NEF")
RAW_KINDS = ("DNG", "NEF")

_EXTENSIONS = {
    ".jpg": "JPG",
    ".jpeg": "JPG",
    ".jpe": "JPG",
    ".dng": "DNG",
    ".nef": "NEF",
}


def photo_kind(path):
    """Return "JPG", "DNG" or "NEF" for a supported photo path, otherwise None."""
    return _EXTENSIONS.get(os.path.splitext(path)[1].lower())
