"""The export settings form, used by the Export tab and the export preset dialog."""

import os

from gi.repository import GLib, Gtk

from ..export import FORMAT_ORDER, QUALITY_FORMATS, ExportOptions, find_raw_converter
from .widgets import (button, choose_folder, frame, hbox, mnemonic_label, note, vbox)

FORMAT_TEXT = {"JPEG": "JPEG (.jpg)", "PNG": "PNG (.png)", "TIFF": "TIFF (.tif)",
               "WebP": "WebP (.webp)"}


def default_export_folder():
    pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
    base = pictures if pictures and os.path.isdir(pictures) else GLib.get_home_dir()
    return os.path.join(base, "Exported")


def options_from_settings(settings):
    return ExportOptions(
        format=settings.get("export_format") if settings.get("export_format") in FORMAT_ORDER
        else "JPEG",
        limit_size=settings.get("export_limit_size"),
        longest_side=settings.get("export_longest_side"),
        no_enlarge=settings.get("export_no_enlarge"),
        quality=settings.get("export_quality"),
        dest_folder=settings.get("export_folder") or default_export_folder(),
        suffix=settings.get("export_suffix"),
        conflict=settings.get("export_conflict"),
        use_adobe_preview=settings.get("export_use_adobe_preview"),
        raw_source=settings.get("export_raw_source"),
        apply_crop=settings.get("export_apply_crop"),
        include_info=settings.get("export_include_info"),
        include_gps=settings.get("export_include_gps"),
    )


def options_to_settings(o, settings):
    for key, value in (("export_format", o.format), ("export_limit_size", o.limit_size),
                       ("export_longest_side", o.longest_side),
                       ("export_no_enlarge", o.no_enlarge), ("export_quality", o.quality),
                       ("export_folder", o.dest_folder), ("export_suffix", o.suffix),
                       ("export_conflict", o.conflict),
                       ("export_use_adobe_preview", o.use_adobe_preview),
                       ("export_raw_source", o.raw_source), ("export_apply_crop", o.apply_crop),
                       ("export_include_info", o.include_info),
                       ("export_include_gps", o.include_gps)):
        settings.set(key, value)


class ExportOptionsForm(Gtk.Box):
    def __init__(self, parent_window, options):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.parent_window = parent_window

        # Format and quality
        box = vbox(6)
        self.format = Gtk.ComboBoxText()
        for name in FORMAT_ORDER:
            self.format.append(name, FORMAT_TEXT[name])
        row = hbox(6)
        row.pack_start(mnemonic_label("File _format:", self.format), False, False, 0)
        row.pack_start(self.format, True, True, 0)
        box.pack_start(row, False, False, 0)
        self.quality = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
        self.quality.set_digits(0)
        self.quality.set_value_pos(Gtk.PositionType.RIGHT)
        for mark in (25, 50, 75, 100):
            self.quality.add_mark(mark, Gtk.PositionType.BOTTOM, str(mark))
        self.quality_label = mnemonic_label("_Quality (JPEG and WebP):", self.quality)
        box.pack_start(self.quality_label, False, False, 0)
        box.pack_start(self.quality, False, False, 0)
        self.quality_note = note("Higher numbers mean better quality and larger files. "
                                 "85 is a good everyday choice.")
        box.pack_start(self.quality_note, False, False, 0)
        self.pack_start(frame("Format and quality", box), False, False, 0)

        # Size
        box = vbox(6)
        self.size_original = Gtk.RadioButton.new_with_mnemonic(None, "_Original size")
        self.size_limit = Gtk.RadioButton.new_with_mnemonic_from_widget(
            self.size_original, "_Longest side:")
        self.longest = Gtk.SpinButton.new_with_range(16, 30000, 1)
        row = hbox(6)
        row.pack_start(self.size_limit, False, False, 0)
        row.pack_start(self.longest, False, False, 0)
        row.pack_start(Gtk.Label(label="pixels"), False, False, 0)
        box.pack_start(self.size_original, False, False, 0)
        box.pack_start(row, False, False, 0)
        self.no_enlarge = Gtk.CheckButton.new_with_mnemonic("_Don't enlarge smaller photos")
        box.pack_start(self.no_enlarge, False, False, 0)
        self.pack_start(frame("Image size", box), False, False, 0)

        # Destination
        box = vbox(6)
        self.folder = Gtk.Entry()
        box.pack_start(mnemonic_label("_Save to folder:", self.folder), False, False, 0)
        row = hbox(6)
        row.pack_start(self.folder, True, True, 0)
        row.pack_start(button("C_hoose Folder…", self._choose_folder), False, False, 0)
        box.pack_start(row, False, False, 0)
        self.suffix = Gtk.Entry()
        self.suffix.set_placeholder_text("for example: -web")
        row = hbox(6)
        row.pack_start(mnemonic_label("Add to end of file _names:", self.suffix), False, False, 0)
        row.pack_start(self.suffix, True, True, 0)
        box.pack_start(row, False, False, 0)
        self.conflict = Gtk.ComboBoxText()
        self.conflict.append("number", "Add a number to the new file's name")
        self.conflict.append("replace", "Replace the existing file")
        self.conflict.append("skip", "Skip that photo")
        box.pack_start(mnemonic_label("_If a file with the same name exists:", self.conflict),
                       False, False, 0)
        box.pack_start(self.conflict, False, False, 0)
        self.pack_start(frame("Where to save", box), False, False, 0)

        # Raw files and Lightroom edits
        box = vbox(6)
        box.pack_start(note(
            "Lightroom and Camera Raw edits are stored as settings, not as pixels, and "
            "Adobe's processing isn't available on Linux. Crop and straighten are always "
            "applied exactly. A DNG whose preview was updated by Adobe software includes "
            "all of its edits."), False, False, 0)
        self.use_adobe = Gtk.CheckButton.new_with_mnemonic(
            "Use _Adobe's edited preview when a DNG has one")
        box.pack_start(self.use_adobe, False, False, 0)
        self.apply_crop = Gtk.CheckButton.new_with_mnemonic(
            "Apply Lightroom/Camera Raw c_rop and straighten")
        box.pack_start(self.apply_crop, False, False, 0)
        self.raw_source = Gtk.ComboBoxText()
        self.raw_source.append("camera_jpeg", "The camera's built-in JPEG (fast)")
        self.raw_source.append("convert", "A fresh conversion of the raw data (slower)"
                               if find_raw_converter() else
                               "A fresh conversion of the raw data (needs libraw-bin)")
        box.pack_start(mnemonic_label("Other raw _files (DNG, NEF) use:", self.raw_source),
                       False, False, 0)
        box.pack_start(self.raw_source, False, False, 0)
        self.pack_start(frame("Raw files and Lightroom edits", box), False, False, 0)

        # Photo information
        box = vbox(6)
        self.include_info = Gtk.CheckButton.new_with_mnemonic("Include photo _information")
        self.include_gps = Gtk.CheckButton.new_with_mnemonic("Include _GPS location")
        box.pack_start(self.include_info, False, False, 0)
        box.pack_start(note("Date taken, camera and lens, exposure, rating, label, keywords, "
                            "title, creator and copyright."), False, False, 0)
        box.pack_start(self.include_gps, False, False, 0)
        self.pack_start(frame("Photo information", box), False, False, 0)

        self.set_options(options)
        self.format.connect("changed", lambda *_: self._update_sensitivity())
        self.size_limit.connect("toggled", lambda *_: self._update_sensitivity())
        self.include_info.connect("toggled", lambda *_: self._update_sensitivity())

    def set_options(self, o):
        self.format.set_active_id(o.format if o.format in FORMAT_ORDER else "JPEG")
        self.quality.set_value(o.quality)
        (self.size_limit if o.limit_size else self.size_original).set_active(True)
        self.longest.set_value(o.longest_side)
        self.no_enlarge.set_active(o.no_enlarge)
        self.folder.set_text(o.dest_folder)
        self.suffix.set_text(o.suffix)
        self.conflict.set_active_id(o.conflict)
        self.use_adobe.set_active(o.use_adobe_preview)
        self.apply_crop.set_active(o.apply_crop)
        self.raw_source.set_active_id(o.raw_source)
        self.include_info.set_active(o.include_info)
        self.include_gps.set_active(o.include_gps)
        self._update_sensitivity()

    def get_options(self, dng_mode="embedded"):
        """The form's settings. The folder is kept as typed (it may start with ~)."""
        self.longest.update()  # take a typed number even if Enter wasn't pressed
        return ExportOptions(
            format=self.format.get_active_id() or "JPEG",
            limit_size=self.size_limit.get_active(),
            longest_side=int(self.longest.get_value()),
            no_enlarge=self.no_enlarge.get_active(),
            quality=int(self.quality.get_value()),
            dest_folder=self.folder.get_text().strip(),
            suffix=self.suffix.get_text(),
            conflict=self.conflict.get_active_id() or "number",
            use_adobe_preview=self.use_adobe.get_active(),
            raw_source=self.raw_source.get_active_id() or "camera_jpeg",
            apply_crop=self.apply_crop.get_active(),
            include_info=self.include_info.get_active(),
            include_gps=self.include_gps.get_active() and self.include_info.get_active(),
            dng_mode=dng_mode,
        )

    def _update_sensitivity(self):
        has_quality = self.format.get_active_id() in QUALITY_FORMATS
        for widget in (self.quality, self.quality_label, self.quality_note):
            widget.set_sensitive(has_quality)
        limit = self.size_limit.get_active()
        self.longest.set_sensitive(limit)
        self.no_enlarge.set_sensitive(limit)
        self.include_gps.set_sensitive(self.include_info.get_active())

    def _choose_folder(self):
        chosen = choose_folder(self.parent_window, "Choose the Export Folder",
                               self.folder.get_text().strip())
        if chosen:
            self.folder.set_text(chosen)
