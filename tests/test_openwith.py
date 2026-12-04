import json
import os
import shutil
import subprocess
import sys
import time

import pytest

from lightbox.openwith import (OpenWithProgram, command_argvs, load_programs, open_with,
                               OpenWithError, save_programs)
from lightbox.settings import Settings

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_command_argvs():
    paths = ["/p/a b.NEF", "/p/c.jpg"]
    assert command_argvs("rawtherapee", paths) == [["rawtherapee", "/p/a b.NEF", "/p/c.jpg"]]
    assert command_argvs("gimp %f", paths) == [["gimp", "/p/a b.NEF"], ["gimp", "/p/c.jpg"]]
    assert command_argvs("art -o %F --x", paths) == [["art", "-o", "/p/a b.NEF", "/p/c.jpg",
                                                      "--x"]]
    assert command_argvs("'/opt/My Editor/run' --open", paths[:1]) == [
        ["/opt/My Editor/run", "--open", "/p/a b.NEF"]]


def test_program_validation_and_storage(tmp_path):
    s = Settings(str(tmp_path / "s.json"))
    save_programs(s, [OpenWithProgram("RawTherapee", desktop_id="rawtherapee.desktop"),
                      OpenWithProgram("My script", command="myscript %F")])
    s2 = Settings(str(tmp_path / "s.json"))
    names = [p.name for p in load_programs(s2)]
    assert names == ["RawTherapee", "My script"]
    assert load_programs(s2)[1].describe() == "Command: myscript %F"
    s2.set("open_with", [{"name": ""}, {"name": "No way to run"}, "junk",
                         {"name": "Ok", "command": "ok"}])
    assert [p.name for p in load_programs(s2)] == ["Ok"]
    assert OpenWithProgram.from_dict({"name": "x", "command": "'unclosed"}) is None


def test_open_with_command_runs_with_photo_paths(tmp_path):
    marker = tmp_path / "opened.txt"
    script = tmp_path / "editor.sh"
    script.write_text('#!/bin/sh\nprintf "%%s\\n" "$@" > "%s"\n' % marker)
    os.chmod(str(script), 0o755)
    photos = [str(tmp_path / "IMG 1.dng"), str(tmp_path / "IMG_2.jpg")]
    open_with(OpenWithProgram("Editor", command=str(script)), photos)
    for _ in range(50):
        if marker.exists() and marker.read_text():
            break
        time.sleep(0.1)
    assert marker.read_text().splitlines() == photos


def test_missing_program_is_reported(tmp_path):
    try:
        open_with(OpenWithProgram("Gone", command="no-such-editor-anywhere %f"), ["/x.jpg"])
    except OpenWithError as e:
        assert "Gone" in str(e)
    else:
        raise AssertionError("expected OpenWithError")
    try:
        open_with(OpenWithProgram("Gone", desktop_id="no-such-app.desktop"), ["/x.jpg"])
    except OpenWithError as e:
        assert "isn't installed" in str(e)
    else:
        raise AssertionError("expected OpenWithError")


def test_installed_editors_are_found(tmp_path):
    # A fake RawTherapee and a fake image viewer, installed as desktop files.
    apps = tmp_path / "data" / "applications"
    apps.mkdir(parents=True)
    (apps / "rawtherapee.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=RawTherapee\nExec=true %f\n"
        "MimeType=image/x-nikon-nef;image/jpeg;\n")
    (apps / "viewer.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Some Viewer\nExec=true %U\n"
        "MimeType=image/jpeg;\n")
    # GIO finds programs for a file type through mimeinfo.cache, which Debian keeps
    # up to date with update-desktop-database.
    if shutil.which("update-desktop-database") is None:
        pytest.skip("update-desktop-database (desktop-file-utils) is not installed")
    subprocess.run(["update-desktop-database", str(apps)], check=True)
    code = ("import json, sys; sys.path.insert(0, %r);"
            "from lightbox.openwith import detect_known_editors, image_programs;"
            "print(json.dumps([[p.name for p in detect_known_editors()],"
            " [p.name for p in image_programs()]]))" % PROJECT)
    env = dict(os.environ, XDG_DATA_DIRS=str(tmp_path / "data"),
               XDG_DATA_HOME=str(tmp_path / "home"), PYTHONDONTWRITEBYTECODE="1")
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                          text=True, timeout=60)
    known, all_image = json.loads(done.stdout)
    assert known == ["RawTherapee"]
    assert all_image == ["RawTherapee", "Some Viewer"]
