"""The "Details" tab: information about one selected photo."""

import os

from gi.repository import GLib, Gtk

from ..constants import file_type_text
from .grid import rating_words
from .widgets import heading, scrolled, text_label, vbox


def file_size_text(size):
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return ("%d %s" % (size, unit)) if unit == "bytes" else ("%.1f %s" % (size, unit))
        size /= 1024.0
    return ""


class DetailsPanel(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        content = vbox(10, margin=12)
        content.pack_start(heading("Details"), False, False, 0)
        self.message = text_label()
        content.pack_start(self.message, False, False, 0)
        self.grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        content.pack_start(self.grid, False, False, 0)
        self.pack_start(scrolled(content), True, True, 0)
        self.set_selection([])

    def _rows(self, item):
        meta = item.meta
        rows = [
            ("File name", item.name),
            ("Folder", os.path.dirname(item.path)),
            ("File type", file_type_text(item.path, item.kind)),
            ("File size", file_size_text(item.size)),
        ]
        if meta is None:
            rows.append(("Information", "Still being read…"))
            return rows
        if meta.error:
            rows.append(("Problem", meta.error))
        if meta.width and meta.height:
            rows.append(("Dimensions", "%d × %d pixels" % (meta.width, meta.height)))
        rows += [
            ("Date taken", meta.date_taken.strftime("%Y-%m-%d %H:%M:%S")
             if meta.date_taken else "Unknown"),
            ("Camera", meta.camera or "Unknown"),
            ("Lens", meta.lens or "Unknown"),
            ("Shutter speed", meta.exposure or "Unknown"),
            ("Aperture", meta.aperture or "Unknown"),
            ("ISO", meta.iso or "Unknown"),
            ("Focal length", meta.focal_length or "Unknown"),
            ("GPS location", "Yes" if meta.has_gps else "No"),
            ("Rating", rating_words(meta.rating)),
            ("Label", self.window.scheme.describe(meta.label)),
            ("Keywords", ", ".join(meta.keywords) or "None"),
            ("Rating, label and keywords are saved", meta.storage),
        ]
        if meta.has_adobe_edits:
            edits = "Yes"
            if meta.crop:
                edits += ", including a crop" + (
                    " with %.1f° straighten" % meta.crop.angle if meta.crop.angle else "")
            rows.append(("Lightroom/Camera Raw edits", edits))
        else:
            rows.append(("Lightroom/Camera Raw edits", "None"))
        if item.kind == "DNG":
            if meta.adobe_preview:
                p = meta.adobe_preview
                when = p.made_at.strftime("%Y-%m-%d %H:%M") if p.made_at else "unknown date"
                rows.append(("Preview inside the DNG", "Made by %s on %s, %d × %d pixels. "
                             "It shows the Adobe edits." % (p.application, when,
                                                             p.width, p.height)))
            else:
                rows.append(("Preview inside the DNG", "Not made by Adobe software, so it "
                             "doesn't show Lightroom edits."))
        return rows

    def set_selection(self, items):
        for child in self.grid.get_children():
            self.grid.remove(child)
        if len(items) != 1:
            self.message.set_text("Select one photo to see its details." if not items else
                                  "%d photos are selected. Select just one to see its "
                                  "details." % len(items))
            return
        self.message.set_text("")
        for row, (name, value) in enumerate(self._rows(items[0])):
            key = Gtk.Label(xalign=0, yalign=0)
            key.set_markup("<b>%s</b>" % GLib.markup_escape_text(name))
            key.set_line_wrap(True)
            key.set_max_width_chars(16)
            val = text_label(value, selectable=True)
            val.set_can_focus(False)  # still selectable with the mouse
            val.set_max_width_chars(34)
            self.grid.attach(key, 0, row, 1, 1)
            self.grid.attach(val, 1, row, 1, 1)
        self.grid.show_all()
