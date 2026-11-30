import errno
import os

import pytest

import lightbox.transfer as transfer
from lightbox.transfer import companion_files, transfer_photo, undo_moves


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


def read(path):
    with open(path) as f:
        return f.read()


@pytest.fixture
def shoot(tmp_path):
    src = tmp_path / "shoot"
    put(str(src / "DSC_1.NEF"), "raw-1")
    put(str(src / "DSC_1.xmp"), "xmp-1")
    put(str(src / "DSC_1.JPG"), "jpg-1")
    put(str(src / "DSC_2.NEF"), "raw-2")
    return src


def test_companions(shoot):
    assert companion_files(str(shoot / "DSC_1.NEF"), "NEF") == [str(shoot / "DSC_1.xmp")]
    # The JPG of a RAW+JPEG pair must not take the raw file's sidecar.
    assert companion_files(str(shoot / "DSC_1.JPG"), "JPG") == []
    put(str(shoot / "DSC_2.NEF.xmp"), "darktable")
    assert companion_files(str(shoot / "DSC_2.NEF"), "NEF") == [str(shoot / "DSC_2.NEF.xmp")]


def test_copy_brings_sidecar(shoot, tmp_path):
    dest = str(tmp_path / "temp")
    r = transfer_photo(str(shoot / "DSC_1.NEF"), "NEF", "copy", dest)
    assert r.ok and not r.skipped
    assert read(os.path.join(dest, "DSC_1.NEF")) == "raw-1"
    assert read(os.path.join(dest, "DSC_1.xmp")) == "xmp-1"
    assert os.path.exists(str(shoot / "DSC_1.NEF")) and os.path.exists(str(shoot / "DSC_1.xmp"))
    assert r.pairs == []
    assert "with DSC_1.xmp" in r.notes[0]


def test_move_and_undo(shoot, tmp_path):
    dest = str(tmp_path / "keepers")
    r = transfer_photo(str(shoot / "DSC_1.NEF"), "NEF", "move", dest)
    assert r.ok
    assert not os.path.exists(str(shoot / "DSC_1.NEF"))
    assert not os.path.exists(str(shoot / "DSC_1.xmp"))
    assert os.path.exists(str(shoot / "DSC_1.JPG"))          # the pair's JPG stays
    assert sorted(os.listdir(dest)) == ["DSC_1.NEF", "DSC_1.xmp"]
    assert undo_moves(r.pairs) == []
    assert read(str(shoot / "DSC_1.NEF")) == "raw-1"
    assert read(str(shoot / "DSC_1.xmp")) == "xmp-1"
    assert os.listdir(dest) == []


def test_clash_with_sidecar_name_numbers_both(shoot, tmp_path):
    dest = tmp_path / "temp"
    put(str(dest / "DSC_1.xmp"), "someone else's")
    r = transfer_photo(str(shoot / "DSC_1.NEF"), "NEF", "copy", str(dest))
    assert os.path.basename(r.dest) == "DSC_1-2.NEF"
    assert read(str(dest / "DSC_1-2.xmp")) == "xmp-1"
    assert read(str(dest / "DSC_1.xmp")) == "someone else's"
    assert any("Renamed to DSC_1-2.NEF" in n for n in r.notes)


def test_skip_and_reserved(shoot, tmp_path):
    dest = tmp_path / "temp"
    put(str(dest / "DSC_2.NEF"), "old")
    r = transfer_photo(str(shoot / "DSC_2.NEF"), "NEF", "copy", str(dest), "skip")
    assert r.skipped and r.ok
    assert read(str(dest / "DSC_2.NEF")) == "old"
    reserved = {str(dest / "DSC_1.NEF")}
    r = transfer_photo(str(shoot / "DSC_1.NEF"), "NEF", "copy", str(dest), "number", reserved)
    assert os.path.basename(r.dest) == "DSC_1-2.NEF"


def test_replace_sets_stale_sidecar_aside(shoot, tmp_path):
    dest = tmp_path / "temp"
    put(str(dest / "DSC_2.NEF"), "old photo")
    put(str(dest / "DSC_2.xmp"), "old photo's rating")
    r = transfer_photo(str(shoot / "DSC_2.NEF"), "NEF", "copy", str(dest), "replace")
    assert r.ok
    assert read(str(dest / "DSC_2.NEF")) == "raw-2"
    assert not os.path.exists(str(dest / "DSC_2.xmp"))     # can't describe the new photo
    assert any("old DSC_2.xmp" in n for n in r.notes)


def test_same_folder_is_skipped(shoot):
    r = transfer_photo(str(shoot / "DSC_1.NEF"), "NEF", "move", str(shoot))
    assert r.skipped
    assert os.path.exists(str(shoot / "DSC_1.NEF"))


def test_move_across_drives_copies_checks_and_deletes(shoot, tmp_path, monkeypatch):
    real_rename = os.rename

    def no_cross_device(a, b):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(transfer.os, "rename", no_cross_device)
    dest = str(tmp_path / "usb")
    r = transfer_photo(str(shoot / "DSC_1.NEF"), "NEF", "move", dest)
    monkeypatch.setattr(transfer.os, "rename", real_rename)
    assert r.ok, r.notes
    assert not os.path.exists(str(shoot / "DSC_1.NEF"))
    assert read(os.path.join(dest, "DSC_1.xmp")) == "xmp-1"


def test_failed_sidecar_moves_photo_back(shoot, tmp_path, monkeypatch):
    real_move = transfer.move_file

    def flaky(src, dst):
        if src.endswith(".xmp"):
            raise OSError(errno.EIO, "Input/output error")
        real_move(src, dst)

    monkeypatch.setattr(transfer, "move_file", flaky)
    dest = str(tmp_path / "keepers")
    r = transfer_photo(str(shoot / "DSC_1.NEF"), "NEF", "move", dest)
    monkeypatch.setattr(transfer, "move_file", real_move)
    assert not r.ok
    assert read(str(shoot / "DSC_1.NEF")) == "raw-1"         # put back with its sidecar
    assert read(str(shoot / "DSC_1.xmp")) == "xmp-1"
    assert not os.path.exists(os.path.join(dest, "DSC_1.NEF"))


def test_move_from_read_only_folder_changes_nothing(shoot, tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root ignores folder permissions")
    os.chmod(str(shoot), 0o555)
    try:
        r = transfer_photo(str(shoot / "DSC_1.NEF"), "NEF", "move", str(tmp_path / "k"))
    finally:
        os.chmod(str(shoot), 0o755)
    assert not r.ok
    assert "Could not move" in r.notes[-1]
    assert os.path.exists(str(shoot / "DSC_1.NEF")) and os.path.exists(str(shoot / "DSC_1.xmp"))
    assert os.listdir(str(tmp_path / "k")) == []


def test_undo_reports_when_name_is_taken_again(shoot, tmp_path):
    r = transfer_photo(str(shoot / "DSC_2.NEF"), "NEF", "move", str(tmp_path / "k"))
    put(str(shoot / "DSC_2.NEF"), "new file with the same name")
    problems = undo_moves(r.pairs)
    assert problems and "a file with that name is there again" in problems[0]
    assert read(str(shoot / "DSC_2.NEF")) == "new file with the same name"
