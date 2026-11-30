import os

from lightbox.export import ExportOptions
from lightbox.presets import (ExportPreset, TransferPreset, load_export_presets,
                              load_transfer_presets, runnable_options, save_export_presets,
                              save_transfer_presets)
from lightbox.settings import Settings


def test_default_presets(tmp_path):
    s = Settings(str(tmp_path / "s.json"))
    (copy,) = load_transfer_presets(s)
    assert (copy.name, copy.action, copy.folder) == ("Copy to Temp folder", "copy", "~/Temp")
    assert copy.describe() == "Copy the selected photos to ~/Temp"
    (web,) = load_export_presets(s)
    assert web.name == "Export for Web"
    assert web.options.longest_side == 2048
    assert web.describe() == ("Export as JPEG, longest side 2048 px, quality 85, "
                              "to ~/Pictures/Exported/Web")


def test_round_trip_and_bad_entries(tmp_path):
    s = Settings(str(tmp_path / "s.json"))
    save_transfer_presets(s, [TransferPreset("Move to Keepers", "move", "/data/keepers",
                                             "skip")])
    save_export_presets(s, [ExportPreset("Print TIFF", ExportOptions(
        format="TIFF", limit_size=False, dest_folder="~/Print", dng_mode="sidecar"))])
    s2 = Settings(str(tmp_path / "s.json"))
    (move,) = load_transfer_presets(s2)
    assert move == TransferPreset("Move to Keepers", "move", "/data/keepers", "skip")
    (tiff,) = load_export_presets(s2)
    assert tiff.options.format == "TIFF" and not tiff.options.limit_size
    assert "dng_mode" not in s2.get("export_presets")[0]["options"]
    assert tiff.describe() == "Export as TIFF, original size, to ~/Print"

    s2.set("transfer_presets", [{"name": "", "folder": "/x"}, {"folder": "/x"},
                                {"name": "Bad action", "action": "delete", "folder": "/x"},
                                "nonsense", {"name": "Good", "folder": "/ok"}])
    assert [p.name for p in load_transfer_presets(s2)] == ["Good"]
    s2.set("export_presets", [{"name": "Wrong types", "options": {
        "format": "JPEG", "quality": "high", "dest_folder": "/o", "limit_size": 1}},
        {"name": "No folder", "options": {"format": "PNG"}}])
    (wrong,) = load_export_presets(s2)
    assert wrong.options.quality == 85 and wrong.options.limit_size is True


def test_runnable_options_expand_home():
    preset = ExportPreset("Web", ExportOptions(dest_folder="~/Web"))
    opts = runnable_options(preset, "sidecar")
    assert opts.dest_folder == os.path.expanduser("~/Web")
    assert opts.dng_mode == "sidecar"
    assert preset.options.dest_folder == "~/Web"
