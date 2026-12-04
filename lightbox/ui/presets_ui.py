"""Preset buttons, the preset list editor, and the preset dialogs."""

import os

from gi.repository import GLib, Gtk, Pango

from ..presets import CONFLICTS, ExportPreset, TransferPreset
from .export_form import ExportOptionsForm
from .widgets import button, choose_folder, confirm, hbox, mnemonic_label, note, set_margins, vbox


def preset_button(name, description, callback, shortcut=None):
    """A wide button: the preset's name, with what it does underneath."""
    b = Gtk.Button()
    box = vbox(2)
    title = Gtk.Label(xalign=0)
    title.set_markup("<b>%s</b>" % GLib.markup_escape_text(name))
    title.set_ellipsize(Pango.EllipsizeMode.END)
    detail = Gtk.Label(xalign=0)
    text = description + ("   ·   %s" % shortcut if shortcut else "")
    detail.set_text(text)
    detail.set_line_wrap(True)
    detail.get_style_context().add_class("dim-label")
    box.pack_start(title, False, False, 0)
    box.pack_start(detail, False, False, 0)
    b.add(box)
    b.set_tooltip_text(text)
    b.connect("clicked", lambda *_: callback())
    return b


class PresetManager(Gtk.Box):
    """A list with Add, Edit, Remove, Move Up and Move Down (and extra buttons).
    Used for presets and for Open With programs."""

    def __init__(self, on_add, on_edit, on_remove, on_move, add_text="_Add Preset…",
                 columns=("Button name", "What it does"), extra_buttons=()):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.on_edit = on_edit
        self.store = Gtk.ListStore(str, str)
        self.view = Gtk.TreeView(model=self.store)
        self.view.set_enable_search(False)
        name_col = Gtk.TreeViewColumn(columns[0], Gtk.CellRendererText(
            ellipsize=Pango.EllipsizeMode.END), text=0)
        name_col.set_resizable(True)
        name_col.set_min_width(120)
        self.view.append_column(name_col)
        self.view.append_column(Gtk.TreeViewColumn(columns[1], Gtk.CellRendererText(
            ellipsize=Pango.EllipsizeMode.END), text=1))
        self.view.get_selection().connect("changed", lambda *_: self._update())
        self.view.connect("row-activated", lambda *_: self._edit())
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(110)
        sw.add(self.view)
        self.pack_start(sw, True, True, 0)

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(6)
        flow.set_column_spacing(6)
        flow.set_row_spacing(6)
        self.add_button = button(add_text, on_add)
        extras = [button(text, callback) for text, callback in extra_buttons]
        self.edit_button = button("_Edit…", self._edit)
        self.remove_button = button("Re_move", lambda: self._with_index(on_remove))
        self.up_button = button("Move _Up", lambda: self._with_index(lambda i: on_move(i, -1)))
        self.down_button = button("Move _Down",
                                  lambda: self._with_index(lambda i: on_move(i, 1)))
        for b in [self.add_button] + extras + [self.edit_button, self.remove_button,
                                               self.up_button, self.down_button]:
            child = Gtk.FlowBoxChild()
            child.set_can_focus(False)
            child.set_halign(Gtk.Align.START)
            child.add(b)
            flow.add(child)
        self.pack_start(flow, False, False, 0)
        self._update()

    def set_presets(self, rows, select=None):
        self.store.clear()
        for name, description in rows:
            self.store.append([name, description])
        if select is not None and 0 <= select < len(rows):
            self.view.get_selection().select_path(Gtk.TreePath.new_from_indices([select]))
        self._update()

    def selected_index(self):
        model, it = self.view.get_selection().get_selected()
        return model.get_path(it).get_indices()[0] if it is not None else None

    def _with_index(self, callback):
        index = self.selected_index()
        if index is not None:
            callback(index)

    def _edit(self):
        self._with_index(self.on_edit)

    def _update(self):
        index = self.selected_index()
        count = len(self.store)
        self.edit_button.set_sensitive(index is not None)
        self.remove_button.set_sensitive(index is not None)
        self.up_button.set_sensitive(index is not None and index > 0)
        self.down_button.set_sensitive(index is not None and index < count - 1)


class _PresetDialog(Gtk.Dialog):
    def __init__(self, parent, title):
        super().__init__(title=title, transient_for=parent, modal=True)
        self.add_button("_Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("_Save Preset", Gtk.ResponseType.ACCEPT)
        self.set_default_response(Gtk.ResponseType.ACCEPT)
        self.error = Gtk.Label(xalign=0)
        self.error.set_line_wrap(True)

    def show_error(self, text):
        self.error.set_markup("<b>%s</b>" % GLib.markup_escape_text(text))

    def ask(self):
        """Run until the input is valid or the dialog is cancelled."""
        self.show_all()
        while True:
            if self.run() != Gtk.ResponseType.ACCEPT:
                self.destroy()
                return None
            preset, problem = self.result()
            if preset is not None:
                self.destroy()
                return preset
            self.show_error(problem)


class TransferPresetDialog(_PresetDialog):
    def __init__(self, parent, preset=None):
        super().__init__(parent, "Edit Copy or Move Preset" if preset else
                         "New Copy or Move Preset")
        self.set_default_size(520, -1)
        preset = preset or TransferPreset("", "copy", "", "number")
        self._auto_name = not preset.name
        grid = Gtk.Grid(column_spacing=8, row_spacing=10)
        set_margins(grid, 14)
        self.name = Gtk.Entry()
        self.name.set_text(preset.name)
        self.name.set_activates_default(True)
        self.name.set_placeholder_text("for example: Copy to Temp folder")
        grid.attach(mnemonic_label("Button _name:", self.name), 0, 0, 1, 1)
        grid.attach(self.name, 1, 0, 2, 1)

        self.copy = Gtk.RadioButton.new_with_mnemonic(None, "_Copy the selected photos")
        self.move = Gtk.RadioButton.new_with_mnemonic_from_widget(
            self.copy, "_Move the selected photos")
        (self.move if preset.action == "move" else self.copy).set_active(True)
        grid.attach(Gtk.Label(label="When clicked:", xalign=0), 0, 1, 1, 1)
        actions = vbox(4)
        actions.pack_start(self.copy, False, False, 0)
        actions.pack_start(self.move, False, False, 0)
        grid.attach(actions, 1, 1, 2, 1)

        self.folder = Gtk.Entry()
        self.folder.set_text(preset.folder)
        self.folder.set_hexpand(True)
        grid.attach(mnemonic_label("_Folder:", self.folder), 0, 2, 1, 1)
        grid.attach(self.folder, 1, 2, 1, 1)
        grid.attach(button("C_hoose Folder…", self._choose), 2, 2, 1, 1)

        self.conflict = Gtk.ComboBoxText()
        for key, text in CONFLICTS:
            self.conflict.append(key, text)
        self.conflict.set_active_id(preset.conflict)
        grid.attach(mnemonic_label("If the _name is taken:", self.conflict), 0, 3, 1, 1)
        grid.attach(self.conflict, 1, 3, 2, 1)

        grid.attach(note("Each photo's .xmp file (its rating, label, keywords and Lightroom "
                         "edits) always goes with it. The folder is created if it doesn't "
                         "exist yet.", 60), 0, 4, 3, 1)
        grid.attach(self.error, 0, 5, 3, 1)
        self.get_content_area().pack_start(grid, True, True, 0)

        self.name.connect("changed", self._name_changed)
        self.folder.connect("changed", lambda *_: self._suggest_name())
        self.copy.connect("toggled", lambda *_: self._suggest_name())
        self._suggesting = False

    def _name_changed(self, *args):
        if not self._suggesting:
            self._auto_name = not self.name.get_text().strip()

    def _suggest_name(self):
        if not self._auto_name:
            return
        folder = os.path.basename(os.path.expanduser(self.folder.get_text().strip()).rstrip("/"))
        if not folder:
            return
        self._suggesting = True
        self.name.set_text("%s to %s" % ("Copy" if self.copy.get_active() else "Move", folder))
        self._suggesting = False

    def _choose(self):
        chosen = choose_folder(self, "Choose the Folder for This Preset",
                               self.folder.get_text().strip())
        if chosen:
            self.folder.set_text(chosen)

    def result(self):
        name = self.name.get_text().strip()
        folder = self.folder.get_text().strip()
        if not name:
            return None, "Type a name for the button."
        if not folder:
            return None, "Choose the folder the photos go to."
        action = "move" if self.move.get_active() else "copy"
        return TransferPreset(name, action, folder, self.conflict.get_active_id()), None


class ExportPresetDialog(_PresetDialog):
    def __init__(self, parent, preset):
        super().__init__(parent, "Edit Export Preset" if preset.name else "New Export Preset")
        self.set_default_size(600, 700)
        content = vbox(10, margin=14)
        self.name = Gtk.Entry()
        self.name.set_text(preset.name)
        self.name.set_placeholder_text("for example: Export for Web")
        row = hbox(8)
        row.pack_start(mnemonic_label("Button _name:", self.name), False, False, 0)
        row.pack_start(self.name, True, True, 0)
        content.pack_start(row, False, False, 0)
        self.form = ExportOptionsForm(self, preset.options)
        content.pack_start(self.form, False, False, 0)
        content.pack_start(self.error, False, False, 0)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(content)
        self.get_content_area().pack_start(sw, True, True, 0)

    def result(self):
        name = self.name.get_text().strip()
        options = self.form.get_options()
        if not name:
            return None, "Type a name for the button."
        if not options.dest_folder:
            return None, "Choose the folder the exported photos go to."
        return ExportPreset(name, options), None


def confirm_remove(parent, name):
    return confirm(parent, "Remove the preset \"%s\"?" % name,
                   "Only the button is removed. No photos or folders are changed.",
                   "_Remove Preset")
