"""The "Filters" tab: show only photos whose metadata matches."""

from gi.repository import GLib, Gtk

from ..constants import KIND_DESCRIPTIONS, KINDS, extension_of
from ..filters import RATING_MODES, FilterCriteria, parse_date, split_keywords
from ..labels import COLOR_HEX, COLOR_WORDS, COLORS
from .widgets import (Swatch, button, frame, heading, hbox, mnemonic_label, note, scrolled,
                      text_label, vbox)

STAR_CHOICES = [(0, "No rating (0 stars)")] + [
    (n, "%d star%s" % (n, "" if n == 1 else "s")) for n in range(1, 6)]


class FiltersPanel(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self._quiet = False
        self._timer = 0
        content = vbox(10, margin=12)
        content.pack_start(heading("Filters"), False, False, 0)
        self.summary = text_label()
        content.pack_start(self.summary, False, False, 0)
        content.pack_start(button("_Clear All Filters", self.clear), False, False, 0)

        # Rating
        box = vbox(6)
        self.rating_mode = Gtk.ComboBoxText()
        for key, text in RATING_MODES:
            self.rating_mode.append(key, text)
        self.rating_value = Gtk.ComboBoxText()
        for value, text in STAR_CHOICES:
            self.rating_value.append(str(value), text)
        row = hbox(6)
        row.pack_start(mnemonic_label("_Show:", self.rating_mode), False, False, 0)
        row.pack_start(self.rating_mode, True, True, 0)
        box.pack_start(row, False, False, 0)
        row = hbox(6)
        self.value_label = mnemonic_label("_Stars:", self.rating_value)
        row.pack_start(self.value_label, False, False, 0)
        row.pack_start(self.rating_value, True, True, 0)
        box.pack_start(row, False, False, 0)
        self.hide_rejected = Gtk.CheckButton.new_with_mnemonic("_Hide rejected photos")
        box.pack_start(self.hide_rejected, False, False, 0)
        content.pack_start(frame("Rating", box), False, False, 0)

        # Label
        box = vbox(4)
        self.label_checks = {}
        for key in COLORS + ("other", "none"):
            check = Gtk.CheckButton()
            inner = hbox(6)
            if key in COLOR_HEX and key != "other":
                inner.pack_start(Swatch(COLOR_HEX[key][0]), False, False, 0)
            text = {"other": "Other label text", "none": "No label"}.get(key, COLOR_WORDS.get(key))
            inner.pack_start(Gtk.Label(label=text, xalign=0), False, False, 0)
            check.add(inner)
            check.set_active(True)
            self.label_checks[key] = check
            box.pack_start(check, False, False, 0)
        row = hbox(6)
        row.pack_start(button("Check All", lambda: self._set_labels(True)), False, False, 0)
        row.pack_start(button("Uncheck All", lambda: self._set_labels(False)), False, False, 0)
        box.pack_start(row, False, False, 0)
        content.pack_start(frame("Label", box), False, False, 0)

        # File type
        box = hbox(12)
        self.kind_checks = {}
        for kind in KINDS:
            check = Gtk.CheckButton.new_with_label(kind)
            check.set_tooltip_text(KIND_DESCRIPTIONS[kind])
            check.set_active(True)
            self.kind_checks[kind] = check
            box.pack_start(check, False, False, 0)
        content.pack_start(frame("File type", box), False, False, 0)

        # Keywords
        box = vbox(6)
        self.keywords = Gtk.Entry()
        self.keywords.set_placeholder_text("for example: beach, family")
        box.pack_start(mnemonic_label("_Keywords (separate with commas):", self.keywords),
                       False, False, 0)
        box.pack_start(self.keywords, False, False, 0)
        self.kw_any = Gtk.RadioButton.new_with_label(None, "Photo has any of these keywords")
        self.kw_all = Gtk.RadioButton.new_with_label_from_widget(
            self.kw_any, "Photo has all of these keywords")
        box.pack_start(self.kw_any, False, False, 0)
        box.pack_start(self.kw_all, False, False, 0)
        self.no_keywords = Gtk.CheckButton.new_with_label("Only photos with no keywords")
        box.pack_start(self.no_keywords, False, False, 0)
        content.pack_start(frame("Keywords", box), False, False, 0)

        # Camera and lens
        box = vbox(6)
        self.camera = Gtk.ComboBoxText()
        self.lens = Gtk.ComboBoxText()
        box.pack_start(mnemonic_label("_Camera:", self.camera), False, False, 0)
        box.pack_start(self.camera, False, False, 0)
        box.pack_start(mnemonic_label("_Lens:", self.lens), False, False, 0)
        box.pack_start(self.lens, False, False, 0)
        content.pack_start(frame("Camera and lens", box), False, False, 0)

        # Date
        box = vbox(6)
        self.date_from = Gtk.Entry()
        self.date_to = Gtk.Entry()
        for entry in (self.date_from, self.date_to):
            entry.set_placeholder_text("YYYY-MM-DD")
            entry.set_width_chars(12)
        grid = Gtk.Grid(column_spacing=6, row_spacing=6)
        grid.attach(mnemonic_label("_From:", self.date_from), 0, 0, 1, 1)
        grid.attach(self.date_from, 1, 0, 1, 1)
        grid.attach(mnemonic_label("_To:", self.date_to), 0, 1, 1, 1)
        grid.attach(self.date_to, 1, 1, 1, 1)
        box.pack_start(grid, False, False, 0)
        self.date_error = text_label()
        box.pack_start(self.date_error, False, False, 0)
        box.pack_start(note("Both dates are included. Photos without a date taken are "
                            "hidden while a date is set."), False, False, 0)
        content.pack_start(frame("Date taken", box), False, False, 0)

        # Filename
        box = vbox(6)
        self.name = Gtk.Entry()
        box.pack_start(mnemonic_label("File_name contains:", self.name), False, False, 0)
        box.pack_start(self.name, False, False, 0)
        content.pack_start(frame("Filename", box), False, False, 0)

        self.pack_start(scrolled(content), True, True, 0)
        self._set_lists(self.camera, "Any camera", [])
        self._set_lists(self.lens, "Any lens", [])
        self._load(FilterCriteria())

        for combo in (self.rating_mode, self.rating_value, self.camera, self.lens):
            combo.connect("changed", self._changed)
        for check in (list(self.label_checks.values()) + list(self.kind_checks.values())
                      + [self.hide_rejected, self.kw_any, self.no_keywords]):
            check.connect("toggled", self._changed)
        for entry in (self.keywords, self.date_from, self.date_to, self.name):
            entry.connect("changed", self._changed_soon)

    # ----- reading / writing the widgets
    def _set_lists(self, combo, any_text, values):
        current = combo.get_active_id()
        combo.remove_all()
        combo.append("", any_text)
        for value in values:
            combo.append("=" + value, value)
        if current and current[1:] in values:
            combo.set_active_id(current)
        else:
            combo.set_active_id("")

    def set_folder_items(self, items):
        cameras = sorted({i.meta.camera for i in items if i.meta and i.meta.camera},
                         key=str.casefold)
        lenses = sorted({i.meta.lens for i in items if i.meta and i.meta.lens},
                        key=str.casefold)
        self._quiet = True
        self._set_lists(self.camera, "Any camera", cameras)
        self._set_lists(self.lens, "Any lens", lenses)
        self._quiet = False
        # Show which raw formats this folder has, e.g. "RAW (NEF, CR3)".
        raw = sorted({extension_of(i.path) for i in items if i.kind == "RAW"})
        self.kind_checks["RAW"].set_label("RAW (%s)" % ", ".join(raw) if raw else "RAW")
        # A camera or lens that is no longer in the folder falls back to "Any".
        current = self.criteria()
        if current != self.window.criteria:
            self.window.set_criteria(current)

    def _load(self, c):
        self._quiet = True
        self.rating_mode.set_active_id(c.rating_mode)
        self.rating_value.set_active_id(str(c.rating_value))
        self.hide_rejected.set_active(c.hide_rejected)
        for key, check in self.label_checks.items():
            check.set_active(key in c.labels)
        for kind, check in self.kind_checks.items():
            check.set_active(kind in c.kinds)
        self.keywords.set_text(", ".join(c.keywords))
        (self.kw_all if c.keyword_mode == "all" else self.kw_any).set_active(True)
        self.no_keywords.set_active(c.no_keywords_only)
        self.camera.set_active_id("=" + c.camera if c.camera else "")
        self.lens.set_active_id("=" + c.lens if c.lens else "")
        self.date_from.set_text(c.date_from.isoformat() if c.date_from else "")
        self.date_to.set_text(c.date_to.isoformat() if c.date_to else "")
        self.name.set_text(c.name_contains)
        self._quiet = False
        self._update_sensitivity()

    def criteria(self):
        mode = self.rating_mode.get_active_id() or "any"
        bad = []
        dates = []
        for entry, what in ((self.date_from, "From"), (self.date_to, "To")):
            text = entry.get_text().strip()
            value = parse_date(text)
            if text and value is None:
                bad.append(what)
            dates.append(value)
        if bad:
            self.date_error.set_markup(
                "<b>%s:</b> use the form YYYY-MM-DD, for example 2024-06-30." %
                GLib.markup_escape_text(" and ".join(bad)))
        else:
            self.date_error.set_text("")
        camera = self.camera.get_active_id() or ""
        lens = self.lens.get_active_id() or ""
        return FilterCriteria(
            rating_mode=mode,
            rating_value=int(self.rating_value.get_active_id() or 1),
            hide_rejected=self.hide_rejected.get_active(),
            labels=frozenset(k for k, c in self.label_checks.items() if c.get_active()),
            kinds=frozenset(k for k, c in self.kind_checks.items() if c.get_active()),
            keywords=split_keywords(self.keywords.get_text()),
            keyword_mode="all" if self.kw_all.get_active() else "any",
            no_keywords_only=self.no_keywords.get_active(),
            camera=camera[1:], lens=lens[1:],
            date_from=dates[0], date_to=dates[1],
            name_contains=self.name.get_text().strip(),
        )

    def _update_sensitivity(self):
        mode = self.rating_mode.get_active_id()
        uses_value = mode in ("at_least", "exactly", "at_most")
        self.rating_value.set_sensitive(uses_value)
        self.value_label.set_sensitive(uses_value)
        self.hide_rejected.set_sensitive(mode == "any")
        has_words = bool(self.keywords.get_text().strip())
        no_kw = self.no_keywords.get_active()
        self.kw_any.set_sensitive(has_words and not no_kw)
        self.kw_all.set_sensitive(has_words and not no_kw)
        self.keywords.set_sensitive(not no_kw)

    # ----- events
    def _changed(self, *args):
        if self._quiet:
            return
        self._update_sensitivity()
        self.window.set_criteria(self.criteria())

    def _changed_soon(self, *args):
        if self._quiet:
            return
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(250, self._fire)

    def _fire(self):
        self._timer = 0
        self._changed()
        return False

    def _set_labels(self, on):
        self._quiet = True
        for check in self.label_checks.values():
            check.set_active(on)
        self._quiet = False
        self._changed()

    def clear(self):
        self._load(FilterCriteria())
        self.window.set_criteria(self.criteria())

    def set_counts(self, shown, total, active):
        if total == 0:
            self.summary.set_text("No photos in this folder.")
        elif active:
            self.summary.set_markup("<b>Filters are on:</b> showing %d of %d photos."
                                    % (shown, total))
        else:
            self.summary.set_text("No filters are on: showing all %d photos." % total)
