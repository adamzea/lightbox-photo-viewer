"""The "Export" tab: preset buttons, the export settings form, and results."""

import dataclasses
import os
import threading

from gi.repository import Gio, GLib, Gtk

from ..export import export_photo
from ..presets import (ExportPreset, load_export_presets, runnable_options,
                       save_export_presets)
from .export_form import ExportOptionsForm, options_from_settings, options_to_settings
from .presets_ui import ExportPresetDialog, PresetManager, confirm_remove, preset_button
from .widgets import (button, frame, heading, mnemonic_label, note, scrolled, show_message,
                      text_label, vbox)


class ExportPanel(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.settings = window.settings
        self.items = []
        self._cancel = None
        self._running = False
        self._last_folder = None
        content = vbox(10, margin=12)
        content.pack_start(heading("Export"), False, False, 0)
        self.applies = text_label()
        content.pack_start(self.applies, False, False, 0)

        # Presets
        box = vbox(6)
        self.preset_box = vbox(6)
        box.pack_start(self.preset_box, False, False, 0)
        box.pack_start(note("A preset button exports the selected photos right away, using "
                            "the preset's own settings."), False, False, 0)
        expander = Gtk.Expander(label="Change export presets")
        self.manager = PresetManager(self.add_preset, self.edit_preset, self.remove_preset,
                                     self.move_preset)
        self.manager.set_margin_top(6)
        expander.add(self.manager)
        box.pack_start(expander, False, False, 0)
        content.pack_start(frame("Export presets", box), False, False, 0)

        # One-off export with the form below
        content.pack_start(heading("Export with these settings"), False, False, 4)
        self.form = ExportOptionsForm(window, options_from_settings(self.settings))
        content.pack_start(self.form, False, False, 0)

        row = Gtk.FlowBox()                  # wraps when the panel is narrow
        row.set_selection_mode(Gtk.SelectionMode.NONE)
        row.set_column_spacing(6)
        row.set_row_spacing(6)
        self.export_button = button("_Export Selected Photos", self.start)
        self.export_button.get_style_context().add_class("suggested-action")
        self.cancel_button = button("Stop Export", self.stop)
        self.cancel_button.set_sensitive(False)
        self.open_button = button("Open Export Folder", self.open_folder)
        for b in (self.export_button, self.cancel_button, self.open_button):
            child = Gtk.FlowBoxChild()
            child.set_can_focus(False)
            child.set_halign(Gtk.Align.START)
            child.add(b)
            row.add(child)
        content.pack_start(row, False, False, 0)
        self.progress = Gtk.ProgressBar(show_text=True)
        self.progress.set_text("Not started")
        content.pack_start(self.progress, False, False, 0)
        self.log = Gtk.TextView(editable=False, cursor_visible=False,
                                wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log.get_accessible().set_name("Export results")
        log_window = Gtk.ScrolledWindow()
        log_window.set_shadow_type(Gtk.ShadowType.IN)
        log_window.set_min_content_height(160)
        log_window.add(self.log)
        content.pack_start(mnemonic_label("Export _results:", self.log), False, False, 0)
        content.pack_start(log_window, False, False, 0)

        self.pack_start(scrolled(content), True, True, 0)
        self.refresh_presets()
        self.set_selection([])

    # ----- presets
    def presets(self):
        return load_export_presets(self.settings)

    def refresh_presets(self, select=None):
        for child in self.preset_box.get_children():
            self.preset_box.remove(child)
        presets = self.presets()
        if not presets:
            self.preset_box.pack_start(note("No export presets yet. Add one under \"Change "
                                            "export presets\" below."), False, False, 0)
        for preset in presets:
            b = preset_button(preset.name, preset.describe(),
                              lambda p=preset: self.run_preset(p))
            self.preset_box.pack_start(b, False, False, 0)
        self.preset_box.show_all()
        self.manager.set_presets([(p.name, p.describe()) for p in presets], select)
        self._update_sensitivity()

    def _save(self, presets, select=None):
        save_export_presets(self.settings, presets)
        self.window.presets_changed()
        self.refresh_presets(select)

    def add_preset(self):
        start = ExportPreset("", self.form.get_options())
        preset = ExportPresetDialog(self.window, start).ask()
        if preset:
            presets = self.presets() + [preset]
            self._save(presets, len(presets) - 1)

    def edit_preset(self, index):
        presets = self.presets()
        preset = ExportPresetDialog(self.window, presets[index]).ask()
        if preset:
            presets[index] = preset
            self._save(presets, index)

    def remove_preset(self, index):
        presets = self.presets()
        if confirm_remove(self.window, presets[index].name):
            del presets[index]
            self._save(presets)

    def move_preset(self, index, step):
        presets = self.presets()
        new = index + step
        if 0 <= new < len(presets):
            presets[index], presets[new] = presets[new], presets[index]
            self._save(presets, new)

    def run_preset(self, preset):
        self.start(runnable_options(preset, self.settings.get("dng_metadata_mode")), preset.name)

    # ----- state
    def _update_sensitivity(self):
        enabled = bool(self.items) and not self._running
        self.export_button.set_sensitive(enabled)
        for child in self.preset_box.get_children():
            if isinstance(child, Gtk.Button):
                child.set_sensitive(enabled)

    def set_selection(self, items):
        self.items = items
        if not items:
            self.applies.set_text("Select the photos you want to export.")
        elif len(items) == 1:
            self.applies.set_text("1 photo selected for export.")
        else:
            self.applies.set_text("%d photos selected for export." % len(items))
        self._update_sensitivity()

    def options(self):
        opts = self.form.get_options(self.settings.get("dng_metadata_mode"))
        return dataclasses.replace(opts, dest_folder=os.path.expanduser(opts.dest_folder))

    def save_settings(self):
        options_to_settings(self.form.get_options(), self.settings)

    # ----- actions
    def open_folder(self):
        path = self._last_folder or self.options().dest_folder
        if not os.path.isdir(path):
            show_message(self.window, "The export folder doesn't exist yet.",
                         "It will be created when you export.", error=False)
            return
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None)
        except GLib.Error as e:
            show_message(self.window, "The folder couldn't be opened.", e.message)

    def _log(self, text):
        buf = self.log.get_buffer()
        buf.insert(buf.get_end_iter(), text + "\n")
        self.log.scroll_to_mark(buf.get_insert(), 0, False, 0, 0)

    def start(self, opts=None, title=None):
        """Export the selected photos with the form's settings, or with opts."""
        items = list(self.window.target_items())
        if self._running or not items:
            if not items:
                self.window.flash_status("Select one or more photos first.")
            return
        if opts is None:
            opts = self.options()
            self.save_settings()
            self.settings.save()
        if not opts.dest_folder:
            show_message(self.window, "Choose a folder to save the exported photos in.")
            return
        try:
            os.makedirs(opts.dest_folder, exist_ok=True)
        except OSError as e:
            show_message(self.window, "The export folder can't be created.",
                         "%s: %s" % (opts.dest_folder, e.strerror or e))
            return
        if not os.access(opts.dest_folder, os.W_OK):
            show_message(self.window, "The export folder is read-only.", opts.dest_folder)
            return
        if not self.window.begin_file_job("exporting"):
            return
        self.window.show_tab(self)
        self._last_folder = opts.dest_folder
        self._running = True
        self._cancel = threading.Event()
        self.cancel_button.set_sensitive(True)
        self._update_sensitivity()
        self.log.get_buffer().set_text("")
        self._log("%sExporting %d photo%s to %s" % (
            (title + ": ") if title else "", len(items), "" if len(items) == 1 else "s",
            opts.dest_folder))
        self.progress.set_fraction(0)
        self.progress.set_text("Exporting 0 of %d" % len(items))
        cancel = self._cancel

        def work():
            reserved = set()
            done = ok = failed = skipped = 0
            for item in items:
                if cancel.is_set():
                    break
                result = export_photo(item.path, item.kind, item.meta, opts, reserved)
                if result.output:
                    reserved.add(result.output)
                done += 1
                ok += result.ok and not result.skipped
                failed += not result.ok
                skipped += result.skipped
                GLib.idle_add(self._one_done, item, result, done, len(items))
            GLib.idle_add(self._all_done, done, ok, failed, skipped, len(items),
                          cancel.is_set())

        threading.Thread(target=work, daemon=True, name="lightbox-export").start()

    def stop(self):
        if self._cancel is not None:
            self._cancel.set()
            self.progress.set_text("Stopping after the current photo…")

    def _one_done(self, item, result, done, total):
        if result.skipped:
            head = "%s: skipped" % item.name
        elif result.ok:
            head = "%s → %s (%d × %d pixels)" % (item.name, os.path.basename(result.output),
                                                result.size[0], result.size[1])
        else:
            head = "%s: NOT EXPORTED" % item.name
        self._log(head)
        for line in result.notes:
            self._log("    " + line)
        self.progress.set_fraction(done / float(total))
        self.progress.set_text("Exporting %d of %d" % (done, total))
        return False

    def _all_done(self, done, ok, failed, skipped, total, stopped):
        self._running = False
        self._cancel = None
        self.cancel_button.set_sensitive(False)
        self.window.end_file_job()
        self.set_selection(self.window.target_items())
        parts = ["%d exported" % ok]
        if skipped:
            parts.append("%d skipped" % skipped)
        if failed:
            parts.append("%d failed" % failed)
        summary = ", ".join(parts)
        if stopped:
            summary = "Stopped after %d of %d: %s" % (done, total, summary)
        else:
            summary = "Done: " + summary
        self._log(summary + ".")
        self.progress.set_text(summary)
        self.window.flash_status(summary + ".")
        self.window.export_done(self._last_folder)
        return False
