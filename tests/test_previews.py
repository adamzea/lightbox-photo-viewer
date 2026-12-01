import os

from fixtures import make_dng, make_jpeg, make_nef
from lightbox.previews import choose_preview, load_pixbuf, raw_preview_image_bytes
from lightbox.thumbcache import ThumbCache


def test_choose_preview():
    sizes = [(160, 120), (640, 424), (6000, 4000)]
    assert choose_preview(sizes, 256) == 1
    assert choose_preview(sizes, 8000) == 2
    assert choose_preview(sizes, None) == 2
    assert choose_preview([], 100) is None


def test_nef_preview_is_found_and_oriented(tmp_path):
    p = make_nef(str(tmp_path / "a.NEF"), size=(600, 400))
    data, w, h = raw_preview_image_bytes(p, None)
    assert (w, h) == (600, 400)
    assert data[:2] == b"\xff\xd8"
    small = raw_preview_image_bytes(p, 100)
    assert small[1] == 160
    pb = load_pixbuf(p, "RAW", 256, orientation=6)
    assert pb.get_height() > pb.get_width()
    assert max(pb.get_width(), pb.get_height()) == 256


def test_dng_preview(tmp_path):
    p = make_dng(str(tmp_path / "a.dng"), adobe_preview=True)
    pb = load_pixbuf(p, "DNG", None, 1)
    assert (pb.get_width(), pb.get_height()) == (600, 400)


def test_dng_preview_stored_as_jpeg_tiff_strip(tmp_path):
    # Many phone DNGs keep their only preview as a JPEG-compressed TIFF
    # strip; exiv2 hands it over wrapped in a TIFF that libtiff can't decode.
    p = make_dng(str(tmp_path / "phone.dng"), preview_size=(800, 600), orientation=6,
                 preview_in_strip=True)
    data, w, h = raw_preview_image_bytes(p, None)
    assert (w, h) == (800, 600)
    assert data[:2] == b"\xff\xd8"
    pb = load_pixbuf(p, "DNG", 256, 6)
    assert pb is not None
    assert (pb.get_width(), pb.get_height()) == (192, 256)
    full = load_pixbuf(p, "DNG", None, 1)
    assert (full.get_width(), full.get_height()) == (800, 600)


def test_jpg_never_enlarged(tmp_path):
    p = make_jpeg(str(tmp_path / "a.jpg"), size=(300, 200))
    pb = load_pixbuf(p, "JPG", 1000, 1)
    assert (pb.get_width(), pb.get_height()) == (300, 200)
    pb = load_pixbuf(p, "JPG", 150, 8)
    assert (pb.get_width(), pb.get_height()) == (100, 150)


# Review Focus 3: damaged files give no pixbuf instead of an error.
def test_damaged_files_have_no_preview(tmp_path):
    empty = tmp_path / "e.jpg"
    empty.write_bytes(b"")
    junk = tmp_path / "j.jpg"
    junk.write_bytes(b"\xff\xd8garbage" * 20)
    raw = tmp_path / "j.NEF"
    raw.write_bytes(b"II*\x00garbage")
    assert load_pixbuf(str(empty), "JPG", 128, 1) is None
    assert load_pixbuf(str(junk), "JPG", 128, 1) is None
    assert load_pixbuf(str(raw), "RAW", 128, 1) is None
    assert load_pixbuf(str(tmp_path / "missing.jpg"), "JPG", 128, 1) is None


def test_thumbnail_cache(tmp_path):
    photo = make_jpeg(str(tmp_path / "a.jpg"))
    mtime = os.path.getmtime(photo)
    cache = ThumbCache(base=str(tmp_path / "cache"))
    assert cache.size_class(192) == ("large", 256)
    pb = load_pixbuf(photo, "JPG", 256, 1)
    assert cache.store(photo, mtime, pb, 192, 1)
    loaded = cache.load(photo, mtime, 192, 1)
    assert loaded is not None
    assert loaded.get_option("tEXt::Thumb::URI").startswith("file:///")
    assert loaded.get_option("tEXt::Thumb::MTime") == str(int(mtime))
    assert cache.load(photo, mtime + 5, 192, 1) is None
    assert cache.load(photo, mtime, 192, 6) is None
    folder = os.path.join(str(tmp_path / "cache"), "large")
    (name,) = os.listdir(folder)
    assert oct(os.stat(os.path.join(folder, name)).st_mode & 0o777) == "0o600"
