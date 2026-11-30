"""A thin, thread-aware wrapper around GExiv2 (exiv2).

Exiv2's XMP toolkit is not reliably thread-safe, so every use of a Meta object
must happen while holding LOCK. Decoding pixels can happen outside the lock.
"""

import threading

import gi

gi.require_version("GExiv2", "0.10")
from gi.repository import GExiv2, GLib  # noqa: E402

LOCK = threading.RLock()
_initialized = False


class ExivError(Exception):
    """Exiv2 could not read or write a file."""


def _ensure_initialized():
    global _initialized
    if not _initialized:
        GExiv2.initialize()
        try:
            GExiv2.log_set_level(GExiv2.LogLevel.MUTE)
        except (AttributeError, TypeError):
            pass
        _initialized = True


def _message(error):
    return getattr(error, "message", None) or str(error)


class Meta:
    """Metadata of one file (a photo or an .xmp sidecar). Hold LOCK while using."""

    def __init__(self, path):
        _ensure_initialized()
        self.path = path
        self.md = GExiv2.Metadata()
        try:
            self.md.open_path(path)
        except GLib.Error as e:
            raise ExivError(_message(e)) from None

    # ----- reading
    def has(self, tag):
        try:
            return bool(self.md.try_has_tag(tag))
        except GLib.Error:
            return False

    def get(self, tag):
        """Raw string value, or None when the tag is missing."""
        if not self.has(tag):
            return None
        try:
            return self.md.try_get_tag_string(tag)
        except GLib.Error:
            return None

    def get_interpreted(self, tag):
        """Human-readable value (e.g. "1/250 s"), or None."""
        if not self.has(tag):
            return None
        try:
            return self.md.try_get_tag_interpreted_string(tag)
        except GLib.Error:
            return None

    def get_multi(self, tag):
        """All values of a list tag (XMP bag/seq, repeated IPTC)."""
        if not self.has(tag):
            return []
        try:
            values = self.md.try_get_tag_multiple(tag)
        except GLib.Error:
            return []
        return [v for v in (values or []) if v is not None]

    def exif_tags(self):
        return list(self.md.get_exif_tags() or [])

    def xmp_tags(self):
        return list(self.md.get_xmp_tags() or [])

    def iptc_tags(self):
        return list(self.md.get_iptc_tags() or [])

    def pixel_size(self):
        try:
            return int(self.md.get_pixel_width()), int(self.md.get_pixel_height())
        except (GLib.Error, TypeError, ValueError):
            return 0, 0

    def previews(self):
        """Embedded preview images, as GExiv2.PreviewProperties objects."""
        try:
            return list(self.md.get_preview_properties() or [])
        except GLib.Error:
            return []

    def preview_bytes(self, props):
        try:
            image = self.md.try_get_preview_image(props)
        except GLib.Error as e:
            raise ExivError(_message(e)) from None
        return bytes(image.get_data())

    # ----- writing
    def set(self, tag, value):
        try:
            self.md.try_set_tag_string(tag, str(value))
        except GLib.Error as e:
            raise ExivError("%s: %s" % (tag, _message(e))) from None

    def set_multi(self, tag, values):
        try:
            self.md.try_set_tag_multiple(tag, [str(v) for v in values])
        except GLib.Error as e:
            raise ExivError("%s: %s" % (tag, _message(e))) from None

    def clear(self, tag):
        if self.has(tag):
            try:
                self.md.try_clear_tag(tag)
            except GLib.Error as e:
                raise ExivError("%s: %s" % (tag, _message(e))) from None

    def save(self, path=None):
        try:
            self.md.save_file(path or self.path)
        except GLib.Error as e:
            raise ExivError(_message(e)) from None
