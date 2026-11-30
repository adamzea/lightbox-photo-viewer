"""Exporting photos to JPEG, PNG, TIFF or WebP.

What carries over from Lightroom / Camera Raw ("Option 1" in the design):

* The crop and straighten from crs:Crop* are applied to every file.
* A DNG whose preview was rendered by Adobe software uses that preview, which
  already shows every edit (crop included).
* Other edits (exposure, color, ...) can't be reproduced, and every export
  result says so when a photo has them.
"""

import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from PIL import Image, UnidentifiedImageError

from . import exiv
from .geometry import apply_adobe_crop, fit_longest_side, orient_image
from .metadata import newer_than, read_photo_meta
from .previews import raw_preview_image_bytes

# name -> (file extension, Pillow format)
FORMATS = {
    "JPEG": ("jpg", "JPEG"),
    "PNG": ("png", "PNG"),
    "TIFF": ("tif", "TIFF"),
    "WebP": ("webp", "WEBP"),
}
FORMAT_ORDER = ("JPEG", "PNG", "TIFF", "WebP")
QUALITY_FORMATS = ("JPEG", "WebP")

EXIF_COPY = (
    "Exif.Image.Make", "Exif.Image.Model", "Exif.Image.Artist", "Exif.Image.Copyright",
    "Exif.Photo.DateTimeOriginal", "Exif.Photo.DateTimeDigitized",
    "Exif.Photo.OffsetTimeOriginal", "Exif.Photo.ExposureTime", "Exif.Photo.FNumber",
    "Exif.Photo.ExposureProgram", "Exif.Photo.ISOSpeedRatings",
    "Exif.Photo.ExposureBiasValue", "Exif.Photo.MeteringMode", "Exif.Photo.Flash",
    "Exif.Photo.FocalLength", "Exif.Photo.FocalLengthIn35mmFilm", "Exif.Photo.LensMake",
    "Exif.Photo.LensModel", "Exif.Photo.WhiteBalance",
)
XMP_COPY_TEXT = ("Xmp.dc.rights", "Xmp.dc.title", "Xmp.dc.description")
XMP_COPY_LIST = ("Xmp.dc.creator", "Xmp.lr.hierarchicalSubject")


@dataclass
class ExportOptions:
    format: str = "JPEG"
    limit_size: bool = True
    longest_side: int = 2048
    no_enlarge: bool = True
    quality: int = 85
    dest_folder: str = ""
    suffix: str = ""
    conflict: str = "number"            # "number", "replace" or "skip"
    use_adobe_preview: bool = True
    raw_source: str = "camera_jpeg"     # "camera_jpeg" or "convert"
    apply_crop: bool = True
    include_info: bool = True
    include_gps: bool = False
    dng_mode: str = "embedded"


@dataclass
class ExportResult:
    source: str
    output: Optional[str] = None
    ok: bool = False
    skipped: bool = False
    notes: List[str] = field(default_factory=list)
    size: Tuple[int, int] = (0, 0)


class ExportError(Exception):
    pass


class RawConversionError(Exception):
    pass


# ---------------------------------------------------------------- naming

def _clean_suffix(suffix):
    return "".join(ch for ch in (suffix or "") if ch not in "/\\\0")


def output_path_for(src, opts, reserved=()):
    """Where the export of src goes, or None when it should be skipped."""
    ext = FORMATS[opts.format][0]
    stem = os.path.splitext(os.path.basename(src))[0] + _clean_suffix(opts.suffix)
    path = os.path.join(opts.dest_folder, "%s.%s" % (stem, ext))

    def taken(candidate):
        return os.path.exists(candidate) or candidate in reserved

    def is_source(candidate):
        try:
            return os.path.exists(candidate) and os.path.samefile(candidate, src)
        except OSError:
            return False

    if not taken(path):
        return path
    if opts.conflict == "skip":
        return None
    if opts.conflict == "replace" and path not in reserved and not is_source(path):
        return path
    number = 2
    while True:
        candidate = os.path.join(opts.dest_folder, "%s-%d.%s" % (stem, number, ext))
        if not taken(candidate):
            return candidate
        number += 1


# ---------------------------------------------------------------- raw files

def find_raw_converter():
    """"rawpy", "dcraw_emu", "dcraw", or None when nothing is installed."""
    if importlib.util.find_spec("rawpy") is not None:
        return "rawpy"
    for tool in ("dcraw_emu", "dcraw"):
        if shutil.which(tool):
            return tool
    return None


def convert_raw(path):
    """Decode raw sensor data to an 8-bit sRGB image in stored orientation."""
    tool = find_raw_converter()
    if tool is None:
        raise RawConversionError(
            "no raw converter is installed (install the libraw-bin package)")
    if tool == "rawpy":
        import rawpy
        try:
            with rawpy.imread(path) as raw:
                rgb = raw.postprocess(use_camera_wb=True, output_bps=8, user_flip=0)
        except Exception as e:
            raise RawConversionError(str(e)) from None
        return Image.fromarray(rgb), "LibRaw (rawpy)"

    with tempfile.TemporaryDirectory(prefix="lightbox-raw-") as tmp:
        out = os.path.join(tmp, "converted.tiff")
        if tool == "dcraw_emu":
            command = [tool, "-w", "-T", "-t", "0", "-Z", out, path]
            stdout = subprocess.DEVNULL
        else:
            command = [tool, "-w", "-T", "-t", "0", "-c", path]
            stdout = open(out, "wb")
        try:
            done = subprocess.run(command, stdout=stdout, stderr=subprocess.PIPE,
                                  timeout=600)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RawConversionError(str(e)) from None
        finally:
            if stdout is not subprocess.DEVNULL:
                stdout.close()
        produced = os.path.exists(out) and os.path.getsize(out) > 0
        if done.returncode != 0 or not produced:
            message = done.stderr.decode("utf-8", "replace").strip().splitlines()
            raise RawConversionError(message[-1] if message else "the converter failed")
        with Image.open(out) as img:
            img.load()
            converted = img.copy()
    return converted, "LibRaw (dcraw_emu)" if tool == "dcraw_emu" else "dcraw"


def _open_bytes(data):
    img = Image.open(io.BytesIO(data))
    img.load()
    return img


def _camera_preview(path, kind):
    found = raw_preview_image_bytes(path, None)
    if not found:
        return None, None
    data, width, height = found
    what = "the camera's built-in JPEG" if kind == "NEF" else "the preview stored in the DNG"
    return _open_bytes(data), "Used %s (%d × %d pixels)." % (what, width, height)


# ---------------------------------------------------------------- export

def load_source(path, kind, meta, opts):
    """(upright image, ICC profile or None, notes) ready for resizing."""
    notes = []
    img = None
    edits_included = False

    if kind == "JPG":
        img = Image.open(path)
        img.load()
    elif kind == "DNG" and opts.use_adobe_preview and meta.adobe_preview:
        found = raw_preview_image_bytes(path, None)
        if found:
            data, width, height = found
            img = _open_bytes(data)
            edits_included = True
            preview = meta.adobe_preview
            when = preview.made_at.strftime(" on %Y-%m-%d at %H:%M") if preview.made_at else ""
            notes.append("Used Adobe's edited preview stored in the DNG (%d × %d pixels, "
                         "made by %s%s). It includes the Lightroom/Camera Raw edits."
                         % (width, height, preview.application, when))
            if newer_than(meta.metadata_date, preview.made_at):
                notes.append("Warning: this DNG was changed in Adobe software after the "
                             "preview was made, so the newest edits may be missing. In "
                             "Lightroom Classic, choose Metadata > Update DNG Previews "
                             "& Metadata.")
            longest = max(width, height)
            full = max(meta.width, meta.height)
            if opts.limit_size and longest < opts.longest_side:
                notes.append("Adobe's preview is only %d pixels on its long side, so this "
                             "export can't be larger. For bigger exports, set Lightroom to "
                             "make full-size DNG previews and update them." % longest)
            elif not opts.limit_size and full and longest < full * 0.95:
                notes.append("Adobe's preview is %d pixels on its long side, smaller than "
                             "the full photo (%d pixels). For full-size exports, set "
                             "Lightroom to make full-size DNG previews and update them."
                             % (longest, full))

    if img is None:  # raw file: camera preview or a fresh conversion
        if opts.raw_source == "convert":
            try:
                img, tool = convert_raw(path)
                notes.append("Converted from the raw data with %s." % tool)
            except RawConversionError as e:
                img, note = _camera_preview(path, kind)
                if img is None:
                    raise ExportError("Raw conversion failed (%s) and the file has no "
                                      "preview to use instead." % e) from None
                notes.append("Raw conversion failed (%s). %s" % (e, note))
        else:
            img, note = _camera_preview(path, kind)
            if img is not None:
                notes.append(note)
            else:
                try:
                    img, tool = convert_raw(path)
                except RawConversionError as e:
                    raise ExportError("This raw file has no preview and could not be "
                                      "converted (%s)." % e) from None
                notes.append("This raw file has no preview, so it was converted from the "
                             "raw data with %s." % tool)

    icc = img.info.get("icc_profile")
    if img.mode == "CMYK":
        img = img.convert("RGB")
        icc = None
    elif img.mode not in ("RGB", "RGBA", "L"):
        img = img.convert("RGB")

    if not edits_included and meta.crop:
        if opts.apply_crop:
            img = apply_adobe_crop(img, meta.crop)
            notes.append("Applied the Lightroom/Camera Raw crop%s."
                         % (" and straighten" if abs(meta.crop.angle) >= 1e-6 else ""))
        else:
            notes.append("The Lightroom/Camera Raw crop was not applied (turned off).")
    img = orient_image(img, meta.orientation)
    if meta.has_adobe_edits and not edits_included:
        notes.append("Other Lightroom/Camera Raw edits (exposure, color and so on) were "
                     "not applied: Adobe's processing isn't available on Linux.")
    return img, icc, notes


def _save(img, target, opts, icc):
    pil_format = FORMATS[opts.format][1]
    params = {}
    if icc:
        params["icc_profile"] = icc
    if opts.format == "JPEG":
        if img.mode != "RGB" and img.mode != "L":
            img = img.convert("RGB")
        quality = max(1, min(100, int(opts.quality)))
        params.update(quality=quality, optimize=True, subsampling=0 if quality >= 90 else 2)
    elif opts.format == "WebP":
        params.update(quality=max(1, min(100, int(opts.quality))), method=4)
    elif opts.format == "PNG":
        params.update(compress_level=6)
    elif opts.format == "TIFF":
        params.update(compression="tiff_lzw")
    img.save(target, format=pil_format, **params)


def copy_photo_info(src, meta, out, opts):
    """Copy camera details, rating, label and keywords into an exported file."""
    with exiv.LOCK:
        source = exiv.Meta(src)
        xmp_source = exiv.Meta(meta.sidecar_path) if meta.sidecar_path else source
        target = exiv.Meta(out)

        def copy(tag, reader=source):
            value = reader.get(tag)
            if value:
                try:
                    target.set(tag, value)
                except exiv.ExivError:
                    pass

        for tag in EXIF_COPY:
            copy(tag)
        if meta.lens and not source.has("Exif.Photo.LensModel"):
            target.set("Exif.Photo.LensModel", meta.lens)
        if opts.include_gps:
            for tag in source.exif_tags():
                if tag.startswith("Exif.GPSInfo."):
                    copy(tag)
        target.set("Exif.Image.Orientation", 1)
        target.set("Exif.Image.Software", "Lightbox Photo Viewer")

        if meta.rating:
            target.set("Xmp.xmp.Rating", meta.rating)
        if meta.label:
            target.set("Xmp.xmp.Label", meta.label)
        if meta.keywords:
            target.set_multi("Xmp.dc.subject", meta.keywords)
        for tag in XMP_COPY_TEXT:
            copy(tag, xmp_source)
        for tag in XMP_COPY_LIST:
            values = xmp_source.get_multi(tag)
            if values:
                try:
                    target.set_multi(tag, values)
                except exiv.ExivError:
                    pass
        target.save()


def export_photo(path, kind, meta, opts, reserved=()):
    """Export one photo. Never raises; problems are reported in the result."""
    result = ExportResult(source=path)
    try:
        if meta is None or meta.error:
            meta = read_photo_meta(path, kind, opts.dng_mode)
        os.makedirs(opts.dest_folder, exist_ok=True)
        out = output_path_for(path, opts, reserved)
        if out is None:
            result.skipped = True
            result.ok = True
            result.notes.append("Skipped: a file with that name already exists.")
            return result
        img, icc, notes = load_source(path, kind, meta, opts)
        result.notes.extend(notes)
        if opts.limit_size:
            size = fit_longest_side(img.size[0], img.size[1], opts.longest_side,
                                    enlarge=not opts.no_enlarge)
            if size != img.size:
                img = img.resize(size, Image.Resampling.LANCZOS, reducing_gap=3.0)
        tmp = os.path.join(opts.dest_folder,
                           ".%s.%d.lightbox-tmp" % (os.path.basename(out), os.getpid()))
        try:
            _save(img, tmp, opts, icc)
            if opts.include_info:
                try:
                    copy_photo_info(path, meta, tmp, opts)
                except exiv.ExivError as e:
                    result.notes.append("The photo information could not be added (%s)." % e)
            os.replace(tmp, out)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        result.output = out
        result.size = img.size
        result.ok = True
    except ExportError as e:
        result.notes.append(str(e))
    except UnidentifiedImageError:
        result.notes.append("Could not export: the file isn't a readable photo "
                            "(it may be damaged or incomplete).")
    except OSError as e:
        result.notes.append("Could not export: %s." % (e.strerror or e))
    except Exception as e:  # keep going with the other photos
        result.notes.append("Could not export: %s." % e)
    return result
