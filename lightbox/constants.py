"""File types the viewer understands.

Photos come in three types:
* "JPG"
* "DNG"
* "RAW": every other camera raw format. Like Adobe programs, Lightbox keeps
  their ratings, labels and keywords in a "<name>.xmp" file beside them and
  never writes into the raw file itself.

Raw files are recognized by extension. Opening every file in a folder to
guess would make big folders slow, so new formats are added to this list.
"""

import os

KINDS = ("JPG", "DNG", "RAW")
RAW_KINDS = ("DNG", "RAW")

# Camera raw formats (the ones Adobe Camera Raw supports), without DNG.
RAW_EXTENSIONS = (
    ".3fr",          # Hasselblad
    ".ari",          # ARRI
    ".arw", ".sr2", ".srf",   # Sony
    ".bay",          # Casio
    ".cap", ".iiq", ".eip",   # Phase One
    ".cr2", ".cr3", ".crw",   # Canon
    ".dcr", ".dcs", ".k25", ".kdc",   # Kodak
    ".erf",          # Epson
    ".fff",          # Imacon / Hasselblad
    ".gpr",          # GoPro
    ".mef",          # Mamiya
    ".mos",          # Leaf
    ".mrw",          # Minolta
    ".nef", ".nrw",  # Nikon
    ".orf", ".ori",  # Olympus / OM System
    ".pef",          # Pentax
    ".raf",          # Fujifilm
    ".raw", ".rw2", ".rwl",   # Panasonic, Leica
    ".srw",          # Samsung
    ".x3f",          # Sigma
)

_EXTENSIONS = {".jpg": "JPG", ".jpeg": "JPG", ".jpe": "JPG", ".dng": "DNG"}
_EXTENSIONS.update((ext, "RAW") for ext in RAW_EXTENSIONS)

KIND_DESCRIPTIONS = {
    "JPG": "JPG photos",
    "DNG": "DNG raw files",
    "RAW": "Camera raw files: NEF, CR2, CR3, ARW, RAF, ORF, RW2, PEF and other formats",
}


def photo_kind(path):
    """Return "JPG", "DNG" or "RAW" for a supported photo path, otherwise None."""
    return _EXTENSIONS.get(os.path.splitext(path)[1].lower())


def extension_of(path):
    """The file's extension in capitals, without the dot: "NEF"."""
    return os.path.splitext(path)[1].lstrip(".").upper()


def file_type_text(path, kind):
    """Words for a photo's type: "JPG", "DNG", or "RAW (NEF)"."""
    return "RAW (%s)" % extension_of(path) if kind == "RAW" else kind
