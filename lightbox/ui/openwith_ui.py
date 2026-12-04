"""The "Open With" page of Preferences and its dialogs."""

import os

from gi.repository import GLib, Gtk, Pango

from ..openwith import OpenWithProgram, image_programs, load_programs, save_programs
from .presets_ui import PresetManager, _PresetDialog
from .widgets import button, confirm, mnemonic_label, note, set_margins, vbox


class OpenWithProgramDialog(_PresetDialog):
    """Add or change a program: a name, and a command (or an installed program)."""

    def __init__(self, parent, program=None):
        super().__init__(parent, "Change Open With Program" if program else
                         "Add a Program by Its Command")
        self.set_default_size(560, -1)
        self.program = program or OpenWithProgram("", command="")
        grid = Gtk.Grid(column_spacing=8, row_spacing=10)
        set_margins(grid, 14)
        self.name = Gtk.Entry()
        self.name.set_text(self.program.name)
        self.name.set_activates_default(True)
        self.name.set_placeholder_text("for example: RawTherapee")
        grid.attach(mnemonic_label("_Name in the menu:", self.name), 0, 0, 1, 1)
        grid.attach(self.name, 1, 0, 2, 1)
        self.command = Gtk.Entry()
        self.command.set_hexpand(True)
        if self.program.desktop_id:
            grid.attach(Gtk.Label(label="Program:", xalign=0), 0, 1, 1, 1)
            grid.attach(Gtk.Label(label="The installed program %s" % self.program.desktop_id,
                                  xalign=0), 1, 1, 2, 1)
        else:
            self.command.set_text(self.program.command)
            self.command.set_placeholder_text("for example: rawtherapee")
            grid.attach(mnemonic_label("_Command:", self.command), 0, 1, 1, 1)
            grid.attach(self.command, 1, 1, 1, 1)
            grid.attach(button("C_hoose Program…", self._choose), 2, 1, 1, 1)
            grid.attach(note("The selected photos are added at the end of the command. To "
                             "place them elsewhere, write %F where all of them go, or %f "
                             "to start the program once for each photo.", 64), 0, 2, 3, 1)
        grid.attach(self.error, 0, 3, 3, 1)
        self.get_content_area().pack_start(grid, True, True, 0)

    def _choose(self):
        dialog = Gtk.FileChooserDialog(title="Choose the Program", transient_for=self,
                                       action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("_Cancel", Gtk.ResponseType.CANCEL,
                           "_Use This Program", Gtk.ResponseType.ACCEPT)
        dialog.set_current_folder("/usr/bin")
        if dialog.run() == Gtk.ResponseType.ACCEPT:
            path = dialog.get_filename()
            self.command.set_text(GLib.shell_quote(path) if " " in path else path)
            if not self.name.get_text().strip():
                self.name.set_text(os.path.basename(path))
        dialog.destroy()

    def result(self):
        name = self.name.get_text().strip()
        if not name:
            return None, "Type the name to show in the Open With menu."
        if self.program.desktop_id:
            return OpenWithProgram(name, desktop_id=self.program.desktop_id), None
        command = self.command.get_text().strip()
        program = OpenWithProgram.from_dict({"name": name, "command": command})
        if program is None:
            return None, "Type the command that starts the program."
        return program, None


class InstalledProgramDialog(Gtk.Dialog):
    """Pick one of the installed programs that open photos."""

    def __init__(self, parent, programs):
        super().__init__(title="Add an Installed Program", transient_for=parent, modal=True)
        self.add_button("_Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("_Add Program", Gtk.ResponseType.ACCEPT)
        self.set_default_response(Gtk.ResponseType.ACCEPT)
        self.set_default_size(520, 420)
        self.programs = programs
        box = vbox(8, margin=12)
        if programs:
            box.pack_start(note("These installed programs say they can open JPG or raw "
                                "photos. Choose one to add to the Open With menu.", 64),
                           False, False, 0)
        else:
            box.pack_start(note("No installed program says it can open JPG or raw photos. "
                                "Use \"Add Command…\" instead.", 64), False, False, 0)
        self.store = Gtk.ListStore(str, str)
        for program in programs:
            self.store.append([program.name, program.desktop_id])
        self.view = Gtk.TreeView(model=self.store)
        self.view.append_column(Gtk.TreeViewColumn("Program", Gtk.CellRendererText(
            ellipsize=Pango.EllipsizeMode.END), text=0))
        self.view.append_column(Gtk.TreeViewColumn("Desktop file", Gtk.CellRendererText(
            ellipsize=Pango.EllipsizeMode.END), text=1))
        self.view.connect("row-activated", lambda *_: self.response(Gtk.ResponseType.ACCEPT))
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.add(self.view)
        box.pack_start(sw, True, True, 0)
        self.get_content_area().pack_start(box, True, True, 0)

    def ask(self):
        self.show_all()
        chosen = None
        if self.run() == Gtk.ResponseType.ACCEPT:
            model, it = self.view.get_selection().get_selected()
            if it is not None:
                chosen = self.programs[model.get_path(it).get_indices()[0]]
        self.destroy()
        return chosen


class OpenWithPage(Gtk.Box):
    """Preferences page: the programs listed under Open With."""

    def __init__(self, window, settings, on_changed):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        set_margins(self, 12)
        self.window = window
        self.settings = settings
        self.on_changed = on_changed
        self.pack_start(note("These programs appear under File > Open With and in the "
                             "right-click menu of the thumbnails and the large view. The "
                             "selected photos are opened in the program you choose.", 70),
                        False, False, 0)
        self.manager = PresetManager(
            self.add_installed, self.edit, self.remove, self.move,
            add_text="_Add Installed Program…", columns=("Name in the menu", "Program"),
            extra_buttons=[("Add _Command…", self.add_command)])
        self.manager.set_size_request(-1, 260)
        self.pack_start(self.manager, True, True, 0)
        self.refresh()

    def programs(self):
        return load_programs(self.settings)

    def refresh(self, select=None):
        self.manager.set_presets([(p.name, p.describe()) for p in self.programs()], select)

    def _save(self, programs, select=None):
        save_programs(self.settings, programs)
        self.refresh(select)
        self.on_changed({"open_with"})

    def add_installed(self):
        program = InstalledProgramDialog(self.get_toplevel(), image_programs()).ask()
        if program:
            programs = self.programs() + [program]
            self._save(programs, len(programs) - 1)

    def add_command(self):
        program = OpenWithProgramDialog(self.get_toplevel()).ask()
        if program:
            programs = self.programs() + [program]
            self._save(programs, len(programs) - 1)

    def edit(self, index):
        programs = self.programs()
        program = OpenWithProgramDialog(self.get_toplevel(), programs[index]).ask()
        if program:
            programs[index] = program
            self._save(programs, index)

    def remove(self, index):
        programs = self.programs()
        if confirm(self.get_toplevel(), "Remove \"%s\" from Open With?" % programs[index].name,
                   "Only the menu entry is removed. The program stays installed.",
                   "_Remove"):
            del programs[index]
            self._save(programs)

    def move(self, index, step):
        programs = self.programs()
        new = index + step
        if 0 <= new < len(programs):
            programs[index], programs[new] = programs[new], programs[index]
            self._save(programs, new)
