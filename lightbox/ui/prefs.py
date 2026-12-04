"""The Preferences window."""

from gi.repository import Gtk

from ..labels import COLOR_HEX, COLOR_WORDS, COLORS, LABEL_SET_ORDER, LABEL_SETS
from . import theme
from .openwith_ui import OpenWithPage
from .widgets import Swatch, frame, mnemonic_label, note, vbox


class PreferencesDialog(Gtk.Dialog):
    PAGES = ("appearance", "labels", "saving", "open_with")

    def __init__(self, window, on_changed, start_page="appearance"):
        super().__init__(title="Preferences", transient_for=window, modal=True)
        self.settings = window.settings
        self.on_changed = on_changed
        self.add_button("_Close", Gtk.ResponseType.CLOSE)
        self.set_default_size(600, -1)
        self.connect("response", lambda d, r: d.destroy())
        s = self.settings

        notebook = Gtk.Notebook()
        self.notebook = notebook
        self.get_content_area().pack_start(notebook, True, True, 0)

        # ---- Appearance
        page = vbox(10, margin=12)
        self.theme = Gtk.ComboBoxText()
        self.theme.append("", "Use the desktop theme (now: %s)" % theme.desktop_theme())
        for name in theme.list_themes():
            self.theme.append(name, name)
        self.theme.set_active_id(s.get("theme") if s.get("theme") in theme.list_themes() else "")
        box = vbox(6)
        box.pack_start(mnemonic_label("_Theme:", self.theme), False, False, 0)
        box.pack_start(self.theme, False, False, 0)
        self.dark = Gtk.CheckButton.new_with_mnemonic("Use the theme's _dark version, if it has one")
        self.dark.set_active(s.get("prefer_dark"))
        box.pack_start(self.dark, False, False, 0)
        box.pack_start(note("Lightbox follows the theme chosen in XFCE's Appearance "
                            "settings unless you pick another one here. Any GTK 3 theme "
                            "installed in /usr/share/themes, ~/.themes or "
                            "~/.local/share/themes can be used."), False, False, 0)
        if theme.env_override():
            box.pack_start(note("Note: the GTK_THEME environment variable is set to \"%s\", "
                                "which overrides these choices." % theme.env_override()),
                           False, False, 0)
        page.pack_start(frame("Theme", box), False, False, 0)
        notebook.append_page(page, Gtk.Label(label="Appearance"))

        # ---- Labels
        page = vbox(10, margin=12)
        box = vbox(6)
        self.label_set = Gtk.ComboBoxText()
        for key in LABEL_SET_ORDER:
            if key == "custom":
                self.label_set.append(key, "Custom names (type them below)")
            else:
                title, names = LABEL_SETS[key]
                self.label_set.append(key, "%s: %s" % (title, ", ".join(names)))
        self.label_set.set_active_id(s.get("label_set"))
        box.pack_start(mnemonic_label("Label _names to write:", self.label_set), False, False, 0)
        box.pack_start(self.label_set, False, False, 0)
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.custom_entries = []
        custom = list(s.get("custom_label_names")) + [""] * 5
        for row, color in enumerate(COLORS):
            grid.attach(Swatch(COLOR_HEX[color][0]), 0, row, 1, 1)
            entry = Gtk.Entry()
            entry.set_text(custom[row])
            grid.attach(mnemonic_label("%s:" % COLOR_WORDS[color], entry), 1, row, 1, 1)
            grid.attach(entry, 2, row, 1, 1)
            entry.connect("changed", lambda *_: self._save_labels())
            self.custom_entries.append(entry)
        self.custom_grid = grid
        box.pack_start(grid, False, False, 0)
        box.pack_start(note(
            "Adobe programs store a label as its name, not its color. Lightroom shows a "
            "label as white unless its name matches Lightroom's current label set "
            "(Metadata > Color Label Set), so pick the set you use there. Labels with any "
            "of these names are recognized when reading."), False, False, 0)
        page.pack_start(frame("Color labels", box), False, False, 0)
        notebook.append_page(page, Gtk.Label(label="Labels"))

        # ---- Saving
        page = vbox(10, margin=12)
        box = vbox(6)
        self.dng_auto = Gtk.RadioButton.new_with_mnemonic(
            None, "_Automatic (recommended): in the DNG's .xmp file when it has one, "
                  "otherwise inside the DNG")
        self.dng_embedded = Gtk.RadioButton.new_with_mnemonic_from_widget(
            self.dng_auto, "Always _inside the DNG file")
        self.dng_sidecar = Gtk.RadioButton.new_with_mnemonic_from_widget(
            self.dng_auto, "Always in a _separate .xmp file")
        self.dng_modes = {"auto": self.dng_auto, "embedded": self.dng_embedded,
                          "sidecar": self.dng_sidecar}
        self.dng_modes.get(s.get("dng_metadata_mode"), self.dng_auto).set_active(True)
        box.pack_start(Gtk.Label(label="Read and save DNG ratings, labels and keywords:",
                                 xalign=0), False, False, 0)
        for radio in self.dng_modes.values():
            radio.get_child().set_line_wrap(True)
            box.pack_start(radio, False, False, 0)
        box.pack_start(note("Adobe software keeps DNG information either inside the DNG or, "
                            "in newer versions, in a .xmp file with the same name. "
                            "Automatic follows whichever your files use."), False, False, 0)
        box.pack_start(note("JPG files always keep this information inside the file. RAW "
                            "files (NEF, CR2, CR3, ARW and other camera raw formats) always "
                            "use a separate .xmp file with the same name, exactly like Adobe "
                            "programs; the raw file itself is never changed."), False, False, 0)
        page.pack_start(frame("Where information is saved", box), False, False, 0)
        box = vbox(6)
        self.shared_cache = Gtk.CheckButton.new_with_mnemonic(
            "Share _thumbnails with other programs (~/.cache/thumbnails, used by Thunar)")
        self.shared_cache.set_active(s.get("shared_thumbnail_cache"))
        box.pack_start(self.shared_cache, False, False, 0)
        self.hidden = Gtk.CheckButton.new_with_mnemonic("Show _hidden folders and files")
        self.hidden.set_active(s.get("show_hidden_folders"))
        box.pack_start(self.hidden, False, False, 0)
        page.pack_start(frame("Folders and thumbnails", box), False, False, 0)
        notebook.append_page(page, Gtk.Label(label="Saving and Folders"))

        # ---- Open With
        self.open_with_page = OpenWithPage(window, self.settings, on_changed)
        notebook.append_page(self.open_with_page, Gtk.Label(label="Open With"))

        self.theme.connect("changed", self._theme_changed)
        self.dark.connect("toggled", self._theme_changed)
        self.label_set.connect("changed", lambda *_: self._save_labels())
        for radio in self.dng_modes.values():
            radio.connect("toggled", self._other_changed)
        self.shared_cache.connect("toggled", self._other_changed)
        self.hidden.connect("toggled", self._other_changed)
        self._update_custom()
        self.show_all()
        if start_page in self.PAGES:
            notebook.set_current_page(self.PAGES.index(start_page))

    def _update_custom(self):
        self.custom_grid.set_sensitive(self.label_set.get_active_id() == "custom")

    def _theme_changed(self, *args):
        self.settings.set("theme", self.theme.get_active_id() or "")
        self.settings.set("prefer_dark", self.dark.get_active())
        theme.apply(self.settings)
        self.settings.save()

    def _save_labels(self):
        self.settings.set("label_set", self.label_set.get_active_id() or "lightroom")
        self.settings.set("custom_label_names", [e.get_text().strip() for e in self.custom_entries])
        self._update_custom()
        self.settings.save()
        self.on_changed({"labels"})

    def _other_changed(self, *args):
        changed = set()
        mode = next(key for key, radio in self.dng_modes.items() if radio.get_active())
        if mode != self.settings.get("dng_metadata_mode"):
            self.settings.set("dng_metadata_mode", mode)
            changed.add("dng_metadata_mode")
        if self.shared_cache.get_active() != self.settings.get("shared_thumbnail_cache"):
            self.settings.set("shared_thumbnail_cache", self.shared_cache.get_active())
            changed.add("shared_thumbnail_cache")
        if self.hidden.get_active() != self.settings.get("show_hidden_folders"):
            self.settings.set("show_hidden_folders", self.hidden.get_active())
            changed.add("show_hidden_folders")
        if changed:
            self.settings.save()
            self.on_changed(changed)
