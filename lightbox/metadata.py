"""Reading and writing photo metadata in an Adobe-compatible way.

Where metadata lives, matching Adobe Bridge and Lightroom Classic:

* JPG: XMP inside the file.
* RAW (NEF, CR2, CR3, ARW and other camera raw formats): a sidecar
  "<name>.xmp" next to the photo. The raw file itself is never written.
* DNG: depends on dng_mode.
  * "auto" (the default) uses the "<name>.xmp" next to the DNG when there is
    one, which newer Adobe software can write. Otherwise it uses the inside
    of the file.
  * "embedded" always uses the inside of the DNG.
  * "sidecar" always uses a .xmp file.

Only xmp:Rating, xmp:Label, dc:subject (with matching lr:hierarchicalSubject
leaves on removal), IPTC keywords that already exist in a JPG, Windows'
EXIF rating that already exists in a JPG, and xmp:MetadataDate are changed.
Everything else in a file or sidecar, such as Lightroom develop settings, is
left as it is.
"""

import datetime as dt
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional

from . import exiv
from .constants import photo_kind

UNSET = object()

SIDECAR_TEMPLATE = (
    '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
    '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Lightbox Photo Viewer">\n'
    ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
    '  <rdf:Description rdf:about=""\n'
    '    xmlns:xmp="http://ns.adobe.com/xap/1.0/"/>\n'
    ' </rdf:RDF>\n'
    '</x:xmpmeta>\n'
    '<?xpacket end="w"?>\n'
)

# Windows' EXIF RatingPercent values for 0-5 stars.
_RATING_PERCENT = {0: 0, 1: 1, 2: 25, 3: 50, 4: 75, 5: 99}


class MetadataWriteError(Exception):
    """A change could not be saved. The message is written for people."""


@dataclass
class Crop:
    """Lightroom / Camera Raw crop, in normalized stored-image coordinates."""
    left: float
    top: float
    right: float
    bottom: float
    angle: float = 0.0


@dataclass
class AdobePreview:
    """A preview image that Adobe software rendered into a DNG."""
    application: str
    made_at: Optional[dt.datetime]
    width: int
    height: int


@dataclass
class PhotoMeta:
    rating: int = 0                 # -1 = Rejected, 0 = no rating, 1-5 stars
    label: str = ""                 # xmp:Label text, "" when none
    keywords: List[str] = field(default_factory=list)
    date_taken: Optional[dt.datetime] = None
    camera: str = ""
    lens: str = ""
    width: int = 0                  # as displayed (orientation applied)
    height: int = 0
    orientation: int = 1            # EXIF orientation 1-8 used for display
    exposure: str = ""
    aperture: str = ""
    iso: str = ""
    focal_length: str = ""
    has_gps: bool = False
    storage: str = ""               # where rating/label/keywords are kept
    sidecar_path: Optional[str] = None
    crop: Optional[Crop] = None
    has_adobe_edits: bool = False
    adobe_preview: Optional[AdobePreview] = None
    metadata_date: Optional[dt.datetime] = None
    error: str = ""


# ---------------------------------------------------------------- sidecars

def sidecar_candidates(path):
    base = os.path.splitext(path)[0]
    return [base + ".xmp", base + ".XMP", base + ".Xmp"]


def existing_sidecar(path):
    for candidate in sidecar_candidates(path):
        if os.path.isfile(candidate):
            return candidate
    return None


def sidecar_path_for(path):
    """The sidecar a photo uses: an existing one, or "<name>.xmp"."""
    return existing_sidecar(path) or os.path.splitext(path)[0] + ".xmp"


def dng_uses_sidecar(path, dng_mode):
    return dng_mode == "sidecar" or (dng_mode == "auto" and existing_sidecar(path) is not None)


def write_target(path, kind, dng_mode="auto"):
    """(file to write, is_sidecar) for a photo."""
    if kind == "RAW" or (kind == "DNG" and dng_uses_sidecar(path, dng_mode)):
        return sidecar_path_for(path), True
    return path, False


# ---------------------------------------------------------------- parsing

def parse_rating(value):
    if value is None:
        return 0
    try:
        rating = int(round(float(str(value).strip())))
    except ValueError:
        return 0
    return max(-1, min(5, rating))


def parse_exif_datetime(value):
    """Parse "YYYY:MM:DD HH:MM:SS" (EXIF). Returns None when invalid."""
    if not value:
        return None
    m = re.match(r"\s*(\d{4})[:\-](\d{2})[:\-](\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?",
                 value)
    if not m:
        return None
    parts = [int(p) if p else 0 for p in m.groups()]
    try:
        return dt.datetime(*parts)
    except ValueError:
        return None


def parse_xmp_datetime(value):
    """Parse an XMP/ISO 8601 date. Keeps the time zone when one is given."""
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    # Drop fractional seconds, which Lightroom writes as ".00".
    text = re.sub(r"(T\d{2}:\d{2}:\d{2})\.\d+", r"\1", text)
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        pass
    m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", text)
    if m:
        year, month, day = m.groups()
        try:
            return dt.datetime(int(year), int(month or 1), int(day or 1))
        except ValueError:
            return None
    return None


def newer_than(a, b, slack_seconds=120):
    """True when datetime a is later than b by more than slack_seconds."""
    if a is None or b is None:
        return False
    if (a.tzinfo is None) != (b.tzinfo is None):
        a = a.replace(tzinfo=None)
        b = b.replace(tzinfo=None)
    return (a - b).total_seconds() > slack_seconds


def _float(value):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _int(value):
    try:
        return int(str(value).strip().split()[0])
    except (TypeError, ValueError, IndexError):
        return 0


def _first(meta, tags, interpreted=False):
    for tag in tags:
        value = meta.get_interpreted(tag) if interpreted else meta.get(tag)
        if value and value.strip() and value.strip() not in ("(0)", "0"):
            return value.strip()
    return ""


def format_exposure(raw):
    """Shutter speed text from an EXIF value like "24999/1000000": "1/40 s"."""
    if not raw:
        return ""
    try:
        if "/" in raw:
            num, den = raw.split("/", 1)
            value = float(num) / float(den)
        else:
            value = float(raw)
    except (ValueError, ZeroDivisionError):
        return ""
    if value <= 0:
        return ""
    if value < 1:
        return "1/%d s" % round(1 / value)
    return "%s s" % ("%.1f" % value).rstrip("0").rstrip(".")


def camera_name(make, model):
    make = (make or "").strip()
    model = (model or "").strip()
    if not model:
        return make
    first = make.split()[0] if make else ""
    if not first or model.casefold().startswith(first.casefold()):
        return model
    return "%s %s" % (first, model)


def dedupe_keywords(words):
    seen = set()
    result = []
    for word in words:
        word = word.strip()
        if word and word.casefold() not in seen:
            seen.add(word.casefold())
            result.append(word)
    return result


def merge_keywords(current, add=(), remove=()):
    removed = {w.strip().casefold() for w in remove}
    kept = [w for w in dedupe_keywords(current) if w.casefold() not in removed]
    return dedupe_keywords(kept + [w for w in add if w.strip().casefold() not in removed])


# ---------------------------------------------------------------- reading

def read_photo_meta(path, kind=None, dng_mode="auto"):
    """Read everything the viewer shows about a photo. Never raises."""
    kind = kind or photo_kind(path)
    pm = PhotoMeta()
    try:
        with exiv.LOCK:
            _read_into(pm, path, kind, dng_mode)
    except exiv.ExivError as e:
        pm.error = "Could not read this photo's information (%s)." % e
    except Exception as e:  # a damaged file must not stop a folder loading
        pm.error = "Could not read this photo's information (%s)." % e
    return pm


def _read_into(pm, path, kind, dng_mode):
    f = exiv.Meta(path)
    x = f  # where rating, label and keywords come from
    sidecar = existing_sidecar(path) if kind in ("RAW", "DNG") else None
    use_sidecar = kind == "RAW" or (kind == "DNG" and dng_uses_sidecar(path, dng_mode))

    if kind == "JPG":
        pm.storage = "Inside the JPG file"
    elif kind == "DNG" and not use_sidecar:
        pm.storage = "Inside the DNG file"
    elif sidecar:
        pm.sidecar_path = sidecar
        pm.storage = "Separate file: " + os.path.basename(sidecar)
        try:
            x = exiv.Meta(sidecar)
        except exiv.ExivError as e:
            pm.error = "The file %s could not be read (%s)." % (os.path.basename(sidecar), e)
            x = f
    else:
        pm.storage = ("Separate .xmp file, not created yet. It will be made "
                      "when you first change this photo.")

    # Rating, label, keywords
    if x.has("Xmp.xmp.Rating"):
        pm.rating = parse_rating(x.get("Xmp.xmp.Rating"))
    elif kind == "JPG" and f.has("Exif.Image.Rating"):
        pm.rating = parse_rating(f.get("Exif.Image.Rating"))
    pm.label = (x.get("Xmp.xmp.Label") or "").strip()
    keywords = x.get_multi("Xmp.dc.subject")
    if not keywords and kind == "JPG":
        keywords = f.get_multi("Iptc.Application2.Keywords")
    pm.keywords = dedupe_keywords(keywords)

    # Orientation. Lightroom stores a user rotation of a raw file as
    # tiff:Orientation in the XMP; for JPG files the EXIF value is the one
    # every program writes and reads.
    exif_orientation = _int(f.get("Exif.Image.Orientation"))
    xmp_orientation = _int(x.get("Xmp.tiff.Orientation"))
    if kind == "JPG":
        orientation = exif_orientation or xmp_orientation
    else:
        orientation = xmp_orientation or exif_orientation
    pm.orientation = orientation if 1 <= orientation <= 8 else 1

    # Date taken
    pm.date_taken = (
        parse_exif_datetime(f.get("Exif.Photo.DateTimeOriginal"))
        or parse_xmp_datetime(x.get("Xmp.exif.DateTimeOriginal"))
        or parse_xmp_datetime(x.get("Xmp.photoshop.DateCreated"))
        or parse_exif_datetime(f.get("Exif.Image.DateTimeOriginal"))
        or parse_exif_datetime(f.get("Exif.Image.DateTime"))
    )
    if pm.date_taken is not None and pm.date_taken.tzinfo is not None:
        pm.date_taken = pm.date_taken.replace(tzinfo=None)

    # Camera and exposure
    pm.camera = camera_name(f.get("Exif.Image.Make"), f.get("Exif.Image.Model"))
    pm.lens = (_first(f, ["Exif.Photo.LensModel"])
               or _first(x, ["Xmp.aux.Lens", "Xmp.exifEX.LensModel"])
               or _first(f, ["Exif.NikonLd4.LensIDNumber", "Exif.NikonLd3.LensIDNumber"],
                         interpreted=True))
    # Phone DNGs keep these in IFD0 (TIFF/EP, "Exif.Image.*") instead of the EXIF IFD.
    pm.exposure = format_exposure(
        _first(f, ["Exif.Photo.ExposureTime", "Exif.Image.ExposureTime"])
        or _first(x, ["Xmp.exif.ExposureTime"]))
    pm.aperture = _first(f, ["Exif.Photo.FNumber", "Exif.Image.FNumber"], interpreted=True)
    pm.iso = _first(f, ["Exif.Photo.ISOSpeedRatings", "Exif.Photo.PhotographicSensitivity",
                        "Exif.Image.ISOSpeedRatings"])
    pm.focal_length = _first(f, ["Exif.Photo.FocalLength", "Exif.Image.FocalLength"],
                             interpreted=True)
    pm.has_gps = f.has("Exif.GPSInfo.GPSLatitude") or x.has("Xmp.exif.GPSLatitude")

    # Lightroom / Camera Raw edits. Files exported by Lightroom carry the
    # settings with AlreadyApplied=True: those are baked in already.
    already_applied = (x.get("Xmp.crs.AlreadyApplied") or "").strip().lower() == "true"
    if not already_applied:
        pm.has_adobe_edits = ((x.get("Xmp.crs.HasSettings") or "").strip().lower() == "true"
                              or x.has("Xmp.crs.ProcessVersion"))
        if (x.get("Xmp.crs.HasCrop") or "").strip().lower() == "true":
            values = [_float(x.get("Xmp.crs.Crop" + side))
                      for side in ("Left", "Top", "Right", "Bottom")]
            if all(v is not None for v in values):
                left, top, right, bottom = values
                if 0 <= left < right <= 1 and 0 <= top < bottom <= 1:
                    pm.crop = Crop(left, top, right, bottom,
                                   _float(x.get("Xmp.crs.CropAngle")) or 0.0)

    pm.metadata_date = parse_xmp_datetime(x.get("Xmp.xmp.MetadataDate"))

    # Size
    previews = f.previews()
    preview_sizes = [(p.get_width(), p.get_height()) for p in previews]
    if kind == "JPG":
        width, height = f.pixel_size()
    else:
        width, height = _raw_size(f)
        if not width and preview_sizes:
            width, height = max(preview_sizes, key=lambda s: s[0] * s[1])
    if pm.orientation >= 5:
        width, height = height, width
    pm.width, pm.height = width, height

    # A preview Adobe rendered into a DNG includes all edits.
    if kind == "DNG" and preview_sizes:
        app, made = _dng_preview_info(f)
        if app and any(word in app.lower() for word in ("adobe", "lightroom", "camera raw")):
            w, h = max(preview_sizes, key=lambda s: s[0] * s[1])
            pm.adobe_preview = AdobePreview(app, parse_xmp_datetime(made), w, h)


def _raw_size(f):
    best = (0, 0)
    for group in ["Image"] + ["SubImage%d" % i for i in range(1, 10)]:
        if _int(f.get("Exif.%s.NewSubfileType" % group)) != 0:
            continue
        width = _int(f.get("Exif.%s.ImageWidth" % group))
        height = _int(f.get("Exif.%s.ImageLength" % group))
        if width * height > best[0] * best[1]:
            best = (width, height)
    return best


def _dng_preview_info(f):
    """(PreviewApplicationName, PreviewDateTime) from any IFD of a DNG."""
    app = made = None
    for tag in f.exif_tags():
        if tag.endswith(".PreviewApplicationName") or tag.endswith(".0xc716"):
            app = (f.get(tag) or "").strip() or app
            group = tag.rsplit(".", 1)[0]
            made = f.get(group + ".PreviewDateTime") or f.get(group + ".0xc71b") or made
    return app, made


# ---------------------------------------------------------------- writing

def _now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _check_writable(target, is_new):
    folder = os.path.dirname(os.path.abspath(target))
    name = os.path.basename(target)
    if not os.access(folder, os.W_OK):
        raise MetadataWriteError(
            "Can't save to %s because its folder is read-only." % name)
    if not is_new and not os.access(target, os.W_OK):
        raise MetadataWriteError(
            "Can't save to %s because the file is read-only." % name)


def _seed_from_file(path):
    """Rating, label and keywords already inside a raw file (e.g. set in camera)."""
    try:
        f = exiv.Meta(path)
    except exiv.ExivError:
        return None
    return {
        "rating": parse_rating(f.get("Xmp.xmp.Rating")) if f.has("Xmp.xmp.Rating") else None,
        "label": (f.get("Xmp.xmp.Label") or "").strip(),
        "keywords": dedupe_keywords(f.get_multi("Xmp.dc.subject")),
    }


def write_photo_meta(path, kind=None, dng_mode="auto", *, rating=UNSET,
                     label=UNSET, add_keywords=(), remove_keywords=()):
    """Change rating, label and/or keywords, then return the re-read metadata.

    rating: -1 (Rejected), 0 (no rating) or 1-5. label: text, "" removes it.
    Raises MetadataWriteError with a message meant for people.
    """
    kind = kind or photo_kind(path)
    if rating is not UNSET and int(rating) not in range(-1, 6):
        raise ValueError("rating must be between -1 and 5")
    target, is_sidecar = write_target(path, kind, dng_mode)
    name = os.path.basename(target)
    is_new = is_sidecar and not os.path.exists(target)
    _check_writable(target, is_new)

    try:
        with exiv.LOCK:
            seed = _seed_from_file(path) if is_new else None
            if is_new:
                with open(target, "x", encoding="utf-8") as out:
                    out.write(SIDECAR_TEMPLATE)
            try:
                m = exiv.Meta(target)
                if seed:
                    if seed["rating"] is not None:
                        m.set("Xmp.xmp.Rating", seed["rating"])
                    if seed["label"]:
                        m.set("Xmp.xmp.Label", seed["label"])
                    if seed["keywords"]:
                        m.set_multi("Xmp.dc.subject", seed["keywords"])
                _apply_changes(m, kind, rating, label, add_keywords, remove_keywords)
                # Not for DNG files written in place: that keeps "this DNG was
                # changed after Adobe made its preview" meaningful.
                if is_sidecar or kind == "JPG":
                    m.set("Xmp.xmp.MetadataDate", _now_iso())
                m.save(target)
            except BaseException:
                if is_new:
                    try:
                        os.remove(target)
                    except OSError:
                        pass
                raise
    except exiv.ExivError as e:
        raise MetadataWriteError("Could not save changes to %s (%s)." % (name, e)) from None
    except OSError as e:
        raise MetadataWriteError("Could not save changes to %s (%s)." % (
            name, e.strerror or e)) from None
    return read_photo_meta(path, kind, dng_mode)


def _apply_changes(m, kind, rating, label, add_keywords, remove_keywords):
    if rating is not UNSET:
        rating = int(rating)
        m.set("Xmp.xmp.Rating", rating)
        if kind == "JPG" and m.has("Exif.Image.Rating"):
            stars = max(rating, 0)
            m.set("Exif.Image.Rating", stars)
            if m.has("Exif.Image.RatingPercent"):
                m.set("Exif.Image.RatingPercent", _RATING_PERCENT[stars])

    if label is not UNSET:
        label = (label or "").strip()
        if label:
            m.set("Xmp.xmp.Label", label)
        else:
            m.clear("Xmp.xmp.Label")

    add_keywords = [w for w in add_keywords if w.strip()]
    remove_keywords = [w for w in remove_keywords if w.strip()]
    if not add_keywords and not remove_keywords:
        return
    current = m.get_multi("Xmp.dc.subject")
    if not current and kind == "JPG":
        current = m.get_multi("Iptc.Application2.Keywords")
    keywords = merge_keywords(current, add_keywords, remove_keywords)
    if keywords:
        m.set_multi("Xmp.dc.subject", keywords)
    else:
        m.clear("Xmp.dc.subject")

    if remove_keywords:
        removed = {w.strip().casefold() for w in remove_keywords}
        hierarchy = m.get_multi("Xmp.lr.hierarchicalSubject")
        kept = [h for h in hierarchy if h.split("|")[-1].strip().casefold() not in removed]
        if len(kept) != len(hierarchy):
            if kept:
                m.set_multi("Xmp.lr.hierarchicalSubject", kept)
            else:
                m.clear("Xmp.lr.hierarchicalSubject")

    if kind == "JPG" and m.has("Iptc.Application2.Keywords"):
        if keywords:
            m.set_multi("Iptc.Application2.Keywords", keywords)
        else:
            m.clear("Iptc.Application2.Keywords")
