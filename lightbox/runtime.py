"""Lightbox's own copy of the Python interpreter.

Why it exists: XFCE's taskbar (the "Window Buttons" plugin of xfce4-panel)
offers "Launch new instance" for a window. It runs /proc/<PID>/exe of the
window's process, with no arguments. For a Python program that file is the
Python interpreter itself, which starts with nothing to do and exits, so
nothing happens.

So Lightbox runs on a private copy of the system interpreter, laid out like a
small Python installation in the user's cache folder:

    runtime-<python version>-<id>/
        bin/lightbox-photo-viewer        a copy of the system python binary
        lib/pythonX.Y -> system library  (so Python finds its library from here)
        <site folder>/lightbox-runtime.pth
            adds the system's Python packages and Lightbox to sys.path,
            then imports lightbox_relaunch
        <site folder>/lightbox_relaunch.py
            started with no arguments: start Lightbox
        lightbox-runtime.json            what the copy was made from

Started with no arguments (the way the taskbar starts it), the copy starts
Lightbox, which asks the running Lightbox for a new window. Other Python
programs are not affected: the hook only exists inside this copy. If Python is
updated or Lightbox moves, the copy is made again.
"""

import hashlib
import json
import os
import shutil
import site
import sys
import sysconfig
import tempfile

EXE_NAME = "lightbox-photo-viewer"
MARKER = "lightbox-runtime.json"
PTH_NAME = "lightbox-runtime.pth"
HOOK_NAME = "lightbox_relaunch.py"

HOOK = '''"""Part of Lightbox Photo Viewer's private Python (see lightbox/runtime.py).

When this copy of Python is started with no arguments, which is how XFCE's
taskbar "Launch new instance" starts a program, it starts Lightbox instead of
an empty interpreter."""
import os
import sys

if len(getattr(sys, "orig_argv", sys.argv)) == 1:
    _exe = os.path.realpath("/proc/self/exe")
    # -P: don't look for "lightbox" in whatever folder the taskbar runs in.
    os.execv(_exe, [_exe, "-P", "-m", "lightbox"])
'''


def cache_root():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "lightbox-photo-viewer")


def _source(app_base):
    """What a runtime is made from: this interpreter and Lightbox's location."""
    python = os.path.realpath(sys.executable)
    st = os.stat(python)
    return {
        "python": python,
        "size": st.st_size,
        "mtime": int(st.st_mtime),
        "version": "%d.%d" % sys.version_info[:2],
        "stdlib": sysconfig.get_paths()["stdlib"],
        "app_base": os.path.abspath(app_base),
    }


def runtime_path(app_base):
    src = _source(app_base)
    digest = hashlib.sha1(("%s\n%s" % (src["python"], src["app_base"])).encode()).hexdigest()
    return os.path.join(cache_root(), "runtime-%s-%s" % (src["version"], digest[:10]))


def exe_path(target):
    return os.path.join(target, "bin", EXE_NAME)


def _site_folder(prefix):
    """The folder the copy will read .pth files from (not the shared library)."""
    library = os.path.join("lib", "python%d.%d" % sys.version_info[:2])
    for folder in site.getsitepackages([prefix]):
        relative = os.path.relpath(folder, prefix)
        if not (relative == library or relative.startswith(library + os.sep)):
            return relative
    raise OSError("no site folder for the Lightbox runtime")


def build_runtime(app_base, target):
    """Make the runtime at target. Returns the path of its interpreter."""
    src = _source(app_base)
    parent = os.path.dirname(os.path.abspath(target))
    os.makedirs(parent, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".building-", dir=parent)
    try:
        os.makedirs(os.path.join(tmp, "bin"))
        shutil.copy2(src["python"], exe_path(tmp))
        os.makedirs(os.path.join(tmp, "lib"), exist_ok=True)
        os.symlink(src["stdlib"], os.path.join(tmp, "lib", "python" + src["version"]))
        folder = os.path.join(tmp, _site_folder(tmp))
        os.makedirs(folder, exist_ok=True)
        lines = [d for d in site.getsitepackages() if os.path.isdir(d)]
        lines.append(src["app_base"])
        lines.append("import lightbox_relaunch")
        with open(os.path.join(folder, PTH_NAME), "w") as f:
            f.write("\n".join(lines) + "\n")
        with open(os.path.join(folder, HOOK_NAME), "w") as f:
            f.write(HOOK)
        with open(os.path.join(tmp, MARKER), "w") as f:
            json.dump(src, f, indent=1, sort_keys=True)
        if os.path.lexists(target):
            shutil.rmtree(target)
        os.rename(tmp, target)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return exe_path(target)


def is_current(target, app_base):
    """True when the runtime at target matches this Python and Lightbox."""
    try:
        with open(os.path.join(target, MARKER)) as f:
            stored = json.load(f)
    except (OSError, ValueError):
        return False
    return (stored == _source(app_base) and os.path.isfile(exe_path(target))
            and os.path.isdir(os.path.join(target, "lib", "python" + stored["version"])))


def _remove_stale(keep):
    """Remove runtimes made from an interpreter that has since changed."""
    root = cache_root()
    for name in os.listdir(root):
        path = os.path.join(root, name)
        if path == keep or not name.startswith(("runtime-", ".building-")):
            continue
        try:
            with open(os.path.join(path, MARKER)) as f:
                stored = json.load(f)
            st = os.stat(stored["python"])
            stale = (st.st_size, int(st.st_mtime)) != (stored["size"], stored["mtime"])
        except (OSError, ValueError, KeyError):
            stale = True
        if stale:
            shutil.rmtree(path, ignore_errors=True)


def ensure_runtime(app_base):
    """The runtime's interpreter, made or remade if needed; None if that fails."""
    try:
        target = runtime_path(app_base)
        if not is_current(target, app_base):
            build_runtime(app_base, target)
            _remove_stale(target)
        return exe_path(target)
    except (OSError, ValueError):
        return None


def in_runtime():
    """True when this process runs on a Lightbox runtime."""
    try:
        exe = os.path.realpath("/proc/self/exe")
    except OSError:
        return False
    return (os.path.basename(exe) == EXE_NAME
            and os.path.isfile(os.path.join(os.path.dirname(os.path.dirname(exe)), MARKER)))


def launch_command(exe, args):
    # -P: Lightbox comes from its own folder (set in the runtime's .pth), never
    # from the current folder.
    return [exe, "-P", "-m", "lightbox"] + list(args)
