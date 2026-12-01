import hashlib
import os

import pytest

from fixtures import make_dng, make_jpeg, make_nef, write_sidecar
from lightbox import exiv
from lightbox.metadata import (MetadataWriteError, read_photo_meta, sidecar_path_for,
                               write_photo_meta)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def xmp_values(path, prefix):
    with exiv.LOCK:
        m = exiv.Meta(path)
        return {t: m.get(t) for t in m.xmp_tags() if t.startswith(prefix)}


# ------------------------------------------------------------------ JPG

def test_jpg_round_trip(tmp_path):
    p = make_jpeg(str(tmp_path / "a.jpg"))
    meta = write_photo_meta(p, "JPG", rating=3, label="Red", add_keywords=["a", "b"])
    assert (meta.rating, meta.label, meta.keywords) == (3, "Red", ["a", "b"])
    again = read_photo_meta(p, "JPG")
    assert (again.rating, again.label, again.keywords) == (3, "Red", ["a", "b"])
    assert again.storage == "Inside the JPG file"
    assert again.camera == "TestMaker TestCam 1"
    assert again.date_taken.year == 2024
    assert (again.width, again.height) == (600, 400)


def test_rejected_and_label_removal(tmp_path):
    p = make_jpeg(str(tmp_path / "a.jpg"))
    write_photo_meta(p, "JPG", rating=-1, label="Blue")
    meta = write_photo_meta(p, "JPG", label="")
    assert meta.rating == -1
    assert meta.label == ""
    assert "Xmp.xmp.Label" not in xmp_values(p, "Xmp.xmp.")


def test_keyword_merge_and_hierarchy(tmp_path):
    p = make_jpeg(str(tmp_path / "a.jpg"))
    write_photo_meta(p, "JPG", add_keywords=["dog", "Cat"])
    with exiv.LOCK:
        m = exiv.Meta(p)
        m.set_multi("Xmp.lr.hierarchicalSubject", ["Animals|Dog", "Animals|Cat"])
        m.save()
    meta = write_photo_meta(p, "JPG", add_keywords=["Dog"])
    assert meta.keywords == ["dog", "Cat"]
    meta = write_photo_meta(p, "JPG", remove_keywords=["DOG"])
    assert meta.keywords == ["Cat"]
    with exiv.LOCK:
        assert exiv.Meta(p).get_multi("Xmp.lr.hierarchicalSubject") == ["Animals|Cat"]


def test_iptc_keywords_updated_only_when_present(tmp_path):
    plain = make_jpeg(str(tmp_path / "plain.jpg"))
    write_photo_meta(plain, "JPG", add_keywords=["x"])
    with exiv.LOCK:
        assert not exiv.Meta(plain).has("Iptc.Application2.Keywords")

    iptc = make_jpeg(str(tmp_path / "iptc.jpg"))
    with exiv.LOCK:
        m = exiv.Meta(iptc)
        m.set_multi("Iptc.Application2.Keywords", ["old"])
        m.save()
    assert read_photo_meta(iptc, "JPG").keywords == ["old"]   # IPTC-only keywords are read
    write_photo_meta(iptc, "JPG", add_keywords=["new"])
    with exiv.LOCK:
        assert exiv.Meta(iptc).get_multi("Iptc.Application2.Keywords") == ["old", "new"]


def test_jpg_orientation_uses_exif(tmp_path):
    p = make_jpeg(str(tmp_path / "a.jpg"), orientation=6)
    meta = read_photo_meta(p, "JPG")
    assert meta.orientation == 6
    assert (meta.width, meta.height) == (400, 600)


# ------------------------------------------------------------------ NEF

def test_nef_write_creates_sidecar_and_never_touches_nef(tmp_path):
    p = make_nef(str(tmp_path / "DSC_0001.NEF"))
    before = sha(p)
    meta = write_photo_meta(p, "RAW", rating=4, label="Green", add_keywords=["trip"])
    assert sha(p) == before
    side = str(tmp_path / "DSC_0001.xmp")
    assert os.path.isfile(side)
    assert meta.sidecar_path == side
    assert (meta.rating, meta.label, meta.keywords) == (4, "Green", ["trip"])
    values = xmp_values(side, "Xmp.xmp.")
    assert values["Xmp.xmp.Rating"] == "4"
    assert "Xmp.xmp.MetadataDate" in values


def test_nef_uses_existing_uppercase_sidecar(tmp_path):
    p = make_nef(str(tmp_path / "DSC_0002.NEF"))
    upper = write_sidecar(str(tmp_path / "DSC_0002.XMP"), 'xmp:Rating="2"')
    assert sidecar_path_for(p) == upper
    assert read_photo_meta(p, "RAW").rating == 2
    write_photo_meta(p, "RAW", rating=5)
    assert not os.path.exists(str(tmp_path / "DSC_0002.xmp")) or os.path.samefile(
        str(tmp_path / "DSC_0002.xmp"), upper)
    assert read_photo_meta(p, "RAW").rating == 5


def test_nef_in_camera_rating_seeds_new_sidecar(tmp_path):
    p = make_nef(str(tmp_path / "DSC_0003.NEF"), embedded_xmp='xmp:Rating="2"')
    assert read_photo_meta(p, "RAW").rating == 2
    meta = write_photo_meta(p, "RAW", label="Red")
    assert (meta.rating, meta.label) == (2, "Red")


def test_nef_details(tmp_path):
    p = make_nef(str(tmp_path / "DSC_0004.NEF"), orientation=8)
    meta = read_photo_meta(p, "RAW")
    assert meta.error == ""
    assert meta.camera == "NIKON Z 6_2"
    assert meta.lens == "NIKKOR Z 50mm f/1.8 S"
    assert meta.iso == "400"
    assert "250" in meta.exposure
    assert meta.orientation == 8
    assert "not created yet" in meta.storage


# Review Focus 1: Lightroom develop settings survive a rating change.
def test_sidecar_develop_settings_are_preserved(tmp_path):
    p = make_nef(str(tmp_path / "DSC_0005.NEF"))
    body = ('<crs:ToneCurvePV2012><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>128, 140</rdf:li>'
            '<rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012>'
            '<dc:subject><rdf:Bag><rdf:li>keep</rdf:li></rdf:Bag></dc:subject>')
    side = write_sidecar(
        str(tmp_path / "DSC_0005.xmp"),
        'crs:Version="16.0" crs:ProcessVersion="11.0" crs:Exposure2012="+0.65" '
        'crs:HasSettings="True" crs:HasCrop="True" crs:CropTop="0.1" crs:CropLeft="0.2" '
        'crs:CropBottom="0.9" crs:CropRight="0.8" crs:CropAngle="1.5" xmp:Label="Blue" '
        'tiff:Orientation="6"',
        body)
    before = xmp_values(side, "Xmp.crs.")
    assert before["Xmp.crs.Exposure2012"] == "+0.65"
    meta = write_photo_meta(p, "RAW", rating=3)
    after = xmp_values(side, "Xmp.crs.")
    assert after == before
    assert meta.keywords == ["keep"]
    assert meta.label == "Blue"
    assert meta.orientation == 6
    assert meta.has_adobe_edits
    assert meta.crop.left == pytest.approx(0.2)
    assert meta.crop.angle == pytest.approx(1.5)


def test_already_applied_settings_are_not_edits(tmp_path):
    p = make_jpeg(str(tmp_path / "exported.jpg"))
    with exiv.LOCK:
        m = exiv.Meta(p)
        for tag, value in [("Xmp.crs.AlreadyApplied", "True"), ("Xmp.crs.HasCrop", "True"),
                           ("Xmp.crs.CropLeft", "0.1"), ("Xmp.crs.CropTop", "0.1"),
                           ("Xmp.crs.CropRight", "0.9"), ("Xmp.crs.CropBottom", "0.9"),
                           ("Xmp.crs.HasSettings", "True")]:
            m.set(tag, value)
        m.save()
    meta = read_photo_meta(p, "JPG")
    assert meta.crop is None
    assert not meta.has_adobe_edits


# ------------------------------------------------------------------ DNG

def test_dng_writes_inside_without_metadata_date(tmp_path):
    p = make_dng(str(tmp_path / "x.dng"), adobe_preview=True)
    meta = write_photo_meta(p, "DNG", rating=2, label="Purple")
    assert (meta.rating, meta.label) == (2, "Purple")
    assert not os.path.exists(str(tmp_path / "x.xmp"))
    assert "Xmp.xmp.MetadataDate" not in xmp_values(p, "Xmp.xmp.")
    assert meta.storage == "Inside the DNG file"
    assert meta.adobe_preview is not None
    assert meta.adobe_preview.application == "Adobe Photoshop Lightroom Classic"
    assert (meta.adobe_preview.width, meta.adobe_preview.height) == (600, 400)
    assert meta.adobe_preview.made_at.year == 2024


def test_dng_sidecar_mode(tmp_path):
    p = make_dng(str(tmp_path / "y.dng"))
    before = sha(p)
    meta = write_photo_meta(p, "DNG", "sidecar", rating=5)
    assert sha(p) == before
    assert os.path.isfile(str(tmp_path / "y.xmp"))
    assert meta.rating == 5
    assert read_photo_meta(p, "DNG", "embedded").rating == 0


def test_dng_automatic_mode_follows_existing_sidecar(tmp_path):
    # Like phone DNGs whose .xmp files were written by Adobe software.
    p = make_dng(str(tmp_path / "IMG_1.dng"), embedded_xmp='xmp:Rating="1"')
    side = write_sidecar(str(tmp_path / "IMG_1.xmp"),
                         'xmp:Rating="4" xmp:Label="Red" tiff:Orientation="6"')
    before = sha(p)
    meta = read_photo_meta(p, "DNG")                    # default: automatic
    assert (meta.rating, meta.label, meta.orientation) == (4, "Red", 6)
    assert meta.storage == "Separate file: IMG_1.xmp"
    meta = write_photo_meta(p, "DNG", rating=2, add_keywords=["cake"])
    assert sha(p) == before                             # the DNG is untouched
    assert xmp_values(side, "Xmp.xmp.")["Xmp.xmp.Rating"] == "2"
    assert (meta.rating, meta.keywords) == (2, ["cake"])
    assert read_photo_meta(p, "DNG", "embedded").rating == 1


def test_dng_automatic_mode_without_sidecar_writes_inside(tmp_path):
    p = make_dng(str(tmp_path / "IMG_2.dng"))
    meta = write_photo_meta(p, "DNG", "auto", rating=5)
    assert meta.rating == 5
    assert meta.storage == "Inside the DNG file"
    assert not os.path.exists(str(tmp_path / "IMG_2.xmp"))


def test_dng_exposure_details_in_ifd0(tmp_path):
    p = make_dng(str(tmp_path / "phone.dng"), exposure_in_ifd0=True)
    meta = read_photo_meta(p, "DNG")
    assert meta.exposure == "1/40 s"
    assert meta.aperture == "F1.7"
    assert meta.iso == "261"
    assert meta.focal_length == "8.7 mm"


def test_exposure_formatting():
    from lightbox.metadata import format_exposure
    assert format_exposure("24999/1000000") == "1/40 s"
    assert format_exposure("1/250") == "1/250 s"
    assert format_exposure("2/1") == "2 s"
    assert format_exposure("13/10") == "1.3 s"
    assert format_exposure("nonsense") == ""


def test_dng_without_adobe_preview(tmp_path):
    p = make_dng(str(tmp_path / "z.dng"))
    meta = read_photo_meta(p, "DNG")
    assert meta.adobe_preview is None
    assert meta.error == ""
    assert (meta.width, meta.height) == (64, 48)


# ------------------------------------------------------------------ errors

# Review Focus 2: read-only files and folders.
def test_read_only_file_is_left_alone(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root can write read-only files")
    folder = tmp_path / "ro"
    folder.mkdir()
    p = make_jpeg(str(folder / "a.jpg"))
    before = sha(p)
    os.chmod(p, 0o444)
    os.chmod(folder, 0o555)
    try:
        with pytest.raises(MetadataWriteError) as info:
            write_photo_meta(p, "JPG", rating=3)
        assert "read-only" in str(info.value)
        assert sha(p) == before
        nef = str(folder / "b.NEF")
    finally:
        os.chmod(folder, 0o755)
    make_nef(nef)
    os.chmod(folder, 0o555)
    try:
        with pytest.raises(MetadataWriteError):
            write_photo_meta(nef, "RAW", rating=3)
        assert not os.path.exists(str(folder / "b.xmp"))
    finally:
        os.chmod(folder, 0o755)


# Review Focus 3: damaged files.
def test_damaged_files_report_errors(tmp_path):
    empty = tmp_path / "empty.jpg"
    empty.write_bytes(b"")
    junk = tmp_path / "junk.NEF"
    junk.write_bytes(b"not a photo at all" * 10)
    for path, kind in ((str(empty), "JPG"), (str(junk), "RAW")):
        meta = read_photo_meta(path, kind)
        assert meta.error
        assert meta.rating == 0
    with pytest.raises(MetadataWriteError):
        write_photo_meta(str(empty), "JPG", rating=1)
