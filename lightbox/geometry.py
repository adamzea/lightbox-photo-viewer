"""Orientation and Lightroom crop geometry for Pillow images."""

import math

from PIL import Image

_TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def orient_image(img, orientation):
    """Apply an EXIF orientation (1-8) so the picture is upright."""
    op = _TRANSPOSE.get(orientation)
    return img.transpose(op) if op is not None else img


def adobe_crop_box(width, height, crop):
    """Crop box for a Lightroom / Camera Raw crop.

    crs:CropLeft/Top/Right/Bottom are fractions of the stored (not yet
    oriented) image. With a CropAngle, the image is turned counterclockwise by
    that many degrees about its center, onto a canvas big enough to hold it,
    and the two stored corners, turned the same way, span the crop. This
    follows darktable's Lightroom import.

    Returns (canvas_width, canvas_height, (x0, y0, x1, y1)).
    """
    angle = math.radians(crop.angle or 0.0)
    if abs(crop.angle or 0.0) < 1e-6:
        box = (crop.left * width, crop.top * height, crop.right * width, crop.bottom * height)
        return width, height, box
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    canvas_w = abs(width * cos_a) + abs(height * sin_a)
    canvas_h = abs(width * sin_a) + abs(height * cos_a)

    def turn(x, y):
        dx, dy = x - width / 2.0, y - height / 2.0
        return (dx * cos_a + dy * sin_a + canvas_w / 2.0,
                -dx * sin_a + dy * cos_a + canvas_h / 2.0)

    x0, y0 = turn(crop.left * width, crop.top * height)
    x1, y1 = turn(crop.right * width, crop.bottom * height)
    box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    return canvas_w, canvas_h, box


def apply_adobe_crop(img, crop):
    """Crop (and straighten) a stored-orientation image like Lightroom does."""
    width, height = img.size
    canvas_w, canvas_h, box = adobe_crop_box(width, height, crop)
    if abs(crop.angle or 0.0) >= 1e-6:
        img = img.rotate(crop.angle, resample=Image.Resampling.BICUBIC, expand=True)
        # Pillow rounds the canvas; shift the box to match its real size.
        dx = (img.size[0] - canvas_w) / 2.0
        dy = (img.size[1] - canvas_h) / 2.0
        box = (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)
    x0 = max(0, int(round(box[0])))
    y0 = max(0, int(round(box[1])))
    x1 = min(img.size[0], int(round(box[2])))
    y1 = min(img.size[1], int(round(box[3])))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return img
    return img.crop((x0, y0, x1, y1))


def fit_longest_side(width, height, longest, enlarge=False):
    """New (width, height) whose longest side is `longest`."""
    current = max(width, height)
    if current == 0 or (current <= longest and not enlarge):
        return width, height
    scale = longest / float(current)
    return max(1, round(width * scale)), max(1, round(height * scale))
