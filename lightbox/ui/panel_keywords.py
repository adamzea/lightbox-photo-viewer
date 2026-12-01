"""The "Keywords" tab."""

from collections import Counter

from gi.repository import Gtk

from ..filters import split_keywords
from .widgets import button, heading, hbox, mnemonic_label, note, scrolled, text_label, vbox

COL_ACTIVE, COL_INCONSISTENT, COL_WORD, COL_SELECTED, COL_FOLDER = range(5)


class KeywordsPanel(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.items = []
        self.folder_counts = Counter()
        content = vbox(8, margin=12)
        content.pack_start(heading("Keywords"), False, False, 0)
        self.applies = text_label()
        content.pack_start(self.applies, False, False, 0)

        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("for example: beach, family, 2024 trip")
        self.entry.connect("activate", lambda *_: self.add_typed())
        self.completion_store = Gtk.ListStore(str)
        completion = Gtk.EntryCompletion()
        completion.set_model(self.completion_store)
        completion.set_text_column(0)
        completion.set_match_func(self._match, None)
        completion.connect("match-selected", self._on_match_selected)
        self.entry.set_completion(completion)
        content.pack_start(mnemonic_label("_Add keywords (separate several with commas):",
                                       self.entry), False, False, 0)
        row = hbox(6)
        row.pack_start(self.entry, True, True, 0)
        self.add_button = button("Add to Selected _Photos", self.add_typed)
        row.pack_start(self.add_button, False, False, 0)
        content.pack_start(row, False, False, 0)

        content.pack_start(heading("Keywords used in this folder"), False, False, 4)
        content.pack_start(note("Tick a keyword to add it to every selected photo. Untick it "
                             "to remove it from them. A dash in the box means only some "
                             "of the selected photos have it."), False, False, 0)
        self.store = Gtk.ListStore(bool, bool, str, str, int)
        self.store.set_sort_column_id(COL_WORD, Gtk.SortType.ASCENDING)
        self.view = Gtk.TreeView(model=self.store)
        self.view.set_enable_search(False)
        self.view.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        toggle = Gtk.CellRendererToggle()
        toggle.connect("toggled", self._on_toggled)
        self.view.append_column(Gtk.TreeViewColumn("On selected photos", toggle,
                                                   active=COL_ACTIVE,
                                                   inconsistent=COL_INCONSISTENT))
        word_col = Gtk.TreeViewColumn("Keyword", Gtk.CellRendererText(), text=COL_WORD)
        word_col.set_expand(True)
        word_col.set_sort_column_id(COL_WORD)
        self.view.append_column(word_col)
        self.view.append_column(Gtk.TreeViewColumn("Selected", Gtk.CellRendererText(),
                                                   text=COL_SELECTED))
        folder_col = Gtk.TreeViewColumn("In folder", Gtk.CellRendererText(), text=COL_FOLDER)
        folder_col.set_sort_column_id(COL_FOLDER)
        self.view.append_column(folder_col)
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(200)
        sw.add(self.view)
        content.pack_start(sw, True, True, 0)
        buttons = hbox(6)
        self.remove_button = button("_Remove Highlighted from Selected Photos",
                                    self.remove_highlighted)
        buttons.pack_start(self.remove_button, False, False, 0)
        content.pack_start(buttons, False, False, 0)
        self.pack_start(scrolled(content), True, True, 0)
        self.set_selection([])

    # ----- data
    def set_folder_items(self, items):
        counts = Counter()
        for item in items:
            if item.meta:
                for word in item.meta.keywords:
                    counts[word] += 1
        self.folder_counts = counts
        self.completion_store.clear()
        for word in sorted(counts, key=str.casefold):
            self.completion_store.append([word])
        self._rebuild()

    def set_selection(self, items):
        self.items = items
        count = len(items)
        for widget in (self.entry, self.add_button, self.view, self.remove_button):
            widget.set_sensitive(count > 0)
        if count == 0:
            self.applies.set_text("Select photos to add or remove keywords.")
        else:
            self.applies.set_text("Changes apply to the %s." % (
                "selected photo" if count == 1 else "%d selected photos" % count))
        self._rebuild()

    def _rebuild(self):
        selected = Counter()
        metas = [i.meta for i in self.items if i.meta]
        for meta in metas:
            for word in {w.casefold(): w for w in meta.keywords}.values():
                selected[word.casefold()] += 1
        words = {w.casefold(): w for w in self.folder_counts}
        for meta in metas:
            for word in meta.keywords:
                words.setdefault(word.casefold(), word)
        folder = Counter()
        for word, n in self.folder_counts.items():
            folder[word.casefold()] += n
        highlighted = set(self.highlighted())
        self.store.clear()
        total = len(metas)
        for key, word in words.items():
            have = selected.get(key, 0)
            if total == 0:
                text = ""
            elif have == total:
                text = "All %d" % total if total > 1 else "Yes"
            elif have == 0:
                text = "None"
            else:
                text = "%d of %d" % (have, total)
            it = self.store.append([total > 0 and have == total, 0 < have < total, word, text,
                                    folder.get(key, 0)])
            if word in highlighted:
                self.view.get_selection().select_iter(it)

    def highlighted(self):
        model, paths = self.view.get_selection().get_selected_rows()
        return [model[p][COL_WORD] for p in paths]

    # ----- actions
    def add_typed(self):
        words = split_keywords(self.entry.get_text())
        if words and self.items:
            self.window.change_keywords(add=words)
            self.entry.set_text("")

    def remove_highlighted(self):
        words = self.highlighted()
        if words and self.items:
            self.window.change_keywords(remove=words)

    def _on_toggled(self, renderer, path):
        if not self.items:
            return
        row = self.store[path]
        word = row[COL_WORD]
        if row[COL_ACTIVE]:
            self.window.change_keywords(remove=[word])
        else:
            self.window.change_keywords(add=[word])

    # ----- completion on the last comma-separated word
    def _match(self, completion, key, it, data):
        last = key.split(",")[-1].strip().casefold()
        if not last:
            return False
        word = completion.get_model()[it][0]
        return word.casefold().startswith(last)

    def _on_match_selected(self, completion, model, it):
        parts = [p.strip() for p in self.entry.get_text().split(",")[:-1] if p.strip()]
        parts.append(model[it][0])
        self.entry.set_text(", ".join(parts) + ", ")
        self.entry.set_position(-1)
        return True
