"""Copying and moving photos together with their sidecar (.xmp) files.

Rules:
* A RAW or DNG file takes its "<name>.xmp" sidecar along; any photo takes a
  darktable-style "<name>.<ext>.xmp". A JPG never takes "<name>.xmp", which
  belongs to the raw file of a RAW+JPEG pair.
* When a photo is renamed to avoid a clash, its sidecars are renamed to match.
* Moves on one drive are renames. Across drives the file is copied, the copy is
  checked (SHA-256), and only then is the original deleted.
* If any file of a photo fails, the photo's files that were already handled are
  put back, so a photo is never separated from its sidecar.
"""

import datetime as dt
import errno
import hashlib
import os
import shutil
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

SIDECAR_EXTENSIONS = (".xmp", ".XMP", ".Xmp")


@dataclass
class TransferResult:
    source: str
    action: str
    ok: bool = False
    skipped: bool = False
    dest: Optional[str] = None
    pairs: List[Tuple[str, str]] = field(default_factory=list)   # (from, to) files moved
    notes: List[str] = field(default_factory=list)


class TransferError(Exception):
    pass


# ---------------------------------------------------------------- planning

def companion_files(path, kind):
    """Sidecar files that belong to this photo and must travel with it."""
    found = []
    if kind in ("RAW", "DNG"):
        base = os.path.splitext(path)[0]
        for ext in SIDECAR_EXTENSIONS:
            if os.path.isfile(base + ext):
                found.append(base + ext)
                break
    for ext in SIDECAR_EXTENSIONS:  # darktable style: photo.NEF.xmp
        if os.path.isfile(path + ext):
            found.append(path + ext)
            break
    return found


def companion_target(companion, src, new_photo):
    """Where a sidecar goes when its photo goes to new_photo."""
    if companion.startswith(src) and companion != src:
        return new_photo + companion[len(src):]                 # photo.NEF.xmp
    return os.path.splitext(new_photo)[0] + os.path.splitext(companion)[1]   # photo.xmp


def _same_file(a, b):
    try:
        return os.path.exists(a) and os.path.exists(b) and os.path.samefile(a, b)
    except OSError:
        return False


def choose_targets(src, companions, folder, conflict="number", reserved=()):
    """(photo target, [sidecar targets]) in folder, or (None, None) to skip."""
    stem, ext = os.path.splitext(os.path.basename(src))

    def targets(name):
        photo = os.path.join(folder, name)
        return photo, [companion_target(c, src, photo) for c in companions]

    def taken(paths):
        return any(os.path.lexists(p) or p in reserved for p in paths)

    photo, sidecars = targets(stem + ext)
    if not taken([photo] + sidecars):
        return photo, sidecars
    if conflict == "skip":
        return None, None
    if conflict == "replace" and photo not in reserved and not _same_file(photo, src):
        return photo, sidecars
    number = 2
    while True:
        photo, sidecars = targets("%s-%d%s" % (stem, number, ext))
        if not taken([photo] + sidecars):
            return photo, sidecars
        number += 1


# ---------------------------------------------------------------- file operations

def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_file(src, dst):
    """Copy through a temporary name so a half-copied file never appears."""
    tmp = os.path.join(os.path.dirname(dst), ".%s.lightbox-part" % os.path.basename(dst))
    try:
        shutil.copy2(src, tmp)
        if os.path.getsize(tmp) != os.path.getsize(src):
            raise TransferError("the copy of %s is incomplete" % os.path.basename(src))
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def move_file(src, dst):
    try:
        os.rename(src, dst)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
    # Different drive: copy, check, then delete the original.
    copy_file(src, dst)
    if _sha256(src) != _sha256(dst):
        os.remove(dst)
        raise TransferError("the copy of %s didn't match the original" % os.path.basename(src))
    try:
        os.remove(src)
    except OSError:
        os.remove(dst)
        raise


def _set_aside(path):
    """Move a stale sidecar out of the way: to the trash, or else rename it."""
    try:
        from gi.repository import Gio
        if Gio.File.new_for_path(path).trash(None):
            return "moved to the trash"
    except Exception:
        pass
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    aside = "%s.replaced-%s" % (path, stamp)
    os.rename(path, aside)
    return "renamed to %s" % os.path.basename(aside)


# ---------------------------------------------------------------- the operation

def transfer_photo(path, kind, action, folder, conflict="number", reserved=()):
    """Copy or move one photo (and its sidecars). Never raises."""
    result = TransferResult(source=path, action=action)
    verb = "Copied" if action == "copy" else "Moved"
    try:
        folder = os.path.abspath(os.path.expanduser(folder))
        if os.path.isdir(folder) and _same_file(os.path.dirname(os.path.abspath(path)), folder):
            result.skipped = True
            result.ok = True
            result.notes.append("Skipped: the photo is already in that folder.")
            return result
        os.makedirs(folder, exist_ok=True)
        companions = companion_files(path, kind)
        photo_target, sidecar_targets = choose_targets(path, companions, folder, conflict,
                                                       reserved)
        if photo_target is None:
            result.skipped = True
            result.ok = True
            result.notes.append("Skipped: a file with that name is already in %s." % folder)
            return result

        if conflict == "replace" and os.path.lexists(photo_target):
            # The replaced photo's own sidecars must not describe the new photo.
            for stale in companion_files(photo_target, kind):
                if stale not in sidecar_targets:
                    how = _set_aside(stale)
                    result.notes.append("The old %s was %s." % (os.path.basename(stale), how))

        done = []
        try:
            for src, dst in [(path, photo_target)] + list(zip(companions, sidecar_targets)):
                if action == "copy":
                    copy_file(src, dst)
                else:
                    move_file(src, dst)
                done.append((src, dst))
        except Exception:
            for src, dst in reversed(done):   # keep the photo and its sidecars together
                try:
                    if action == "copy":
                        os.remove(dst)
                    else:
                        move_file(dst, src)
                except OSError:
                    pass
            raise

        result.ok = True
        result.dest = photo_target
        if action == "move":
            result.pairs = done
        text = "%s to %s" % (verb, photo_target)
        if companions:
            text += " with %s" % ", ".join(os.path.basename(c) for c in companions)
        result.notes.append(text + ".")
        if os.path.basename(photo_target) != os.path.basename(path):
            result.notes.append("Renamed to %s because that name was taken."
                                % os.path.basename(photo_target))
    except (OSError, TransferError) as e:
        result.ok = False
        message = getattr(e, "strerror", None) or str(e)
        result.notes.append("Could not %s %s: %s." % (action, os.path.basename(path), message))
    return result


def undo_moves(pairs):
    """Move files back. Returns a list of problems (empty when all went back)."""
    problems = []
    for src, dst in reversed(pairs):
        if os.path.lexists(src):
            problems.append("%s wasn't moved back: a file with that name is there again."
                            % os.path.basename(src))
            continue
        if not os.path.lexists(dst):
            problems.append("%s wasn't moved back: it's no longer in %s."
                            % (os.path.basename(dst), os.path.dirname(dst)))
            continue
        try:
            move_file(dst, src)
        except (OSError, TransferError) as e:
            problems.append("%s wasn't moved back (%s)." % (
                os.path.basename(dst), getattr(e, "strerror", None) or e))
    return problems
