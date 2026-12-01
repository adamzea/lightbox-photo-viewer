import datetime as dt

from lightbox.filters import FilterCriteria, matches, parse_date, split_keywords
from lightbox.labels import LabelScheme
from lightbox.library import PhotoItem, scan_folder, sort_items
from lightbox.metadata import PhotoMeta

SCHEME = LabelScheme("lightroom")


def item(name, kind="JPG", **meta):
    return PhotoItem("/x/" + name, name, kind, 1, 0.0, meta=PhotoMeta(**meta))


def test_scan_folder(tmp_path):
    for name in ("b.JPG", "a.Nef", "c.dng", "c.xmp", "notes.txt", ".hidden.jpg"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "d.jpeg").write_bytes(b"x")
    names = [i.name for i in scan_folder(str(tmp_path))]
    assert names == ["a.Nef", "b.JPG", "c.dng"]
    kinds = {i.name: i.kind for i in scan_folder(str(tmp_path))}
    assert kinds == {"a.Nef": "RAW", "b.JPG": "JPG", "c.dng": "DNG"}
    deep = scan_folder(str(tmp_path), recursive=True)
    assert [i.name for i in deep][-1] == "d.jpeg"
    assert deep[-1].folder == "sub"
    hidden = scan_folder(str(tmp_path), show_hidden=True)
    assert ".hidden.jpg" in [i.name for i in hidden]
    assert scan_folder(str(tmp_path / "missing")) == []


def test_other_camera_raw_formats_are_raw(tmp_path):
    from lightbox.constants import file_type_text, photo_kind
    for name in ("a.NEF", "b.nrw", "c.CR2", "d.cr3", "e.ARW", "f.raf", "g.ORF", "h.rw2",
                 "i.PEF", "j.srw"):
        assert photo_kind(name) == "RAW", name
    assert photo_kind("x.dng") == "DNG"
    assert photo_kind("x.mp4") is None and photo_kind("x.xmp") is None
    assert file_type_text("/p/DSC_1.NEF", "RAW") == "RAW (NEF)"
    assert file_type_text("/p/IMG_1.cr3", "RAW") == "RAW (CR3)"
    assert file_type_text("/p/IMG_1.dng", "DNG") == "DNG"
    (tmp_path / "IMG_1.CR3").write_bytes(b"x")
    (tmp_path / "IMG_1.xmp").write_bytes(b"x")
    assert [(i.name, i.kind) for i in scan_folder(str(tmp_path))] == [("IMG_1.CR3", "RAW")]


def test_natural_and_metadata_sorting():
    items = [item("IMG_10.jpg", rating=1), item("IMG_2.jpg", rating=5, label="Blue"),
             item("IMG_1.NEF", "RAW", rating=3, label="Red",
                  date_taken=dt.datetime(2020, 1, 1))]
    assert [i.name for i in sort_items(items, "name")] == ["IMG_1.NEF", "IMG_2.jpg", "IMG_10.jpg"]
    assert [i.meta.rating for i in sort_items(items, "rating")] == [5, 3, 1]
    assert [i.name for i in sort_items(items, "label", scheme=SCHEME)][:2] == ["IMG_1.NEF",
                                                                              "IMG_2.jpg"]
    assert sort_items(items, "type")[-1].kind == "RAW"
    assert sort_items(items, "date")[-1].name == "IMG_1.NEF"   # undated use file time (1970)
    assert [i.name for i in sort_items(items, "name", reverse=True)][0] == "IMG_10.jpg"


def visible(items, **criteria):
    c = FilterCriteria(**criteria)
    return [i.name for i in items if matches(i, c, SCHEME)]


def test_rating_filters():
    items = [item("r.jpg", rating=-1), item("0.jpg", rating=0), item("3.jpg", rating=3),
             item("5.jpg", rating=5)]
    assert visible(items) == ["r.jpg", "0.jpg", "3.jpg", "5.jpg"]
    assert visible(items, rating_mode="at_least", rating_value=3) == ["3.jpg", "5.jpg"]
    assert visible(items, rating_mode="exactly", rating_value=0) == ["0.jpg"]
    assert visible(items, rating_mode="at_most", rating_value=3) == ["0.jpg", "3.jpg"]
    assert visible(items, rating_mode="rejected") == ["r.jpg"]
    assert visible(items, hide_rejected=True) == ["0.jpg", "3.jpg", "5.jpg"]
    assert not FilterCriteria().is_active()
    assert FilterCriteria(hide_rejected=True).is_active()


def test_label_kind_keyword_filters():
    items = [item("red.jpg", label="Select"), item("none.NEF", "RAW"),
             item("other.jpg", label="Keepers", keywords=["Dog", "Beach"]),
             item("blue.dng", "DNG", label="Blue", keywords=["dog"])]
    assert visible(items, labels=frozenset({"red", "none"})) == ["red.jpg", "none.NEF"]
    assert visible(items, labels=frozenset({"other"})) == ["other.jpg"]
    assert visible(items, kinds=frozenset({"RAW", "DNG"})) == ["none.NEF", "blue.dng"]
    assert visible(items, keywords=("DOG",)) == ["other.jpg", "blue.dng"]
    assert visible(items, keywords=("dog", "beach"), keyword_mode="all") == ["other.jpg"]
    assert visible(items, keywords=("dog", "beach")) == ["other.jpg", "blue.dng"]
    assert visible(items, no_keywords_only=True) == ["red.jpg", "none.NEF"]


def test_camera_date_name_filters():
    items = [item("a.jpg", camera="Z 6", date_taken=dt.datetime(2024, 5, 1, 10)),
             item("b.jpg", camera="Z 8", date_taken=dt.datetime(2024, 6, 1)),
             item("c.jpg", camera="Z 6")]
    assert visible(items, camera="Z 6") == ["a.jpg", "c.jpg"]
    assert visible(items, date_from=dt.date(2024, 5, 1), date_to=dt.date(2024, 5, 31)) == ["a.jpg"]
    assert visible(items, date_from=dt.date(2024, 1, 1)) == ["a.jpg", "b.jpg"]
    assert visible(items, name_contains="B") == ["b.jpg"]


def test_parse_helpers():
    assert parse_date("2024-06-30") == dt.date(2024, 6, 30)
    assert parse_date("2024-6") == dt.date(2024, 6, 1)
    assert parse_date("2024-02-30") is None
    assert parse_date("June") is None
    assert parse_date("") is None
    assert split_keywords(" a, b ,,c ") == ("a", "b", "c")
