"""The private interpreter copy that makes XFCE's "Launch new instance" work.

XFCE's taskbar runs /proc/<PID>/exe of a window's process with no arguments.
These tests do the same thing to a process running on Lightbox's runtime."""

import os
import subprocess
import sys
import time

import pytest

from lightbox import runtime

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fake_app(tmp_path):
    """A stand-in "lightbox" package that records how it was started."""
    base = tmp_path / "app"
    pkg = base / "lightbox"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    marker = tmp_path / "started.txt"
    (pkg / "__main__.py").write_text(
        "import sys\nopen(%r, 'w').write(repr(sys.orig_argv))\n" % str(marker))
    return str(base), marker


def test_runtime_runs_lightbox_code_and_system_packages(tmp_path):
    exe = runtime.build_runtime(PROJECT, str(tmp_path / "rt"))
    assert os.path.basename(exe) == "lightbox-photo-viewer"
    done = subprocess.run(
        [exe, "-c", "import gi, PIL, lightbox.constants, sys; print(sys.prefix)"],
        capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == str(tmp_path / "rt")


def test_taskbar_style_start_launches_lightbox(tmp_path):
    base, marker = fake_app(tmp_path)
    exe = runtime.build_runtime(base, str(tmp_path / "rt"))
    # A Lightbox process running on the runtime (with arguments: hook stays quiet).
    running = subprocess.Popen([exe, "-c", "import time; time.sleep(30)"])
    try:
        time.sleep(0.5)
        assert not marker.exists()
        # What xfce4-panel's "Launch new instance" does: run /proc/<PID>/exe, no
        # arguments. Run it from the project folder, which has the real "lightbox"
        # package: the stand-in must still be the one started.
        done = subprocess.run(["/proc/%d/exe" % running.pid], stdin=subprocess.DEVNULL,
                              timeout=60, cwd=PROJECT)
        assert done.returncode == 0
        assert marker.exists()
        started_as = eval(marker.read_text())
        assert started_as[1:] == ["-P", "-m", "lightbox"]
        assert os.path.realpath(started_as[0]) == os.path.realpath(exe)
    finally:
        running.kill()


def test_ensure_runtime_reuses_and_rebuilds(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    first = runtime.ensure_runtime(PROJECT)
    assert first and first.startswith(str(tmp_path / "cache"))
    inode = os.stat(first).st_ino
    assert runtime.ensure_runtime(PROJECT) == first
    assert os.stat(first).st_ino == inode               # reused, not copied again
    # A changed Python (e.g. a Debian update) makes the marker stale: rebuild.
    marker = os.path.join(os.path.dirname(os.path.dirname(first)), runtime.MARKER)
    with open(marker, "w") as f:
        f.write("{}")
    again = runtime.ensure_runtime(PROJECT)
    assert again == first and os.path.exists(again)
    assert runtime.is_current(os.path.dirname(os.path.dirname(again)), PROJECT)


def test_ensure_runtime_gives_up_quietly(tmp_path, monkeypatch):
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the cache folder should be")
    monkeypatch.setenv("XDG_CACHE_HOME", str(blocked))
    assert runtime.ensure_runtime(PROJECT) is None


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs /proc")
def test_in_runtime_detection(tmp_path):
    exe = runtime.build_runtime(PROJECT, str(tmp_path / "rt"))
    code = "from lightbox import runtime; print(runtime.in_runtime())"
    inside = subprocess.run([exe, "-c", code], capture_output=True, text=True, timeout=60)
    outside = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             timeout=60, cwd=PROJECT)
    assert inside.stdout.strip() == "True", inside.stderr
    assert outside.stdout.strip() == "False", outside.stderr
