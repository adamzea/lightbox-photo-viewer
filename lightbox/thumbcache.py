"""Thumbnail cache following the freedesktop.org thumbnail specification.

By default thumbnails go to ~/.cache/thumbnails, the same place Thunar
(tumbler) uses, so both programs can share them. Thumbnails are stored upright;
the orientation they were made with is recorded so a rotation made in
Lightroom (stored in the .xmp file) triggers a new thumbnail.
"""

import hashlib
import os
import threading

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

CLASS_SIZES = (("normal", 128), ("large", 256), ("x-large", 512), ("xx-large", 1024))
ORIENTATION_KEY = "tEXt::X-Lightbox-Orientation"


class ThumbCache:
    def __init__(self, shared=True, base=None):
        if base:
            self.base = base
        elif shared:
            self.base = os.path.join(GLib.get_user_cache_dir(), "thumbnails")
        else:
            self.base = os.path.join(GLib.get_user_cache_dir(),
                                     "lightbox-photo-viewer", "thumbnails")

    @staticmethod
    def size_class(px):
        """(folder name, pixel size) of the smallest class holding px."""
        for name, size in CLASS_SIZES:
            if px <= size:
                return name, size
        return CLASS_SIZES[-1]

    def _location(self, path, px):
        uri = Gio.File.new_for_path(path).get_uri()
        name, _ = self.size_class(px)
        digest = hashlib.md5(uri.encode("utf-8")).hexdigest()
        return uri, os.path.join(self.base, name, digest + ".png")

    def load(self, path, mtime, px, orientation):
        uri, location = self._location(path, px)
        if not os.path.isfile(location):
            return None
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(location)
        except GLib.Error:
            return None
        if pixbuf.get_option("tEXt::Thumb::URI") != uri:
            return None
        if pixbuf.get_option("tEXt::Thumb::MTime") != str(int(mtime)):
            return None
        if pixbuf.get_option(ORIENTATION_KEY) != str(orientation):
            return None
        return pixbuf

    def store(self, path, mtime, pixbuf, px, orientation):
        uri, location = self._location(path, px)
        tmp = "%s.%d.%d.tmp" % (location, os.getpid(), threading.get_ident())
        try:
            os.makedirs(os.path.dirname(location), mode=0o700, exist_ok=True)
            size = os.path.getsize(path)
            pixbuf.savev(tmp, "png",
                         ["tEXt::Thumb::URI", "tEXt::Thumb::MTime", "tEXt::Thumb::Size",
                          "tEXt::Software", ORIENTATION_KEY],
                         [uri, str(int(mtime)), str(size), "Lightbox Photo Viewer",
                          str(orientation)])
            os.chmod(tmp, 0o600)
            os.replace(tmp, location)
            return True
        except (GLib.Error, OSError):
            try:
                os.remove(tmp)
            except OSError:
                pass
            return False
