from lightbox.labels import LabelScheme
from lightbox.settings import DEFAULTS, Settings


def test_bridge_names_map_to_colors():
    scheme = LabelScheme("bridge", [])
    assert scheme.color_of("select") == "red"
    assert scheme.color_of("To Do") == "purple"
    assert scheme.write_name("blue") == "Review"


def test_lightroom_scheme_reads_every_known_set():
    scheme = LabelScheme("lightroom", [])
    assert scheme.color_of("Purple") == "purple"
    assert scheme.color_of("Approved") == "green"
    assert scheme.color_of("Good to Use") == "green"
    assert scheme.color_of("Custom thing") == "other"
    assert scheme.color_of("") is None
    assert scheme.color_of("   ") is None
    assert scheme.write_name("blue") == "Blue"


def test_describe():
    scheme = LabelScheme("lightroom", [])
    assert scheme.describe("Select") == "Red (Select)"
    assert scheme.describe("red") == "Red"
    assert scheme.describe("") == "No label"
    assert scheme.describe("Keepers") == "Other label: Keepers"
    assert LabelScheme("bridge").button_text("red") == "Red (Select)"


def test_custom_names_fill_blanks_with_color_words():
    scheme = LabelScheme("custom", ["Keep", "", "Print"])
    assert scheme.names() == ("Keep", "Yellow", "Print", "Blue", "Purple")
    assert scheme.color_of("keep") == "red"
    assert scheme.filter_key("") == "none"


def test_old_dng_setting_moves_to_new_key(tmp_path):
    import json
    for old, new in (("sidecar", "sidecar"), ("embedded", "auto")):
        path = tmp_path / ("s-%s.json" % old)
        path.write_text(json.dumps({"dng_write_mode": old}))
        assert Settings(str(path)).get("dng_metadata_mode") == new
    assert Settings(str(tmp_path / "new.json")).get("dng_metadata_mode") == "auto"


def test_settings_round_trip_and_bad_values(tmp_path):
    path = tmp_path / "s.json"
    s = Settings(str(path))
    assert s.get("export_quality") == DEFAULTS["export_quality"]
    s.set("export_quality", 70)
    s.save()
    path.write_text(path.read_text().replace('"theme": ""', '"theme": 5'))
    s2 = Settings(str(path))
    assert s2.get("export_quality") == 70
    assert s2.get("theme") == ""          # wrong type ignored
