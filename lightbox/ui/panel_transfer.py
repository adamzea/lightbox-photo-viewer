"""The "Copy & Move" tab: one-click preset buttons, one-off copy/move, undo."""

import os
import threading

from gi.repository import GLib, Gtk

from ..presets import load_transfer_presets, save_transfer_presets, short_path
from ..transfer import transfer_photo
from .presets_ui import PresetManager, TransferPresetDialog, confirm_remove, preset_button
from .widgets import (button, choose_folder, frame, heading, mnemonic_label, note, scrolled,
                      show_message, text_label, vbox)


class TransferPanel(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.items = []
        self._cancel = None
        content = vbox(10, margin=12)
        content.pack_start(heading("Copy and move"), False, False, 0)
        self.applies = text_label()
        content.pack_start(self.applies, False, False, 0)

        box = vbox(6)
        self.preset_box = vbox(6)
        box.pack_start(self.preset_box, False, False, 0)
        box.pack_start(note("Ctrl+Alt+1 to Ctrl+Alt+9 run the first nine presets."),
                       False, False, 0)
        content.pack_start(frame("Presets", box), False, False, 0)

        box = vbox(6)
        self.copy_other = button("_Copy to Another Folder…", lambda: self.run_other("copy"))
        self.move_other = button("_Move to Another Folder…", lambda: self.run_other("move"))
        box.pack_start(self.copy_other, False, False, 0)
        box.pack_start(self.move_other, False, False, 0)
        content.pack_start(frame("Choose a folder each time", box), False, False, 0)

        box = vbox(6)
        self.undo_button = button("_Undo Last Move", self.window.undo_last_move,
                                  "Move the photos of the last move back (Ctrl+Z)")
        self.undo_label = text_label()
        box.pack_start(self.undo_button, False, False, 0)
        box.pack_start(self.undo_label, False, False, 0)
        content.pack_start(frame("Undo", box), False, False, 0)

        self.stop_button = button("Stop", self.stop)
        self.progress = Gtk.ProgressBar(show_text=True)
        self.progress.set_text("Nothing copied or moved yet")
        content.pack_start(self.progress, False, False, 0)
        self.log = Gtk.TextView(editable=False, cursor_visible=False,
                                wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log.get_accessible().set_name("Copy and move results")
        log_window = Gtk.ScrolledWindow()
        log_window.set_shadow_type(Gtk.ShadowType.IN)
        log_window.set_min_content_height(120)
        log_window.add(self.log)
        content.pack_start(mnemonic_label("_Results:", self.log), False, False, 0)
        content.pack_start(log_window, False, False, 0)
        content.pack_start(self.stop_button, False, False, 0)

        expander = Gtk.Expander(label="Change copy and move presets")
        self.manager = PresetManager(self.add_preset, self.edit_preset, self.remove_preset,
                                     self.move_preset)
        self.manager.set_margin_top(6)
        expander.add(self.manager)
        content.pack_start(expander, False, False, 0)

        self.pack_start(scrolled(content), True, True, 0)
        self.stop_button.set_sensitive(False)
        self.refresh_presets()
        self.set_undo(None)
        self.set_selection([])

    # ----- presets
    def presets(self):
        return load_transfer_presets(self.window.settings)

    def refresh_presets(self, select=None):
        for child in self.preset_box.get_children():
            self.preset_box.remove(child)
        presets = self.presets()
        if not presets:
            self.preset_box.pack_start(note("No presets yet. Add one under \"Change copy and "
                                            "move presets\" below."), False, False, 0)
        for index, preset in enumerate(presets):
            shortcut = "Ctrl+Alt+%d" % (index + 1) if index < 9 else None
            b = preset_button(preset.name, preset.describe(),
                              lambda p=preset: self.run_preset(p), shortcut)
            b.set_sensitive(bool(self.items))
            self.preset_box.pack_start(b, False, False, 0)
        self.preset_box.show_all()
        self.manager.set_presets([(p.name, p.describe()) for p in presets], select)

    def _save(self, presets, select=None):
        save_transfer_presets(self.window.settings, presets)
        self.window.presets_changed()
        self.refresh_presets(select)

    def add_preset(self):
        preset = TransferPresetDialog(self.window).ask()
        if preset:
            presets = self.presets() + [preset]
            self._save(presets, len(presets) - 1)

    def edit_preset(self, index):
        presets = self.presets()
        preset = TransferPresetDialog(self.window, presets[index]).ask()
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

    # ----- selection and undo
    def set_selection(self, items):
        self.items = items
        if not items:
            self.applies.set_text("Select the photos you want to copy or move.")
        else:
            self.applies.set_text("%s selected. Each photo's .xmp file goes with it."
                                  % ("1 photo" if len(items) == 1 else
                                     "%d photos" % len(items)))
        busy = self._cancel is not None
        for child in self.preset_box.get_children():
            if isinstance(child, Gtk.Button):
                child.set_sensitive(bool(items) and not busy)
        self.copy_other.set_sensitive(bool(items) and not busy)
        self.move_other.set_sensitive(bool(items) and not busy)

    def set_undo(self, text):
        self.undo_button.set_sensitive(bool(text) and self._cancel is None)
        self.undo_label.set_text(("Last move: " + text) if text else "Nothing to undo.")

    # ----- running
    def run_preset(self, preset):
        self.run(preset.action, preset.folder, preset.conflict, preset.name)

    def run_other(self, action):
        verb = "Copy" if action == "copy" else "Move"
        folder = choose_folder(self.window, "%s the Selected Photos to…" % verb,
                               self.window.settings.get("last_transfer_folder"),
                               "_%s Here" % verb)
        if folder:
            self.window.settings.set("last_transfer_folder", folder)
            self.run(action, folder, "number", "%s to %s" % (verb, short_path(folder)))

    def run(self, action, folder, conflict, title):
        items = list(self.window.target_items())
        if not items:
            self.window.flash_status("Select one or more photos first.")
            return
        if not self.window.begin_file_job("copying or moving"):
            return
        self.window.show_tab(self)
        folder = os.path.abspath(os.path.expanduser(folder))
        self._cancel = threading.Event()
        cancel = self._cancel
        self.stop_button.set_sensitive(True)
        self.set_selection(self.items)
        self.undo_button.set_sensitive(False)
        self.log.get_buffer().set_text("")
        verb = "Copying" if action == "copy" else "Moving"
        self._log("%s: %s %d photo%s to %s" % (title, verb.lower(), len(items),
                                               "" if len(items) == 1 else "s", folder))
        self.progress.set_fraction(0)
        self.progress.set_text("%s 0 of %d" % (verb, len(items)))

        def job():
            results = []
            reserved = set()
            for index, item in enumerate(items):
                if cancel.is_set():
                    break
                result = transfer_photo(item.path, item.kind, action, folder, conflict, reserved)
                if result.dest:
                    reserved.add(result.dest)
                results.append(result)
                GLib.idle_add(self._one_done, item, result, index + 1, len(items), verb)
            GLib.idle_add(self._all_done, results, action, folder, len(items), cancel.is_set())

        # The metadata writer runs one job at a time, so a rating change that is
        # still being saved finishes before its photo is moved.
        self.window.writer.submit(job)

    def stop(self):
        if self._cancel is not None:
            self._cancel.set()
            self.progress.set_text("Stopping after the current photo…")

    def _log(self, text):
        buf = self.log.get_buffer()
        buf.insert(buf.get_end_iter(), text + "\n")
        self.log.scroll_to_mark(buf.get_insert(), 0, False, 0, 0)

    def _one_done(self, item, result, done, total, verb):
        if result.ok:  # done or skipped: the first note says which
            self._log("%s: %s" % (item.name, result.notes[0]))
            rest = result.notes[1:]
        else:
            self._log("%s: NOT DONE" % item.name)
            rest = result.notes
        for line in rest:
            self._log("    " + line)
        self.progress.set_fraction(done / float(total))
        self.progress.set_text("%s %d of %d" % (verb, done, total))
        return False

    def _all_done(self, results, action, folder, total, stopped):
        self._cancel = None
        self.stop_button.set_sensitive(False)
        done = sum(1 for r in results if r.ok and not r.skipped)
        skipped = sum(1 for r in results if r.skipped)
        failed = sum(1 for r in results if not r.ok)
        parts = ["%d %s" % (done, "copied" if action == "copy" else "moved")]
        if skipped:
            parts.append("%d skipped" % skipped)
        if failed:
            parts.append("%d failed" % failed)
        summary = ", ".join(parts)
        summary = ("Stopped after %d of %d: %s" % (len(results), total, summary) if stopped
                   else "Done: " + summary)
        self._log(summary + ".")
        self.progress.set_text(summary)
        self.window.end_file_job()
        self.window.transfer_done(results, action, folder, summary)
        self.set_undo(self.window.last_move_text or None)
        self.set_selection(self.window.target_items())
        if failed:
            show_message(self.window, "Some photos could not be %s"
                         % ("copied" if action == "copy" else "moved"),
                         "\n".join(r.notes[-1] for r in results if not r.ok)[:2000])
        return False
