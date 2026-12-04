"""The main window: menus, toolbar, folders, thumbnails, large view, side panels."""

import dataclasses
import os
from concurrent.futures import ThreadPoolExecutor

from gi.repository import Gdk, GLib, Gtk, Pango

from .. import APP_NAME, VERSION
from ..filters import FilterCriteria, matches
from ..labels import COLOR_WORDS, COLORS, LabelScheme
from ..library import SORT_KEYS, scan_folder, sort_items
from ..loader import FolderLoader
from ..metadata import MetadataWriteError, merge_keywords, read_photo_meta, write_photo_meta
from .. import openwith
from ..openwith import load_programs
from ..presets import load_export_presets, load_transfer_presets, short_path
from ..previews import fit_pixbuf, load_pixbuf
from ..thumbcache import ThumbCache
from ..transfer import undo_moves
from .folders import FolderTree
from .grid import THUMB_PX, THUMB_SIZES, ThumbnailGrid, rating_words
from .panel_details import DetailsPanel
from .panel_export import ExportPanel
from .panel_filters import FiltersPanel
from .panel_keywords import KeywordsPanel
from .panel_rating import RatingPanel
from .panel_transfer import TransferPanel
from .panes import PanelSwitcher, SidePane, make_shrinkable
from .prefs import PreferencesDialog
from .viewer import PhotoViewer
from .widgets import button, confirm, hbox, mnemonic_label, set_margins, show_message, vbox

DIGITS = {}
for _n in range(10):
    DIGITS[getattr(Gdk, "KEY_%d" % _n)] = _n
    DIGITS[getattr(Gdk, "KEY_KP_%d" % _n)] = _n

SHORTCUTS = [
    ("0 to 5", "Set the star rating of the selected photos (0 = no rating)"),
    ("6, 7, 8, 9", "Set the label to Red, Yellow, Green or Blue (press again to remove)"),
    ("Ctrl+0 to Ctrl+9", "The same, using Adobe Bridge's keys"),
    ("Alt+Delete", "Mark the selected photos as Rejected"),
    ("Enter", "View the selected photo larger"),
    ("Left / Right", "Previous or next photo in the large view"),
    ("Escape", "Go back from the large view to the thumbnails"),
    ("+ / -  or mouse wheel", "Zoom in or out in the large view"),
    ("Z  or double-click", "Switch between Fit to Window and 100% in the large view"),
    ("Drag with the left button", "Move around a zoomed-in photo"),
    ("Ctrl+A", "Select all photos"),
    ("Ctrl+Shift+A", "Select no photos"),
    ("Ctrl+I", "Invert the selection"),
    ("Ctrl+O", "Open a folder"),
    ("Alt+Up", "Go up one folder"),
    ("F5", "Read the folder again"),
    ("Ctrl+K", "Go to the Keywords tab to type keywords"),
    ("Ctrl+Alt+1 to Ctrl+Alt+9", "Run the first nine copy or move presets"),
    ("Ctrl+Z", "Undo the last move"),
    ("Ctrl+E", "Go to the Export tab"),
    ("F11", "Full screen on or off"),
    ("Ctrl+N", "Open another window"),
    ("Ctrl+W", "Close this window"),
    ("Ctrl+Q", "Quit (close all windows)"),
    ("Menu key or Shift+F10", "Open the right-click menu for the selected photos"),
]


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app, settings):
        super().__init__(application=app, title=APP_NAME)
        self.settings = settings
        self.scheme = self._make_scheme()
        self.thumbcache = ThumbCache(shared=settings.get("shared_thumbnail_cache"))
        self.folder = None
        self.items = []
        self.criteria = FilterCriteria()
        self.writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lightbox-write")
        self._syncing = False
        self._data_timer = 0
        self._flash_timer = 0
        self._flash_text = None
        self._refilter_pending = False
        self._fullscreen = False
        self._maximized = False
        self._pending_writes = 0
        self.file_job = None          # "exporting" or "copying or moving" while running
        self.last_move = []           # (from, to) file pairs of the last move
        self.last_move_text = ""
        self._dng_mode = settings.get("dng_metadata_mode")
        key = settings.get("thumb_size")
        self.thumb_key = key if key in THUMB_PX else "medium"
        self.loader = FolderLoader(self._read_meta, self._make_thumb, self._on_meta_batch,
                                   self._on_thumb, self._on_progress)

        self.set_default_size(settings.get("window_width"), settings.get("window_height"))
        if settings.get("window_maximized"):
            self.maximize()

        root = vbox(0)
        self.add(root)
        root.pack_start(self._build_menubar(), False, False, 0)
        root.pack_start(self._build_toolbar(), False, False, 0)
        root.pack_start(self._build_pathbar(), False, False, 0)
        root.pack_start(Gtk.Separator(), False, False, 0)

        self.folders = FolderTree(show_hidden=settings.get("show_hidden_folders"))
        set_margins(self.folders, 6)
        self.folders.set_size_request(140, -1)
        self.folders.connect("folder-chosen", lambda w, p: self.open_folder(p, reveal=False))

        self.grid = ThumbnailGrid(self.scheme, self._on_selection_changed, self.open_viewer,
                                  self._on_visible_changed, self.show_photo_menu)
        self.grid.set_px(THUMB_PX[self.thumb_key])
        self.viewer = PhotoViewer(self.scheme, self.viewer_previous, self.viewer_next,
                                  self.close_viewer, self.show_photo_menu)
        self.stack = Gtk.Stack()
        self.stack.add_named(self.grid, "grid")
        self.stack.add_named(self._build_message_page(), "message")
        self.stack.add_named(self.viewer, "viewer")

        # Page buttons that wrap onto more rows as the panel narrows.
        self.tabs = PanelSwitcher()
        self.rating_panel = RatingPanel(self)
        self.keywords_panel = KeywordsPanel(self)
        self.filters_panel = FiltersPanel(self)
        self.transfer_panel = TransferPanel(self)
        self.export_panel = ExportPanel(self)
        self.details_panel = DetailsPanel(self)
        for panel, title in ((self.rating_panel, "Rating & Label"),
                             (self.keywords_panel, "Keywords"),
                             (self.filters_panel, "Filters"),
                             (self.transfer_panel, "Copy & Move"),
                             (self.export_panel, "Export"),
                             (self.details_panel, "Details")):
            self.tabs.append_page(panel, title)
            make_shrinkable(panel)            # the panel can be dragged narrow
        self.tabs.set_size_request(220, -1)
        self._rebuild_preset_menus()

        # Each side panel sits next to a thin strip whose triangle collapses it.
        self.folders_pane = SidePane(self.folders, "left", "Folders panel",
                                     self.set_show_folders)
        self.side_pane = SidePane(self.tabs, "right", "side panel", self.set_show_side)
        self.inner = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.inner.pack1(self.stack, True, False)
        self.inner.pack2(self.side_pane, False, False)
        self.outer = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.outer.pack1(self.folders_pane, False, False)
        self.outer.pack2(self.inner, True, False)
        self.outer.set_position(settings.get("folders_pane_width"))
        self._placing = False
        self.outer.connect("notify::position", self._on_outer_moved)
        self.inner.connect("notify::position", self._on_inner_moved)
        root.pack_start(self.outer, True, True, 0)
        root.pack_start(Gtk.Separator(), False, False, 0)
        root.pack_start(self._build_statusbar(), False, False, 0)

        self.connect("key-press-event", self._on_key)
        self.connect("delete-event", self._on_delete)
        self.connect("window-state-event", self._on_window_state)
        self.show_all()
        self.progress_bar.hide()
        self.toolbar.set_visible(settings.get("show_toolbar"))
        self.pathbar.set_visible(settings.get("show_addressbar"))
        self.folders_pane.set_expanded(settings.get("show_folders_panel"))
        self.side_pane.set_expanded(settings.get("show_side_panel"))
        GLib.idle_add(self._place_panes)
        self._show_center_message("No folder is open",
                                  "Choose a folder in the Folders list on the left, or choose "
                                  "File > Open Folder…")
        self._update_counts()

    # ================================================================ building
    def _make_scheme(self):
        return LabelScheme(self.settings.get("label_set"), self.settings.get("custom_label_names"))

    def _build_menubar(self):
        bar = Gtk.MenuBar()
        self.accel_group = Gtk.AccelGroup()
        self.add_accel_group(self.accel_group)

        def menu(title):
            top = Gtk.MenuItem.new_with_mnemonic(title)
            sub = Gtk.Menu()
            sub.set_accel_group(self.accel_group)
            top.set_submenu(sub)
            bar.append(top)
            return sub

        def item(sub, text, callback, accel=None, shown=None):
            mi = Gtk.MenuItem.new_with_mnemonic(text)
            mi.connect("activate", lambda *_: callback())
            if accel:
                k, mods = Gtk.accelerator_parse(accel)
                mi.add_accelerator("activate", self.accel_group, k, mods, Gtk.AccelFlags.VISIBLE)
            elif shown:
                k, mods = Gtk.accelerator_parse(shown)
                mi.get_child().set_accel(k, mods)
            sub.append(mi)
            return mi

        def submenu(sub, text):
            mi = Gtk.MenuItem.new_with_mnemonic(text)
            inner = Gtk.Menu()
            inner.set_accel_group(self.accel_group)
            mi.set_submenu(inner)
            sub.append(mi)
            return inner

        def check(sub, text, active, callback):
            mi = Gtk.CheckMenuItem.new_with_mnemonic(text)
            mi.set_active(active)
            mi.connect("toggled", lambda w: None if self._syncing else callback(w.get_active()))
            sub.append(mi)
            return mi

        m = menu("_File")
        item(m, "_New Window", self.new_window, "<Control>n")
        item(m, "_Open Folder…", self.choose_folder, "<Control>o")
        item(m, "_Up One Folder", self.go_up, "<Alt>Up")
        item(m, "_Refresh Folder", self.refresh, "F5")
        m.append(Gtk.SeparatorMenuItem())
        item(m, "_Export Selected Photos…", lambda: self.show_tab(self.export_panel),
             "<Control>e")
        self.export_preset_menu = submenu(m, "Export With _Preset")
        m.append(Gtk.SeparatorMenuItem())
        self.open_with_menu = submenu(m, "Open _With")
        m.append(Gtk.SeparatorMenuItem())
        item(m, "_Close Window", self.close, "<Control>w")
        item(m, "_Quit (Close All Windows)", self.quit_all, "<Control>q")

        m = menu("_Edit")
        item(m, "Select _All", self.select_all, shown="<Control>a")
        item(m, "Select _None", self.select_none, shown="<Control><Shift>a")
        item(m, "_Invert Selection", self.invert_selection, shown="<Control>i")
        m.append(Gtk.SeparatorMenuItem())
        self.undo_menu_item = item(m, "_Undo Last Move", self.undo_last_move,
                                   shown="<Control>z")
        self.undo_menu_item.set_sensitive(False)
        m.append(Gtk.SeparatorMenuItem())
        item(m, "_Preferences…", self.show_preferences)

        m = menu("_Photo")
        item(m, "_View Larger", self.view_selected, shown="Return")
        item(m, "_Back to Thumbnails", self.close_viewer, shown="Escape")
        zoom = submenu(m, "_Zoom (Large View)")
        item(zoom, "_Fit to Window", lambda: self.viewer.set_fit(True), shown="z")
        item(zoom, "_Actual Size (100%)", lambda: self.viewer.set_zoom(1.0))
        item(zoom, "Zoom _In", self.viewer_zoom_in, shown="plus")
        item(zoom, "Zoom _Out", self.viewer_zoom_out, shown="minus")
        m.append(Gtk.SeparatorMenuItem())
        self._fill_rating_menu(submenu(m, "Star _Rating"))
        self._fill_label_menu(submenu(m, "Color _Label"))
        m.append(Gtk.SeparatorMenuItem())
        item(m, "Add _Keywords…", self.focus_keywords, "<Control>k")
        m.append(Gtk.SeparatorMenuItem())
        self.transfer_menu = submenu(m, "Copy or _Move To")

        m = menu("_View")
        sizes = submenu(m, "_Thumbnail Size")
        self.size_menu_items = {}
        group = None
        for key, text, _ in THUMB_SIZES:
            mi = Gtk.RadioMenuItem.new_with_mnemonic_from_widget(group, "_" + text)
            group = group or mi
            mi.set_active(key == self.thumb_key)
            mi.connect("toggled", lambda w, k=key: self._menu_size(w, k))
            sizes.append(mi)
            self.size_menu_items[key] = mi
        sort = submenu(m, "_Sort By")
        self.sort_menu_items = {}
        group = None
        for key, text in SORT_KEYS:
            mi = Gtk.RadioMenuItem.new_with_mnemonic_from_widget(group, "_" + text)
            group = group or mi
            mi.set_active(key == self.settings.get("sort_key"))
            mi.connect("toggled", lambda w, k=key: self._menu_sort(w, k))
            sort.append(mi)
            self.sort_menu_items[key] = mi
        sort.append(Gtk.SeparatorMenuItem())
        self.reverse_menu_item = check(sort, "_Reverse Order", self.settings.get("sort_reverse"),
                                       self.set_reverse)
        self.subfolders_menu_item = check(m, "Include Photos in _Subfolders",
                                          self.settings.get("include_subfolders"),
                                          self.set_include_subfolders)
        m.append(Gtk.SeparatorMenuItem())
        self.toolbar_menu_item = check(m, "Show T_oolbar (first row of buttons)",
                                       self.settings.get("show_toolbar"), self.set_show_toolbar)
        self.addressbar_menu_item = check(m, "Show _Address Bar (Folder box)",
                                          self.settings.get("show_addressbar"),
                                          self.set_show_addressbar)
        self.folders_menu_item = check(m, "Show _Folders Panel",
                                       self.settings.get("show_folders_panel"),
                                       self.set_show_folders)
        self.side_menu_item = check(m, "Show Side _Panel (Rating, Keywords, Filters, Export…)",
                                    self.settings.get("show_side_panel"), self.set_show_side)
        m.append(Gtk.SeparatorMenuItem())
        item(m, "F_ull Screen", self.toggle_fullscreen, "F11")

        m = menu("_Help")
        item(m, "_Keyboard Shortcuts", self.show_shortcuts, "F1")
        item(m, "_About Lightbox Photo Viewer", self.show_about)
        return bar

    def _build_toolbar(self):
        flow = Gtk.FlowBox()
        self.toolbar = flow
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_homogeneous(False)
        flow.set_max_children_per_line(30)
        flow.set_column_spacing(4)
        flow.set_row_spacing(4)
        set_margins(flow, 4)

        def add(widget):
            child = Gtk.FlowBoxChild()
            child.set_can_focus(False)
            child.add(widget)
            flow.add(child)

        add(button("_Open Folder…", self.choose_folder, "Choose a folder to show (Ctrl+O)"))
        add(button("_Up One Folder", self.go_up,
                   "Show the folder that contains this one (Alt+Up)"))
        add(button("_Refresh", self.refresh, "Read this folder again (F5)"))
        add(button("Select _All", self.select_all, "Select every photo shown (Ctrl+A)"))
        add(button("Select _None", self.select_none, "Select no photos (Ctrl+Shift+A)"))
        # Becomes "Back to Thumbnails" while a photo is shown large.
        self.view_button = button("_View Larger", self.toggle_large_view,
                                  "Show the selected photo large (Enter)")
        add(self.view_button)

        self.size_combo = Gtk.ComboBoxText()
        for key, text, _ in THUMB_SIZES:
            self.size_combo.append(key, text)
        self.size_combo.set_active_id(self.thumb_key)
        self.size_combo.connect("changed", lambda c: None if self._syncing else
                                self.set_thumb_size(c.get_active_id()))
        box = hbox(4)
        box.pack_start(mnemonic_label("Thumbnail si_ze:", self.size_combo), False, False, 0)
        box.pack_start(self.size_combo, False, False, 0)
        add(box)

        self.sort_combo = Gtk.ComboBoxText()
        for key, text in SORT_KEYS:
            self.sort_combo.append(key, text)
        self.sort_combo.set_active_id(self.settings.get("sort_key"))
        self.sort_combo.connect("changed", lambda c: None if self._syncing else
                                self.set_sort(c.get_active_id()))
        self.reverse_check = Gtk.CheckButton.new_with_mnemonic("Re_verse order")
        self.reverse_check.set_active(self.settings.get("sort_reverse"))
        self.reverse_check.connect("toggled", lambda c: None if self._syncing else
                                   self.set_reverse(c.get_active()))
        box = hbox(4)
        box.pack_start(mnemonic_label("_Sort by:", self.sort_combo), False, False, 0)
        box.pack_start(self.sort_combo, False, False, 0)
        box.pack_start(self.reverse_check, False, False, 0)
        add(box)
        return flow

    def _build_pathbar(self):
        bar = hbox(6)
        self.pathbar = bar
        set_margins(bar, 4)
        bar.set_margin_start(8)
        self.path_entry = Gtk.Entry()
        self.path_entry.connect("activate", lambda e: self.open_folder(e.get_text()))
        bar.pack_start(mnemonic_label("_Folder:", self.path_entry), False, False, 0)
        bar.pack_start(self.path_entry, True, True, 0)
        bar.pack_start(button("_Go", lambda: self.open_folder(self.path_entry.get_text()),
                              "Show the folder typed in the box"), False, False, 0)
        self.subfolders_check = Gtk.CheckButton.new_with_mnemonic(
            "Include photos in su_bfolders")
        self.subfolders_check.set_active(self.settings.get("include_subfolders"))
        self.subfolders_check.connect("toggled", lambda c: None if self._syncing else
                                      self.set_include_subfolders(c.get_active()))
        bar.pack_start(self.subfolders_check, False, False, 0)
        return bar

    def _build_message_page(self):
        box = vbox(12)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        self.msg_title = Gtk.Label()
        self.msg_body = Gtk.Label()
        self.msg_body.set_line_wrap(True)
        self.msg_body.set_max_width_chars(60)
        self.msg_body.set_justify(Gtk.Justification.CENTER)
        self.msg_button = button("_Clear All Filters", lambda: self.filters_panel.clear())
        self.msg_button.set_halign(Gtk.Align.CENTER)
        self.msg_button.set_no_show_all(True)
        box.pack_start(self.msg_title, False, False, 0)
        box.pack_start(self.msg_body, False, False, 0)
        box.pack_start(self.msg_button, False, False, 0)
        return box

    def _build_statusbar(self):
        bar = hbox(8)
        set_margins(bar, 4)
        bar.set_margin_start(8)
        self.status_label = Gtk.Label(xalign=0)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.progress_label = Gtk.Label(xalign=1)
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_size_request(160, -1)
        self.progress_bar.set_valign(Gtk.Align.CENTER)
        bar.pack_start(self.status_label, True, True, 0)
        bar.pack_start(self.progress_label, False, False, 0)
        bar.pack_start(self.progress_bar, False, False, 0)
        return bar

    # ================================================================ panes
    def _place_panes(self):
        """Put both dividers where the panels' saved widths (or collapsed strips) need them."""
        self._placing = True
        try:
            if self.folders_pane.expanded:
                self.outer.set_position(self.settings.get("folders_pane_width"))
            else:
                self.outer.set_position(0)          # shrinks to the strip
            width = self.inner.get_allocated_width()
            if self.side_pane.expanded:
                if width > 300:
                    self.inner.set_position(max(150, width - self.settings.get("side_pane_width")))
            else:
                self.inner.set_position(max(0, width))  # grows to leave only the strip
        finally:
            GLib.idle_add(self._done_placing)
        return False

    def _done_placing(self):
        self._placing = False
        return False

    def _on_outer_moved(self, *args):
        # Dragging a collapsed Folders panel's divider open expands it.
        if self._placing or self.folders_pane.expanded:
            return
        if self.outer.get_position() > self.folders_pane.strip_width() + 40:
            self.settings.set("folders_pane_width", self.outer.get_position())
            self.set_show_folders(True)

    def _on_inner_moved(self, *args):
        if self._placing or self.side_pane.expanded:
            return
        side = self.inner.get_allocated_width() - self.inner.get_position()
        if side > self.side_pane.strip_width() + 40:
            self.settings.set("side_pane_width", side)
            self.set_show_side(True)

    def _remember_pane_widths(self):
        if self.folders_pane.expanded and self.outer.get_position() > 60:
            self.settings.set("folders_pane_width", self.outer.get_position())
        if self.side_pane.expanded:
            side = self.inner.get_allocated_width() - self.inner.get_position()
            if side > 120:
                self.settings.set("side_pane_width", side)

    def set_show_folders(self, on):
        if on == self.folders_pane.expanded:
            self._sync_controls()
            return
        if not on:
            self._remember_pane_widths()
        self.folders_pane.set_expanded(on)
        self.settings.set("show_folders_panel", on)
        self._sync_controls()
        GLib.idle_add(self._place_panes)

    def set_show_side(self, on):
        if on == self.side_pane.expanded:
            self._sync_controls()
            return
        if not on:
            self._remember_pane_widths()
        self.side_pane.set_expanded(on)
        self.settings.set("show_side_panel", on)
        self._sync_controls()
        GLib.idle_add(self._place_panes)

    def set_show_toolbar(self, on):
        self.toolbar.set_visible(on)
        self.settings.set("show_toolbar", on)
        self._sync_controls()

    def set_show_addressbar(self, on):
        self.pathbar.set_visible(on)
        self.settings.set("show_addressbar", on)
        self._sync_controls()

    # ================================================================ folders
    def open_initial(self, path=None):
        candidates = [path, self.settings.get("last_folder"),
                      GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES),
                      GLib.get_home_dir()]
        for candidate in candidates:
            if candidate and os.path.isdir(candidate):
                self.open_folder(candidate)
                return

    def open_folder(self, path, reveal=True, select_path=None, reuse=False):
        """Show a folder. With reuse, photos already loaded and unchanged keep
        their information and thumbnails (used after copy, move and undo)."""
        path = os.path.abspath(os.path.expanduser((path or "").strip()))
        if os.path.isfile(path):  # a photo's path: open its folder and select it
            select_path = select_path or path
            path = os.path.dirname(path)
        if not os.path.isdir(path):
            show_message(self, "That folder doesn't exist.", path)
            return
        self._leave_viewer()
        self.folder = path
        self.path_entry.set_text(path)
        self.set_title("%s — %s" % (os.path.basename(path) or path, APP_NAME))
        self.settings.set("last_folder", path)
        if reveal:
            self.folders.reveal(path)
        if not os.access(path, os.R_OK | os.X_OK):
            self.items = []
            self.loader.cancel()
            self.grid.set_items([])
            self._show_center_message("This folder can't be opened",
                                      "You don't have permission to read %s." % path)
            self._update_counts()
            return
        self._dng_mode = self.settings.get("dng_metadata_mode")
        known = {i.path: i for i in self.items} if reuse else {}
        items = []
        for found in scan_folder(path, recursive=self.settings.get("include_subfolders"),
                                 show_hidden=self.settings.get("show_hidden_folders")):
            old = known.get(found.path)
            same = old is not None and (old.mtime, old.size) == (found.mtime, found.size)
            items.append(old if same else found)
        self.items = items
        pending = [i for i in items if i.meta is None or (i.thumb is None and not i.thumb_failed)]
        self.loader.start(pending, self.grid.px)
        self.refilter(keep_selection=False)
        if select_path:
            chosen = [i for i in self.grid.items if i.path == select_path]
            if chosen:
                self.grid.select_items(chosen)
        self._folder_data_changed()
        if pending:
            self.progress_label.set_text("Reading photo information…")
            self.progress_bar.set_fraction(0)
            self.progress_bar.show()
        else:
            self.progress_label.set_text("")
            self.progress_bar.hide()

    def refresh(self, full=True):
        """Read the folder again. full=False keeps unchanged photos as they are."""
        if self.folder:
            selected = [i.path for i in self.grid.selected_items()]
            self.open_folder(self.folder, reveal=False, reuse=not full)
            keep = set(selected)
            self.grid.select_items([i for i in self.grid.items if i.path in keep], scroll=False)

    def go_up(self):
        if self.folder:
            parent = os.path.dirname(self.folder.rstrip("/")) or "/"
            if parent != self.folder:
                self.open_folder(parent)

    def choose_folder(self):
        dialog = Gtk.FileChooserDialog(title="Open a Folder", transient_for=self,
                                       action=Gtk.FileChooserAction.SELECT_FOLDER)
        dialog.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, "_Open", Gtk.ResponseType.ACCEPT)
        if self.folder:
            dialog.set_current_folder(self.folder)
        if dialog.run() == Gtk.ResponseType.ACCEPT:
            chosen = dialog.get_filename()
            dialog.destroy()
            if chosen:
                self.open_folder(chosen)
            return
        dialog.destroy()

    # ================================================================ loading
    def _read_meta(self, item):
        return read_photo_meta(item.path, item.kind, self._dng_mode)

    def _make_thumb(self, item, meta, px):
        orientation = meta.orientation if meta else 1
        cache = self.thumbcache
        pixbuf = cache.load(item.path, item.mtime, px, orientation)
        if pixbuf is None:
            _, class_px = cache.size_class(px)
            pixbuf = load_pixbuf(item.path, item.kind, class_px, orientation)
            if pixbuf is None:
                return None
            cache.store(item.path, item.mtime, pixbuf, px, orientation)
        return fit_pixbuf(pixbuf, px)

    def _on_meta_batch(self, batch):
        selected = {id(i) for i in self.grid.selected_items()}
        touched_selection = False
        for item, meta, serial in batch:
            if item.serial != serial:
                continue  # a change was saved meanwhile; keep the newer data
            item.meta = meta
            self.grid.update_item(item)
            touched_selection |= id(item) in selected
        if touched_selection:
            self._refresh_selection_panels()
        self._folder_data_changed_soon()

    def _on_thumb(self, item, pixbuf):
        item.thumb = pixbuf
        item.thumb_failed = pixbuf is None
        self.grid.update_item(item)

    def _on_progress(self, meta_done, thumbs_done, total):
        if total == 0 or (meta_done >= total and thumbs_done >= total):
            self.progress_label.set_text("")
            self.progress_bar.hide()
            return
        self.progress_bar.show()
        if meta_done < total:
            self.progress_label.set_text("Reading photo information: %d of %d" % (meta_done, total))
            self.progress_bar.set_fraction(meta_done / float(total))
        else:
            self.progress_label.set_text("Making thumbnails: %d of %d" % (thumbs_done, total))
            self.progress_bar.set_fraction(thumbs_done / float(total))

    def _on_visible_changed(self, items):
        self.loader.prioritize(items)

    def _folder_data_changed_soon(self):
        if not self._data_timer:
            # Less often while a big folder is still loading.
            delay = 1000 if self.loader.busy() and len(self.items) > 500 else 300
            self._data_timer = GLib.timeout_add(delay, self._folder_data_changed)

    def _folder_data_changed(self):
        self._data_timer = 0
        self.keywords_panel.set_folder_items(self.items)
        self.filters_panel.set_folder_items(self.items)
        if self.criteria.is_active() or self.settings.get("sort_key") in ("date", "rating", "label"):
            self.refilter()
        return False

    # ================================================================ filtering
    def set_criteria(self, criteria):
        self.criteria = criteria
        self.refilter()

    def refilter(self, keep_selection=True):
        if self.stack.get_visible_child_name() == "viewer":
            self._refilter_pending = True
            self._update_counts()
            return
        if self.criteria.is_active():
            shown = [i for i in self.items if matches(i, self.criteria, self.scheme)]
        else:
            shown = list(self.items)
        shown = sort_items(shown, self.settings.get("sort_key"),
                           self.settings.get("sort_reverse"), self.scheme)
        if [id(i) for i in shown] != [id(i) for i in self.grid.items] or not keep_selection:
            self.grid.set_items(shown, keep_selection)
        self._update_center()
        self._update_counts()

    def _update_center(self):
        if self.stack.get_visible_child_name() == "viewer":
            return
        if self.folder is None:
            return
        if not self.items:
            body = "This folder has no JPG, DNG or RAW photos."
            if not self.settings.get("include_subfolders"):
                body += (" To see photos in the folders inside it, turn on "
                         "\"Include photos in subfolders\".")
            self._show_center_message("No photos here", body)
        elif not self.grid.items:
            self._show_center_message("No photos match the filters",
                                      "%d photos are hidden by the filters in the Filters tab."
                                      % len(self.items), show_clear=True)
        else:
            self.stack.set_visible_child_name("grid")

    def _show_center_message(self, title, body, show_clear=False):
        self.msg_title.set_markup("<big><b>%s</b></big>" % GLib.markup_escape_text(title))
        self.msg_body.set_text(body)
        self.msg_button.set_visible(show_clear)
        self.stack.set_visible_child_name("message")

    def _update_counts(self):
        shown, total = len(self.grid.items), len(self.items)
        self.filters_panel.set_counts(shown, total, self.criteria.is_active())
        if self._flash_text:
            return
        if self.folder is None:
            text = "No folder open"
        else:
            text = "Showing %d of %d photos" % (shown, total)
            selected = len(self.grid.selected_items())
            if selected:
                text += " · %d selected" % selected
            if self.criteria.is_active():
                text += " · Filters are on"
            if self._pending_writes:
                text += " · Saving changes…"
        self.status_label.set_text(text)
        self.view_button.set_sensitive(bool(self.grid.selected_items())
                                       or self.stack.get_visible_child_name() == "viewer")

    def flash_status(self, text, seconds=5):
        self._flash_text = text
        self.status_label.set_text(text)
        if self._flash_timer:
            GLib.source_remove(self._flash_timer)
        self._flash_timer = GLib.timeout_add_seconds(seconds, self._end_flash)

    def _end_flash(self):
        self._flash_timer = 0
        self._flash_text = None
        self._update_counts()
        return False

    # ================================================================ selection
    def _on_selection_changed(self, items):
        self._refresh_selection_panels(items)
        self._update_counts()

    def _refresh_selection_panels(self, items=None):
        if items is None:
            items = self.target_items()
        for panel in (self.rating_panel, self.keywords_panel, self.transfer_panel,
                      self.export_panel, self.details_panel):
            panel.set_selection(items)

    def target_items(self):
        if self.stack.get_visible_child_name() == "viewer" and self.viewer.item is not None:
            return [self.viewer.item]
        return self.grid.selected_items()

    def select_all(self):
        self._leave_viewer()
        self.grid.select_all()

    def select_none(self):
        self.grid.unselect_all()

    def invert_selection(self):
        self._leave_viewer()
        self.grid.invert_selection()

    # ================================================================ metadata
    def set_rating(self, rating):
        items = self.target_items()
        if not items:
            self.flash_status("Select one or more photos first, then set a rating.")
            return
        self._write(items, "rating set to %s" % rating_words(rating), rating=rating)

    def set_label(self, color):
        items = self.target_items()
        if not items:
            self.flash_status("Select one or more photos first, then set a label.")
            return
        text = self.scheme.write_name(color) if color else ""
        self._write(items, "label set to %s" % self.scheme.describe(text), label=text)

    def toggle_label(self, color):
        items = self.target_items()
        if items and all(i.meta and self.scheme.color_of(i.meta.label) == color for i in items):
            self.set_label(None)
        else:
            self.set_label(color)

    def change_keywords(self, add=(), remove=()):
        items = self.target_items()
        if not items:
            self.flash_status("Select one or more photos first, then change keywords.")
            return
        what = []
        if add:
            what.append("added " + ", ".join(add))
        if remove:
            what.append("removed " + ", ".join(remove))
        self._write(items, "keywords " + "; ".join(what), add_keywords=tuple(add),
                    remove_keywords=tuple(remove))

    def _write(self, items, summary, **changes):
        dng_mode = self.settings.get("dng_metadata_mode")
        for item in items:
            item.serial += 1
            if item.meta is not None:
                item.meta = _optimistic(item.meta, changes)
            self.grid.update_item(item)
        self._refresh_selection_panels()
        self.viewer.refresh_info()
        self._pending_writes += 1
        self._update_counts()

        def job():
            results = []
            for item in items:
                error = None
                try:
                    meta = write_photo_meta(item.path, item.kind, dng_mode, **changes)
                except MetadataWriteError as e:
                    error = str(e)
                    meta = read_photo_meta(item.path, item.kind, dng_mode)
                except Exception as e:
                    error = "Could not save changes to %s (%s)." % (item.name, e)
                    meta = read_photo_meta(item.path, item.kind, dng_mode)
                try:
                    mtime = os.stat(item.path).st_mtime
                except OSError:
                    mtime = None
                results.append((item, meta, error, mtime))
            GLib.idle_add(self._write_done, results, summary)

        self.writer.submit(job)

    def _write_done(self, results, summary):
        self._pending_writes -= 1
        errors = []
        saved = 0
        for item, meta, error, mtime in results:
            item.meta = meta
            if mtime is not None:
                item.mtime = mtime
            self.grid.update_item(item)
            if error:
                errors.append(error)
            else:
                saved += 1
        self._refresh_selection_panels()
        self.viewer.refresh_info()
        if saved:
            self.flash_status("Saved: %s on %d photo%s." % (summary, saved,
                                                            "" if saved == 1 else "s"))
        if errors:
            more = "" if len(errors) <= 8 else "\n…and %d more." % (len(errors) - 8)
            show_message(self, "Some changes could not be saved",
                         "\n".join(errors[:8]) + more)
        self._folder_data_changed_soon()
        self._update_counts()
        return False

    # ================================================================ presets, copy, move
    def _all_windows(self):
        app = self.get_application()
        windows = app.main_windows() if app is not None and hasattr(app, "main_windows") else []
        return windows or [self]

    def new_window(self):
        """Open another window, starting at this window's folder."""
        app = self.get_application()
        if app is not None and hasattr(app, "new_window"):
            app.new_window(self.folder)

    def quit_all(self):
        for window in self._all_windows():
            window.close()

    def presets_changed(self):
        # Presets are shared, so every open window gets the new buttons and menus.
        for window in self._all_windows():
            window.refresh_presets()

    def refresh_presets(self):
        self._rebuild_preset_menus()
        if hasattr(self, "transfer_panel"):
            self.transfer_panel.refresh_presets()
            self.export_panel.refresh_presets()

    # ----- menus shared by the menu bar and the right-click menu
    @staticmethod
    def _menu_item(menu, text, callback, shown=None, mnemonic=False):
        mi = (Gtk.MenuItem.new_with_mnemonic if mnemonic else Gtk.MenuItem.new_with_label)(text)
        mi.connect("activate", lambda *_: callback())
        if shown:
            key, mods = Gtk.accelerator_parse(shown)
            mi.get_child().set_accel(key, mods)   # shown only; the key itself is handled in _on_key
        menu.append(mi)
        return mi

    @staticmethod
    def _submenu(menu, text):
        mi = Gtk.MenuItem.new_with_mnemonic(text)
        inner = Gtk.Menu()
        mi.set_submenu(inner)
        menu.append(mi)
        return inner

    def _fill_rating_menu(self, menu):
        add = self._menu_item
        add(menu, "_No Rating", lambda: self.set_rating(0), "0", True)
        for n in range(1, 6):
            add(menu, "_%d Star%s" % (n, "" if n == 1 else "s"),
                lambda n=n: self.set_rating(n), str(n), True)
        menu.append(Gtk.SeparatorMenuItem())
        add(menu, "_Rejected", lambda: self.set_rating(-1), "<Alt>Delete", True)

    def _fill_label_menu(self, menu):
        add = self._menu_item
        add(menu, "_No Label", lambda: self.set_label(None), None, True)
        for i, color in enumerate(COLORS):
            add(menu, "_" + COLOR_WORDS[color], lambda c=color: self.set_label(c),
                str(6 + i) if i < 4 else None, True)

    def _fill_transfer_menu(self, menu):
        add = self._menu_item
        for index, preset in enumerate(load_transfer_presets(self.settings)):
            add(menu, preset.name, lambda i=index: self.run_transfer_preset(i),
                "<Control><Alt>%d" % (index + 1) if index < 9 else None)
        if menu.get_children():
            menu.append(Gtk.SeparatorMenuItem())
        add(menu, "Copy to Another Folder…", lambda: self.transfer_panel.run_other("copy"))
        add(menu, "Move to Another Folder…", lambda: self.transfer_panel.run_other("move"))
        menu.append(Gtk.SeparatorMenuItem())
        add(menu, "Change Copy and Move Presets…", lambda: self.show_tab(self.transfer_panel))

    def _fill_export_menu(self, menu):
        add = self._menu_item
        for index, preset in enumerate(load_export_presets(self.settings)):
            add(menu, preset.name, lambda i=index: self.run_export_preset(i))
        if menu.get_children():
            menu.append(Gtk.SeparatorMenuItem())
        add(menu, "Change Export Presets…", lambda: self.show_tab(self.export_panel))

    def _fill_open_with_menu(self, menu):
        add = self._menu_item
        for program in load_programs(self.settings):
            add(menu, program.name, lambda p=program: self.open_with(p))
        if not menu.get_children():
            none = Gtk.MenuItem.new_with_label("No programs yet")
            none.set_sensitive(False)
            menu.append(none)
        menu.append(Gtk.SeparatorMenuItem())
        add(menu, "Change Open With Programs…", self.show_open_with_preferences)

    def _rebuild_preset_menus(self):
        for menu, fill in ((self.transfer_menu, self._fill_transfer_menu),
                           (self.export_preset_menu, self._fill_export_menu),
                           (self.open_with_menu, self._fill_open_with_menu)):
            for child in menu.get_children():
                menu.remove(child)
            fill(menu)
            menu.show_all()

    def show_photo_menu(self, event=None, widget=None):
        """The right-click menu for the selected photos (or the one in the large view)."""
        items = self.target_items()
        if not items:
            return False
        in_viewer = self.stack.get_visible_child_name() == "viewer"
        add, sub = self._menu_item, self._submenu
        menu = Gtk.Menu()
        if in_viewer:
            add(menu, "_Back to Thumbnails", self.close_viewer, "Escape", True)
        else:
            add(menu, "_View Larger", self.view_selected, "Return", True)
        menu.append(Gtk.SeparatorMenuItem())
        self._fill_rating_menu(sub(menu, "Star _Rating"))
        self._fill_label_menu(sub(menu, "Color _Label"))
        add(menu, "Add _Keywords…", self.focus_keywords, "<Control>k", True)
        menu.append(Gtk.SeparatorMenuItem())
        self._fill_transfer_menu(sub(menu, "_Copy or Move To"))
        export = sub(menu, "_Export")
        add(export, "Export With the Export Tab's Settings…",
            lambda: self.show_tab(self.export_panel))
        export.append(Gtk.SeparatorMenuItem())
        self._fill_export_menu(export)
        self._fill_open_with_menu(sub(menu, "Open _With"))
        menu.show_all()
        widget = widget or (self.viewer.area if in_viewer else self.grid.view)
        menu.attach_to_widget(widget, None)
        self._photo_menu = menu            # keep it alive while it's shown
        if event is not None:
            menu.popup_at_pointer(event)
        else:                              # Menu key or Shift+F10
            menu.popup_at_widget(widget, Gdk.Gravity.CENTER, Gdk.Gravity.NORTH_WEST, None)
        return True

    def open_with(self, program):
        items = self.target_items()
        if not items:
            self.flash_status("Select one or more photos first, then choose Open With.")
            return
        if len(items) > 10 and not confirm(
                self, "Open %d photos in %s?" % (len(items), program.name),
                "Each photo may open in its own window or tab.", "_Open Them"):
            return
        try:
            openwith.open_with(program, [i.path for i in items])
        except openwith.OpenWithError as e:
            show_message(self, "The photos couldn't be opened", str(e))
            return
        self.flash_status("Opening %s in %s…" % (
            items[0].name if len(items) == 1 else "%d photos" % len(items), program.name))

    def show_open_with_preferences(self):
        PreferencesDialog(self, self.on_preferences_changed, start_page="open_with")

    def run_transfer_preset(self, index):
        presets = load_transfer_presets(self.settings)
        if index < len(presets):
            self.transfer_panel.run_preset(presets[index])
        else:
            self.flash_status("There is no copy or move preset number %d." % (index + 1))

    def run_export_preset(self, index):
        presets = load_export_presets(self.settings)
        if index < len(presets):
            self.export_panel.run_preset(presets[index])

    def begin_file_job(self, what):
        """Only one export or copy/move runs at a time."""
        if self.file_job:
            show_message(self, "Please wait", "Lightbox is still %s. Try again when it has "
                         "finished." % self.file_job, error=False)
            return False
        self.file_job = what
        return True

    def end_file_job(self):
        self.file_job = None

    def _is_shown_location(self, folder):
        if not self.folder or not folder:
            return False
        folder = os.path.abspath(folder)
        if folder == self.folder:
            return True
        return (self.settings.get("include_subfolders")
                and folder.startswith(self.folder.rstrip("/") + "/"))

    def transfer_done(self, results, action, folder, summary):
        moved = [r for r in results if r.ok and not r.skipped and r.action == "move"]
        if moved:
            self.last_move = [pair for r in moved for pair in r.pairs]
            self.last_move_text = "%d photo%s to %s" % (
                len(moved), "" if len(moved) == 1 else "s", short_path(folder))
            self.transfer_panel.set_undo(self.last_move_text)
            self.undo_menu_item.set_sensitive(True)
            gone = {r.source for r in moved}
            if self.viewer.item is not None and self.viewer.item.path in gone:
                self._leave_viewer()
            self.items = [i for i in self.items if i.path not in gone]
        if any(r.ok and not r.skipped and self._is_shown_location(os.path.dirname(r.dest))
               for r in results):
            self.refresh(full=False)    # new files arrived in the folder being shown
        elif moved:
            self.refilter()
            self._folder_data_changed()
        self.flash_status(summary + ".")

    def export_done(self, folder):
        if self._is_shown_location(folder):
            self.refresh(full=False)

    def undo_last_move(self):
        if not self.last_move:
            self.flash_status("There is no move to undo.")
            return
        if not self.begin_file_job("undoing the last move"):
            return
        pairs = self.last_move
        self.transfer_panel.set_undo(None)
        self.undo_menu_item.set_sensitive(False)

        def job():
            problems = undo_moves(pairs)
            GLib.idle_add(self._undo_done, pairs, problems)

        self.writer.submit(job)

    def _undo_done(self, pairs, problems):
        self.end_file_job()
        self.last_move = []
        self.last_move_text = ""
        self.refresh(full=False)
        if problems:
            show_message(self, "Some files could not be moved back",
                         "\n".join(problems[:10]))
        else:
            self.flash_status("Undone: the last move was put back.")
        return False

    # ================================================================ large view
    def view_selected(self):
        if self.stack.get_visible_child_name() == "viewer":
            return
        item = self.grid.cursor_item()
        selected = self.grid.selected_items()
        if item is None or (selected and item not in selected):
            item = selected[0] if selected else None
        if item is not None:
            self.open_viewer(item)

    def _index_of(self, item):
        for index, candidate in enumerate(self.grid.items):
            if candidate is item:
                return index
        return -1

    def open_viewer(self, item):
        index = self._index_of(item)
        if index < 0:
            return
        self.grid.select_items([item], scroll=False)
        self.stack.set_visible_child_name("viewer")
        self.viewer.show_item(item, index, len(self.grid.items))
        self.viewer.area.grab_focus()
        self._update_view_button()
        self._refresh_selection_panels([item])
        self._update_counts()

    def toggle_large_view(self):
        if self.stack.get_visible_child_name() == "viewer":
            self.close_viewer()
        else:
            self.view_selected()

    def _update_view_button(self):
        if self.stack.get_visible_child_name() == "viewer":
            self.view_button.set_label("_Back to Thumbnails")
            self.view_button.set_tooltip_text("Return to the thumbnails (Escape)")
        else:
            self.view_button.set_label("_View Larger")
            self.view_button.set_tooltip_text("Show the selected photo large (Enter)")

    def viewer_zoom_in(self):
        if self.stack.get_visible_child_name() == "viewer":
            self.viewer.zoom_in()

    def viewer_zoom_out(self):
        if self.stack.get_visible_child_name() == "viewer":
            self.viewer.zoom_out()

    def _viewer_step(self, step):
        if self.stack.get_visible_child_name() != "viewer" or self.viewer.item is None:
            return
        index = self._index_of(self.viewer.item) + step
        if 0 <= index < len(self.grid.items):
            item = self.grid.items[index]
            self.grid.select_items([item], scroll=False)
            self.viewer.show_item(item, index, len(self.grid.items), keep_zoom=True)
            self._refresh_selection_panels([item])

    def viewer_next(self):
        self._viewer_step(1)

    def viewer_previous(self):
        self._viewer_step(-1)

    def _leave_viewer(self):
        if self.stack.get_visible_child_name() == "viewer":
            item = self.viewer.item
            self.viewer.clear()
            self.stack.set_visible_child_name("grid")
            self._update_view_button()
            return item
        return None

    def close_viewer(self):
        item = self._leave_viewer()
        if self._refilter_pending:
            self._refilter_pending = False
            self.refilter()
        else:
            self._update_center()
        if item is not None and self._index_of(item) >= 0:
            self.grid.select_items([item])
        self.grid.view.grab_focus()
        self._update_counts()

    # ================================================================ view options
    def set_thumb_size(self, key):
        if key not in THUMB_PX or key == self.thumb_key:
            return
        self.thumb_key = key
        self.settings.set("thumb_size", key)
        self._sync_controls()
        for item in self.items:
            item.thumb = None
            item.thumb_failed = False
        self.grid.set_px(THUMB_PX[key])
        visible = self.grid.visible_items()
        order = visible + self.grid.items + self.items
        seen = set()
        queue = []
        for item in order:  # visible first, then shown, then filtered-out photos
            if id(item) not in seen:
                seen.add(id(item))
                queue.append(item)
        self.loader.requeue_thumbs(queue, THUMB_PX[key])

    def _menu_size(self, widget, key):
        if widget.get_active() and not self._syncing:
            self.set_thumb_size(key)

    def set_sort(self, key):
        if key and key != self.settings.get("sort_key"):
            self.settings.set("sort_key", key)
            self._sync_controls()
            self.refilter()

    def _menu_sort(self, widget, key):
        if widget.get_active() and not self._syncing:
            self.set_sort(key)

    def set_reverse(self, on):
        if on != self.settings.get("sort_reverse"):
            self.settings.set("sort_reverse", on)
            self._sync_controls()
            self.refilter()

    def set_include_subfolders(self, on):
        if on != self.settings.get("include_subfolders"):
            self.settings.set("include_subfolders", on)
            self._sync_controls()
            if self.folder:
                self.open_folder(self.folder, reveal=False)

    def _sync_controls(self):
        self._syncing = True
        try:
            self.size_combo.set_active_id(self.thumb_key)
            self.size_menu_items[self.thumb_key].set_active(True)
            self.sort_combo.set_active_id(self.settings.get("sort_key"))
            self.sort_menu_items[self.settings.get("sort_key")].set_active(True)
            self.reverse_check.set_active(self.settings.get("sort_reverse"))
            self.reverse_menu_item.set_active(self.settings.get("sort_reverse"))
            self.subfolders_check.set_active(self.settings.get("include_subfolders"))
            self.subfolders_menu_item.set_active(self.settings.get("include_subfolders"))
            self.folders_menu_item.set_active(self.folders_pane.expanded)
            self.side_menu_item.set_active(self.side_pane.expanded)
            self.toolbar_menu_item.set_active(self.toolbar.get_visible())
            self.addressbar_menu_item.set_active(self.pathbar.get_visible())
        finally:
            self._syncing = False

    def show_tab(self, panel):
        if not self.side_pane.expanded:
            self.set_show_side(True)
            self._sync_controls()
        self.tabs.set_current_page(self.tabs.page_num(panel))

    def focus_keywords(self):
        self.show_tab(self.keywords_panel)
        self.keywords_panel.entry.grab_focus()

    def toggle_fullscreen(self):
        if self._fullscreen:
            self.unfullscreen()
        else:
            self.fullscreen()

    def _on_window_state(self, widget, event):
        state = event.new_window_state
        self._fullscreen = bool(state & Gdk.WindowState.FULLSCREEN)
        self._maximized = bool(state & Gdk.WindowState.MAXIMIZED)
        return False

    # ================================================================ dialogs
    def show_preferences(self):
        PreferencesDialog(self, self.on_preferences_changed)

    def on_preferences_changed(self, changed):
        # Preferences are shared, so every open window follows them.
        for window in self._all_windows():
            window.apply_preferences(changed)

    def apply_preferences(self, changed):
        if "open_with" in changed:
            self._rebuild_preset_menus()
        if "labels" in changed:
            self.scheme = self._make_scheme()
            self.grid.scheme = self.scheme
            self.viewer.scheme = self.scheme
            self.grid.refresh_all()
            self.rating_panel.refresh_label_names()
            self._refresh_selection_panels()
            self.refilter()
        if "shared_thumbnail_cache" in changed:
            self.thumbcache = ThumbCache(shared=self.settings.get("shared_thumbnail_cache"))
        if "show_hidden_folders" in changed:
            self.folders.set_show_hidden(self.settings.get("show_hidden_folders"))
        if changed & {"dng_metadata_mode", "show_hidden_folders"}:
            self.refresh()

    def show_shortcuts(self):
        dialog = Gtk.Dialog(title="Keyboard Shortcuts", transient_for=self, modal=True)
        dialog.add_button("_Close", Gtk.ResponseType.CLOSE)
        grid = Gtk.Grid(column_spacing=18, row_spacing=6)
        set_margins(grid, 14)
        for row, (keys, what) in enumerate(SHORTCUTS):
            key_label = Gtk.Label(xalign=0)
            key_label.set_markup("<b>%s</b>" % GLib.markup_escape_text(keys))
            grid.attach(key_label, 0, row, 1, 1)
            grid.attach(Gtk.Label(label=what, xalign=0), 1, row, 1, 1)
        dialog.get_content_area().pack_start(grid, True, True, 0)
        dialog.connect("response", lambda d, r: d.destroy())
        dialog.show_all()

    def show_about(self):
        show_message(self, "%s %s" % (APP_NAME, VERSION),
                     "Browse folders of JPG, DNG and RAW photos, and rate, label, keyword, "
                     "filter and export them. Ratings, labels and keywords are saved as XMP "
                     "data where Adobe Bridge and Lightroom Classic read them.", error=False)

    # ================================================================ keys
    def _on_key(self, widget, event):
        focus = self.get_focus()
        typing = isinstance(focus, (Gtk.Entry, Gtk.TextView))
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        ctrl = bool(mods & Gdk.ModifierType.CONTROL_MASK)
        alt = bool(mods & Gdk.ModifierType.MOD1_MASK)
        shift = bool(mods & Gdk.ModifierType.SHIFT_MASK)
        key = event.keyval
        in_viewer = self.stack.get_visible_child_name() == "viewer"

        if ctrl and alt and not shift and key in DIGITS and DIGITS[key] >= 1:
            self.run_transfer_preset(DIGITS[key] - 1)  # also while typing: not a text key
            return True
        if typing:
            return False
        if ctrl and not alt and not shift and key in (Gdk.KEY_z, Gdk.KEY_Z):
            self.undo_last_move()
            return True
        if key in DIGITS and not alt and not shift:
            n = DIGITS[key]
            if n <= 5:
                self.set_rating(n)
            else:
                self.toggle_label(COLORS[n - 6])
            return True
        if alt and key in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            self.set_rating(-1)
            return True
        if ctrl and not alt and key in (Gdk.KEY_a, Gdk.KEY_A):
            if shift:
                self.select_none()
            else:
                self.select_all()
            return True
        if ctrl and not alt and key in (Gdk.KEY_i, Gdk.KEY_I):
            self.invert_selection()
            return True
        if in_viewer and not ctrl and not alt:
            if key == Gdk.KEY_Escape:
                self.close_viewer()
                return True
            if key in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self.viewer.zoom_in()
                return True
            if key in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
                self.viewer.zoom_out()
                return True
            if key in (Gdk.KEY_z, Gdk.KEY_Z):
                self.viewer.toggle_zoom()
                return True
            if key in (Gdk.KEY_Right, Gdk.KEY_Page_Down, Gdk.KEY_space):
                self.viewer_next()
                return True
            if key in (Gdk.KEY_Left, Gdk.KEY_Page_Up, Gdk.KEY_BackSpace):
                self.viewer_previous()
                return True
            if key == Gdk.KEY_Home:
                self._viewer_step(-self._index_of(self.viewer.item))
                return True
            if key == Gdk.KEY_End:
                self._viewer_step(len(self.grid.items) - 1 - self._index_of(self.viewer.item))
                return True
        if not in_viewer and key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and focus is self.grid.view:
            self.view_selected()
            return True
        if key == Gdk.KEY_Escape and self._fullscreen:
            self.unfullscreen()
            return True
        return False

    # ================================================================ closing
    def _on_delete(self, *args):
        s = self.settings
        if not self._maximized and not self._fullscreen:
            width, height = self.get_size()
            s.set("window_width", width)
            s.set("window_height", height)
        s.set("window_maximized", self._maximized)
        self._remember_pane_widths()
        self.export_panel.save_settings()
        s.save()
        self.loader.cancel()
        self.writer.shutdown(wait=True)  # finish saving metadata before quitting
        return False


def _optimistic(meta, changes):
    """The metadata as it will be once the change is saved, shown right away."""
    update = {}
    if "rating" in changes:
        update["rating"] = changes["rating"]
    if "label" in changes:
        update["label"] = changes["label"]
    if changes.get("add_keywords") or changes.get("remove_keywords"):
        update["keywords"] = merge_keywords(meta.keywords, changes.get("add_keywords", ()),
                                            changes.get("remove_keywords", ()))
    return dataclasses.replace(meta, **update)
