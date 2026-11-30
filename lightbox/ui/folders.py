"""The "Folders" panel: a lazily loaded folder tree with Home, Pictures, the
whole computer and mounted drives at the top level."""

import os

from gi.repository import Gio, GLib, GObject, Gtk, Pango

from ..library import natural_key
from .widgets import heading

COL_NAME, COL_PATH, COL_LOADED = 0, 1, 2
PLACEHOLDER = "Loading…"


def _subfolders(path, show_hidden):
    try:
        entries = list(os.scandir(path))
    except OSError:
        return []
    found = []
    for entry in entries:
        if not show_hidden and entry.name.startswith("."):
            continue
        try:
            if entry.is_dir():
                found.append((entry.name, entry.path))
        except OSError:
            continue
    found.sort(key=lambda e: natural_key(e[0]))
    return found


def _has_subfolder(path, show_hidden):
    try:
        with os.scandir(path) as it:
            for entry in it:
                if not show_hidden and entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir():
                        return True
                except OSError:
                    continue
    except OSError:
        return False
    return False


class FolderTree(Gtk.Box):
    __gsignals__ = {
        "folder-chosen": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, show_hidden=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.show_hidden = show_hidden
        self._revealing = False
        self.pack_start(heading("Folders"), False, False, 0)

        self.store = Gtk.TreeStore(str, str, bool)
        self.view = Gtk.TreeView(model=self.store)
        self.view.set_headers_visible(False)
        self.view.set_enable_search(False)   # number keys set ratings instead
        self.view.get_accessible().set_name("Folders")
        renderer = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
        column = Gtk.TreeViewColumn("Folder", renderer, text=COL_NAME)
        self.view.append_column(column)
        self.view.connect("test-expand-row", self._on_test_expand)
        self.view.connect("row-expanded", self._on_row_expanded)
        self.view.connect("row-activated", self._on_row_activated)
        self.view.get_selection().connect("changed", self._on_selection_changed)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.add(self.view)
        self.pack_start(sw, True, True, 0)

        self.monitor = Gio.VolumeMonitor.get()
        self.monitor.connect("mount-added", lambda *_: self.rebuild())
        self.monitor.connect("mount-removed", lambda *_: self.rebuild())
        self.rebuild()

    # ----- building
    def roots(self):
        home = GLib.get_home_dir()
        roots = [("Home folder", home)]
        pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if pictures and os.path.isdir(pictures) and pictures != home:
            roots.append(("Pictures", pictures))
        for mount in self.monitor.get_mounts():
            root = mount.get_root()
            path = root.get_path() if root else None
            if path and os.path.isdir(path):
                roots.append(("Drive: " + mount.get_name(), path))
        roots.append(("Whole computer (/)", "/"))
        return roots

    def rebuild(self):
        current = self.selected_path()
        self.store.clear()
        for name, path in self.roots():
            self._add(None, name, path)
        if current:
            self.reveal(current)

    def _add(self, parent, name, path):
        it = self.store.append(parent, [name, path, False])
        if _has_subfolder(path, self.show_hidden):
            self.store.append(it, [PLACEHOLDER, "", True])
        return it

    def _load_children(self, it):
        if self.store[it][COL_LOADED]:
            return
        self.store[it][COL_LOADED] = True
        placeholders = []
        child = self.store.iter_children(it)
        while child is not None:
            placeholders.append(self.store.get_path(child))
            child = self.store.iter_next(child)
        # Add the real rows before removing the placeholder, so the row never
        # becomes childless (GTK would collapse it).
        for name, path in _subfolders(self.store[it][COL_PATH], self.show_hidden):
            self._add(it, name, path)
        for path in reversed(placeholders):
            self.store.remove(self.store.get_iter(path))

    def set_show_hidden(self, show):
        if show != self.show_hidden:
            self.show_hidden = show
            self.rebuild()

    # ----- events
    def _on_test_expand(self, view, it, path):
        self._load_children(it)  # fill in before GTK expands the row
        return not self.store.iter_has_child(it)  # True blocks expanding an empty row

    def _on_row_expanded(self, view, it, path):
        self._load_children(it)

    def _on_row_activated(self, view, path, column):
        if view.row_expanded(path):
            view.collapse_row(path)
        else:
            view.expand_row(path, False)

    def _on_selection_changed(self, selection):
        if self._revealing:
            return
        path = self.selected_path()
        if path:
            self.emit("folder-chosen", path)

    def selected_path(self):
        model, it = self.view.get_selection().get_selected()
        if it is None:
            return None
        return model[it][COL_PATH] or None

    # ----- showing a folder chosen elsewhere
    def reveal(self, target):
        """Expand the tree down to target and select it, without emitting."""
        target = os.path.abspath(target)
        best, best_path = None, ""
        it = self.store.get_iter_first()
        while it is not None:
            root = self.store[it][COL_PATH]
            prefix = root.rstrip("/") + "/"
            if (target == root or target.startswith(prefix)) and len(root) > len(best_path):
                best, best_path = it, root
            it = self.store.iter_next(it)
        self._revealing = True
        try:
            selection = self.view.get_selection()
            if best is None:
                selection.unselect_all()
                return
            relative = os.path.relpath(target, best_path)
            parts = [] if relative == "." else relative.split(os.sep)
            it = best
            for part in parts:
                self.view.expand_row(self.store.get_path(it), False)
                self._load_children(it)
                wanted = os.path.join(self.store[it][COL_PATH], part)
                child = self.store.iter_children(it)
                while child is not None and self.store[child][COL_PATH] != wanted:
                    child = self.store.iter_next(child)
                if child is None:  # e.g. a hidden folder: don't point at a parent
                    selection.unselect_all()
                    return
                it = child
            selection.select_iter(it)
            self.view.scroll_to_cell(self.store.get_path(it), None, False, 0, 0)
        finally:
            self._revealing = False
