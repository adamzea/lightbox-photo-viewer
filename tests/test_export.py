import math
import os

import pytest
from PIL import Image

from fixtures import make_dng, make_jpeg, make_nef, write_sidecar
from lightbox import exiv
from lightbox.export import ExportOptions, export_photo, find_raw_converter, output_path_for
from lightbox.geometry import adobe_crop_box, apply_adobe_crop, orient_image
from lightbox.metadata import Crop, read_photo_meta, write_photo_meta


def opts(tmp_path, **kw):
    kw.setdefault("dest_folder", str(tmp_path / "out"))
    return ExportOptions(**kw)


def run(path, kind, options):
    return export_photo(path, kind, read_photo_meta(path, kind), options)


# ------------------------------------------------------------------ geometry

def test_plain_crop():
    img = Image.new("RGB", (400, 200))
    out = apply_adobe_crop(img, Crop(0.25, 0.25, 0.75, 0.75))
    assert out.size == (200, 100)


def test_rotated_crop_matches_pillow_rotation():
    # A single marker pixel lands where adobe_crop_box's turn() says it does.
    img = Image.new("RGB", (300, 200), (0, 0, 0))
    img.putpixel((250, 50), (255, 255, 255))
    angle = 20.0
    rotated = img.rotate(angle, resample=Image.Resampling.NEAREST, expand=True)
    crop = Crop(250 / 300.0, 50 / 200.0, 251 / 300.0, 51 / 200.0, angle)
    canvas_w, canvas_h, box = adobe_crop_box(300, 200, crop)
    # Pillow rounds its canvas up; apply_adobe_crop shifts the box by half the difference.
    dx = (rotated.size[0] - canvas_w) / 2.0
    dy = (rotated.size[1] - canvas_h) / 2.0
    assert 0 <= dx <= 1.5 and 0 <= dy <= 1.5
    bright = [(x, y) for x in range(rotated.size[0]) for y in range(rotated.size[1])
              if rotated.getpixel((x, y))[0] > 128]
    cx = sum(x for x, _ in bright) / len(bright)
    cy = sum(y for _, y in bright) / len(bright)
    assert math.hypot(cx - (box[0] + dx), cy - (box[1] + dy)) < 2.0


def test_rotated_centered_crop_keeps_size():
    img = Image.new("RGB", (200, 200))
    out = apply_adobe_crop(img, Crop(0.25, 0.25, 0.75, 0.75, 90.0))
    assert abs(out.size[0] - 100) <= 1 and abs(out.size[1] - 100) <= 1


def test_orientation():
    assert orient_image(Image.new("RGB", (300, 200)), 6).size == (200, 300)
    assert orient_image(Image.new("RGB", (300, 200)), 3).size == (300, 200)


# ------------------------------------------------------------------ JPG export

def test_jpg_resize_and_quality(tmp_path):
    src = make_jpeg(str(tmp_path / "big.jpg"), size=(3000, 2000))
    r = run(src, "JPG", opts(tmp_path, longest_side=1000))
    assert r.ok, r.notes
    with Image.open(r.output) as img:
        assert img.format == "JPEG"
        assert img.size == (1000, 667)
    low = run(src, "JPG", opts(tmp_path, quality=30, suffix="-low"))
    high = run(src, "JPG", opts(tmp_path, quality=95, suffix="-high"))
    assert os.path.getsize(low.output) < os.path.getsize(high.output)


@pytest.mark.parametrize("fmt,pil", [("PNG", "PNG"), ("TIFF", "TIFF"), ("WebP", "WEBP")])
def test_other_formats(tmp_path, fmt, pil):
    src = make_jpeg(str(tmp_path / "a.jpg"))
    r = run(src, "JPG", opts(tmp_path, format=fmt, longest_side=300))
    assert r.ok, r.notes
    with Image.open(r.output) as img:
        assert img.format == pil
        assert img.size == (300, 200)


def test_no_enlarge_and_original_size(tmp_path):
    src = make_jpeg(str(tmp_path / "small.jpg"), size=(500, 300))
    r = run(src, "JPG", opts(tmp_path, longest_side=2000))
    assert r.size == (500, 300)
    r = run(src, "JPG", opts(tmp_path, longest_side=1000, no_enlarge=False, suffix="-up"))
    assert r.size == (1000, 600)
    r = run(src, "JPG", opts(tmp_path, limit_size=False, suffix="-orig"))
    assert r.size == (500, 300)


def test_jpg_orientation_is_baked_in(tmp_path):
    src = make_jpeg(str(tmp_path / "rot.jpg"), size=(300, 200), orientation=6)
    r = run(src, "JPG", opts(tmp_path))
    with Image.open(r.output) as img:
        assert img.size == (200, 300)
    with exiv.LOCK:
        assert exiv.Meta(r.output).get("Exif.Image.Orientation") == "1"


# Review Focus 4: RAW+JPEG pairs and name conflicts.
def test_name_conflicts(tmp_path):
    nef = make_nef(str(tmp_path / "DSC_1.NEF"))
    jpg = make_jpeg(str(tmp_path / "DSC_1.JPG"))
    o = opts(tmp_path)
    first = run(nef, "RAW", o)
    second = run(jpg, "JPG", o)
    assert os.path.basename(first.output) == "DSC_1.jpg"
    assert os.path.basename(second.output) == "DSC_1-2.jpg"
    skipped = run(jpg, "JPG", opts(tmp_path, conflict="skip"))
    assert skipped.skipped and skipped.output is None
    replaced = run(jpg, "JPG", opts(tmp_path, conflict="replace"))
    assert os.path.basename(replaced.output) == "DSC_1.jpg"
    reserved = {os.path.join(o.dest_folder, "DSC_1-3.jpg")}
    os.remove(second.output)
    assert os.path.basename(output_path_for(jpg, o, reserved)) == "DSC_1-2.jpg"


def test_replace_never_overwrites_the_source(tmp_path):
    src = make_jpeg(str(tmp_path / "self.jpg"))
    size_before = os.path.getsize(src)
    r = run(src, "JPG", ExportOptions(dest_folder=str(tmp_path), conflict="replace",
                                      longest_side=100))
    assert r.ok
    assert os.path.basename(r.output) == "self-2.jpg"
    assert os.path.getsize(src) == size_before


def test_photo_info_is_copied_without_gps(tmp_path):
    src = make_jpeg(str(tmp_path / "info.jpg"))
    with exiv.LOCK:
        m = exiv.Meta(src)
        m.set("Exif.GPSInfo.GPSLatitudeRef", "N")
        m.set("Exif.GPSInfo.GPSLatitude", "45/1 30/1 0/1")
        m.save()
    write_photo_meta(src, "JPG", rating=4, label="Green", add_keywords=["sea"])
    r = run(src, "JPG", opts(tmp_path))
    with exiv.LOCK:
        out = exiv.Meta(r.output)
        assert out.get("Xmp.xmp.Rating") == "4"
        assert out.get("Xmp.xmp.Label") == "Green"
        assert out.get_multi("Xmp.dc.subject") == ["sea"]
        assert out.get("Exif.Image.Model") == "TestCam 1"
        assert not out.has("Exif.GPSInfo.GPSLatitude")
    r = run(src, "JPG", opts(tmp_path, include_gps=True, suffix="-gps"))
    with exiv.LOCK:
        assert exiv.Meta(r.output).has("Exif.GPSInfo.GPSLatitude")
    r = run(src, "JPG", opts(tmp_path, include_info=False, suffix="-bare"))
    with exiv.LOCK:
        assert not exiv.Meta(r.output).has("Xmp.xmp.Rating")


# ------------------------------------------------------------------ raw export

def test_dng_adobe_preview_is_used_without_cropping_twice(tmp_path):
    src = make_dng(str(tmp_path / "edited.dng"), adobe_preview=True, preview_size=(900, 600))
    with exiv.LOCK:
        m = exiv.Meta(src)
        for tag, value in [("Xmp.crs.HasSettings", "True"), ("Xmp.crs.HasCrop", "True"),
                           ("Xmp.crs.CropLeft", "0"), ("Xmp.crs.CropTop", "0"),
                           ("Xmp.crs.CropRight", "0.5"), ("Xmp.crs.CropBottom", "0.5")]:
            m.set(tag, value)
        m.save()
    r = run(src, "DNG", opts(tmp_path, limit_size=False))
    assert r.ok, r.notes
    assert r.size == (900, 600)
    text = " ".join(r.notes)
    assert "Adobe's edited preview" in text
    assert "crop" not in text.lower().replace("lightroom/camera raw edits", "")
    small = run(src, "DNG", opts(tmp_path, longest_side=2048, suffix="-big"))
    assert any("only 900 pixels" in n for n in small.notes)


def test_dng_preview_older_than_changes_warns(tmp_path):
    src = make_dng(str(tmp_path / "stale.dng"), adobe_preview=True,
                   made_at="2024-05-01T12:00:00+00:00")
    with exiv.LOCK:
        m = exiv.Meta(src)
        m.set("Xmp.xmp.MetadataDate", "2024-06-01T12:00:00+00:00")
        m.save()
    r = run(src, "DNG", opts(tmp_path))
    assert any(n.startswith("Warning:") for n in r.notes)


def test_nef_camera_jpeg_with_crop(tmp_path):
    src = make_nef(str(tmp_path / "DSC_9.NEF"), size=(600, 400), orientation=1)
    write_sidecar(str(tmp_path / "DSC_9.xmp"),
                  'crs:HasSettings="True" crs:HasCrop="True" crs:CropLeft="0.5" '
                  'crs:CropTop="0" crs:CropRight="1" crs:CropBottom="1" '
                  'crs:Exposure2012="+1.00" tiff:Orientation="6"')
    r = run(src, "RAW", opts(tmp_path, limit_size=False))
    assert r.ok, r.notes
    # Right half (300 x 400) of the stored image, then turned for orientation 6.
    assert r.size == (400, 300)
    text = " ".join(r.notes)
    assert "camera's built-in JPEG" in text
    assert "Applied the Lightroom/Camera Raw crop" in text
    assert "were not applied" in text
    with Image.open(r.output) as img:
        # The right half of the pattern is blue.
        red, green, blue = img.convert("RGB").getpixel((img.size[0] // 2, img.size[1] // 2))
        assert blue > red
    off = run(src, "RAW", opts(tmp_path, limit_size=False, apply_crop=False, suffix="-full"))
    assert off.size == (400, 600)


@pytest.mark.skipif(find_raw_converter() is None, reason="no raw converter installed")
def test_dng_raw_conversion(tmp_path):
    src = make_dng(str(tmp_path / "cfa.dng"), size=(64, 48))
    r = run(src, "DNG", opts(tmp_path, raw_source="convert", use_adobe_preview=False,
                             limit_size=False))
    assert r.ok, r.notes
    assert any("Converted from the raw data" in n for n in r.notes), r.notes
    w, h = r.size
    assert 56 <= w <= 64 and 40 <= h <= 48


def test_raw_conversion_failure_falls_back_to_preview(tmp_path, monkeypatch):
    import lightbox.export as export
    monkeypatch.setattr(export, "find_raw_converter", lambda: None)
    src = make_nef(str(tmp_path / "DSC_5.NEF"))
    r = run(src, "RAW", opts(tmp_path, raw_source="convert"))
    assert r.ok
    assert any("Raw conversion failed" in n for n in r.notes)


def test_unreadable_source_fails_cleanly(tmp_path):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"nope")
    r = run(str(bad), "JPG", opts(tmp_path))
    assert not r.ok
    assert r.notes
    assert not os.listdir(str(tmp_path / "out"))
