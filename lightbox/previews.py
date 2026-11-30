"""Turning photos into pixbufs: JPG decoding and raw-file embedded previews."""

import io

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402

from . import exiv  # noqa: E402


def choose_preview(sizes, min_side=None):
    """Index of the smallest preview whose longest side is at least min_side.

    With no min_side, or when none is big enough, the largest is chosen.
    """
    if not sizes:
        return None
    order = sorted(range(len(sizes)), key=lambda i: sizes[i][0] * sizes[i][1])
    if min_side:
        for i in order:
            if max(sizes[i]) >= min_side:
                return i
    return order[-1]


def raw_preview_image_bytes(path, min_side=None):
    """(encoded bytes, width, height) of an embedded preview, or None."""
    try:
        with exiv.LOCK:
            meta = exiv.Meta(path)
            props = meta.previews()
            if not props:
                return None
            sizes = [(p.get_width(), p.get_height()) for p in props]
            index = choose_preview(sizes, min_side)
            data = meta.preview_bytes(props[index])
    except exiv.ExivError:
        return None
    if not data:
        return None
    return data, sizes[index][0], sizes[index][1]


def _scaled_size(width, height, max_side):
    longest = max(width, height)
    if not max_side or longest <= max_side:
        return width, height
    scale = max_side / float(longest)
    return max(1, round(width * scale)), max(1, round(height * scale))


def pixbuf_from_bytes(data, max_side=None):
    """Decode image bytes, shrinking (never enlarging) to max_side."""
    loader = GdkPixbuf.PixbufLoader()

    def on_size_prepared(ldr, width, height):
        new_w, new_h = _scaled_size(width, height, max_side)
        if (new_w, new_h) != (width, height):
            ldr.set_size(new_w, new_h)

    loader.connect("size-prepared", on_size_prepared)
    try:
        loader.write(data)
        loader.close()
        pixbuf = loader.get_pixbuf()
    except GLib.Error:
        try:
            loader.close()
        except GLib.Error:
            pass
        pixbuf = None
    if pixbuf is None:
        pixbuf = _pixbuf_via_pillow(data, max_side)
    return pixbuf


def _pixbuf_via_pillow(data, max_side):
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            img = img.convert("RGB")
            if max_side:
                img.thumbnail((max_side, max_side))
            width, height = img.size
            raw = img.tobytes()
    except Exception:
        return None
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(raw), GdkPixbuf.Colorspace.RGB, False, 8,
        width, height, width * 3)


def orient_pixbuf(pixbuf, orientation):
    """Apply an EXIF orientation (1-8) so the picture shows upright."""
    rot = GdkPixbuf.PixbufRotation
    if orientation == 2:
        return pixbuf.flip(True)
    if orientation == 3:
        return pixbuf.rotate_simple(rot.UPSIDEDOWN)
    if orientation == 4:
        return pixbuf.flip(False)
    if orientation == 5:
        return pixbuf.rotate_simple(rot.CLOCKWISE).flip(True)
    if orientation == 6:
        return pixbuf.rotate_simple(rot.CLOCKWISE)
    if orientation == 7:
        return pixbuf.rotate_simple(rot.COUNTERCLOCKWISE).flip(True)
    if orientation == 8:
        return pixbuf.rotate_simple(rot.COUNTERCLOCKWISE)
    return pixbuf


def load_pixbuf(path, kind, max_side=None, orientation=1):
    """A displayable, upright pixbuf of a photo, or None if it can't be read.

    JPG files are decoded directly. DNG and NEF files use the embedded preview
    that best fits max_side (the largest one when max_side is None).
    """
    try:
        if kind == "JPG":
            with open(path, "rb") as f:
                data = f.read()
            if not data:
                return None
            pixbuf = pixbuf_from_bytes(data, max_side)
        else:
            found = raw_preview_image_bytes(path, max_side)
            if not found:
                return None
            pixbuf = pixbuf_from_bytes(found[0], max_side)
    except OSError:
        return None
    if pixbuf is None:
        return None
    return orient_pixbuf(pixbuf, orientation)


def fit_pixbuf(pixbuf, max_side):
    """Shrink a pixbuf so its longest side is at most max_side."""
    width, height = pixbuf.get_width(), pixbuf.get_height()
    new_w, new_h = _scaled_size(width, height, max_side)
    if (new_w, new_h) == (width, height):
        return pixbuf
    return pixbuf.scale_simple(new_w, new_h, GdkPixbuf.InterpType.BILINEAR)
