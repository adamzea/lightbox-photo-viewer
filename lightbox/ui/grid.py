"""The thumbnail grid. Each photo shows its thumbnail, filename, rating in
stars and words, and its color label as a colored chip with the label's name."""

import cairo
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo

from ..labels import COLOR_HEX

THUMB_SIZES = (
    ("small", "Small", 128),
    ("medium", "Medium", 192),
    ("large", "Large", 256),
    ("xlarge", "Extra large", 384),
)
THUMB_PX = {key: px for key, _, px in THUMB_SIZES}

COL_PIXBUF, COL_MARKUP, COL_TOOLTIP = 0, 1, 2


def rating_words(rating):
    if rating == -1:
        return "Rejected"
    if rating <= 0:
        return "No rating"
    return "%d star%s" % (rating, "" if rating == 1 else "s")


def stars(rating):
    if rating <= 0:
        return ""
    return "★" * rating + "☆" * (5 - rating)


def rating_markup(rating):
    """Stars and words, e.g. "★★★☆☆  3 stars" (Pango markup)."""
    if rating > 0:
        return "%s  %s" % (stars(rating), rating_words(rating))
    if rating == -1:
        return "<b>Rejected</b>"
    return "<span alpha='60%'>No rating</span>"


def label_markup(label, scheme):
    """The label as a chip in its color with its name (Pango markup)."""
    color = scheme.color_of(label)
    if not color:
        return "<span alpha='60%'>No label</span>"
    bg, fg = COLOR_HEX[color]
    return "<span background='%s' foreground='%s'> %s </span>" % (
        bg, fg, GLib.markup_escape_text(scheme.describe(label)))


def item_markup(item, scheme):
    name = "<b>%s</b>" % GLib.markup_escape_text(item.name)
    meta = item.meta
    if meta is None:
        return "%s\n<span alpha='60%%'>Reading information…</span>\n " % name
    return "%s\n%s\n%s" % (name, rating_markup(meta.rating), label_markup(meta.label, scheme))


def item_tooltip(item, scheme):
    esc = GLib.markup_escape_text
    lines = [esc(item.path)]
    meta = item.meta
    if meta is not None:
        lines.append("Rating: %s" % rating_words(meta.rating))
        lines.append("Label: %s" % esc(scheme.describe(meta.label)))
        lines.append("Keywords: %s" % (esc(", ".join(meta.keywords)) or "none"))
        if meta.date_taken:
            lines.append("Taken: %s" % meta.date_taken.strftime("%Y-%m-%d %H:%M"))
        if meta.error:
            lines.append(esc(meta.error))
    return "\n".join(lines)


def text_tile(px, text):
    """A neutral square with words on it, used while loading or on failure."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, px, px)
    cr = cairo.Context(surface)
    cr.set_source_rgba(0.5, 0.5, 0.5, 0.18)
    cr.rectangle(4, 4, px - 8, px - 8)
    cr.fill()
    layout = PangoCairo.create_layout(cr)
    layout.set_width((px - 20) * Pango.SCALE)
    layout.set_alignment(Pango.Alignment.CENTER)
    layout.set_wrap(Pango.WrapMode.WORD)
    layout.set_font_description(Pango.FontDescription.from_string("Sans 10"))
    layout.set_text(text, -1)
    _, logical = layout.get_pixel_extents()
    cr.move_to(10, (px - logical.height) / 2.0)
    cr.set_source_rgba(0.45, 0.45, 0.45, 1.0)
    PangoCairo.show_layout(cr, layout)
    surface.flush()
    return Gdk.pixbuf_get_from_surface(surface, 0, 0, px, px)


class ThumbnailGrid(Gtk.ScrolledWindow):
    def __init__(self, scheme, on_selection_changed, on_activated, on_visible_changed,
                 on_context_menu=None):
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scheme = scheme
        self._on_selection_changed = on_selection_changed
        self._on_activated = on_activated
        self._on_visible_changed = on_visible_changed
        self._on_context_menu = on_context_menu
        self._visible_timer = 0
        self._quiet = False
        self.px = 192
        self.items = []
        self._iters = {}
        self._loading_tile = None
        self._failed_tile = None

        self.store = Gtk.ListStore(GdkPixbuf.Pixbuf, str, str)
        self.view = Gtk.IconView()
        self.view.set_model(self.store)
        self.view.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        self.view.set_tooltip_column(COL_TOOLTIP)
        self.view.set_item_padding(4)
        self.view.set_column_spacing(8)
        self.view.set_row_spacing(10)
        self.view.set_margin(10)
        self.view.get_accessible().set_name("Photos")

        self.pix_renderer = Gtk.CellRendererPixbuf()
        self.text_renderer = Gtk.CellRendererText(
            ellipsize=Pango.EllipsizeMode.MIDDLE, alignment=Pango.Alignment.CENTER,
            xalign=0.5, yalign=0.0)
        self.view.pack_start(self.pix_renderer, False)
        self.view.add_attribute(self.pix_renderer, "pixbuf", COL_PIXBUF)
        self.view.pack_start(self.text_renderer, False)
        self.view.add_attribute(self.text_renderer, "markup", COL_MARKUP)

        self.view.connect("selection-changed", self._selection_changed)
        self.view.connect("item-activated", self._item_activated)
        self.view.connect("button-press-event", self._on_button_press)
        self.view.connect("popup-menu", self._on_popup_menu)       # Menu key, Shift+F10
        self.get_vadjustment().connect("value-changed", lambda *_: self._visible_soon())
        self.view.connect("size-allocate", lambda *_: self._visible_soon())
        self.add(self.view)
        self.set_px(192)

    # ----- size
    def set_px(self, px):
        self.px = px
        self._loading_tile = text_tile(px, "Loading preview…")
        self._failed_tile = text_tile(px, "No preview available")
        self.pix_renderer.set_fixed_size(px + 4, px + 4)
        self.text_renderer.set_fixed_size(px + 4, -1)
        self.view.set_item_width(px + 8)
        for item in self.items:
            self.update_item(item)

    def _pixbuf_for(self, item):
        if item.thumb is not None:
            return item.thumb
        return self._failed_tile if item.thumb_failed else self._loading_tile

    # ----- content
    def set_items(self, items, keep_selection=True):
        selected = {id(i) for i in self.selected_items()} if keep_selection else set()
        cursor = self.cursor_item() if keep_selection else None
        scroll_value = self.get_vadjustment().get_value() if keep_selection else 0.0
        self._quiet = True
        self.view.set_model(None)
        self.store.clear()
        self.items = list(items)
        self._iters = {}
        for item in self.items:
            self._iters[id(item)] = self.store.append(
                [self._pixbuf_for(item), item_markup(item, self.scheme),
                 item_tooltip(item, self.scheme)])
        self.view.set_model(self.store)
        for item in self.items:
            if id(item) in selected:
                self.view.select_path(self.store.get_path(self._iters[id(item)]))
        if cursor is not None and id(cursor) in self._iters:
            self.view.set_cursor(self.store.get_path(self._iters[id(cursor)]), None, False)
        self._quiet = False
        # Keep the scroll position, so re-sorting while photos load doesn't jump.
        adjustment = self.get_vadjustment()
        GLib.idle_add(lambda: adjustment.set_value(
            min(scroll_value, adjustment.get_upper() - adjustment.get_page_size())) and False)
        self._selection_changed(self.view)
        self._visible_soon()

    def update_item(self, item):
        it = self._iters.get(id(item))
        if it is None:
            return
        self.store.set(it, [COL_PIXBUF, COL_MARKUP, COL_TOOLTIP],
                       [self._pixbuf_for(item), item_markup(item, self.scheme),
                        item_tooltip(item, self.scheme)])

    def refresh_all(self):
        for item in self.items:
            self.update_item(item)

    # ----- selection
    def _index(self, path):
        return path.get_indices()[0]

    def selected_items(self):
        paths = sorted(self.view.get_selected_items(), key=self._index)
        return [self.items[self._index(p)] for p in paths if self._index(p) < len(self.items)]

    def cursor_item(self):
        found = self.view.get_cursor()
        path = found[1] if isinstance(found, tuple) and len(found) == 3 else None
        if path is None:
            return None
        index = self._index(path)
        return self.items[index] if index < len(self.items) else None

    def select_items(self, items, scroll=True):
        self._quiet = True
        self.view.unselect_all()
        first = None
        for item in items:
            it = self._iters.get(id(item))
            if it is not None:
                path = self.store.get_path(it)
                self.view.select_path(path)
                first = first or path
        self._quiet = False
        if first is not None:
            self.view.set_cursor(first, None, False)
            if scroll:
                self.view.scroll_to_path(first, False, 0, 0)
        self._selection_changed(self.view)

    def select_all(self):
        self.view.select_all()

    def unselect_all(self):
        self.view.unselect_all()

    def invert_selection(self):
        selected = {id(i) for i in self.selected_items()}
        self.select_items([i for i in self.items if id(i) not in selected], scroll=False)

    def _selection_changed(self, view):
        if not self._quiet:
            self._on_selection_changed(self.selected_items())

    # ----- right-click menu
    def select_for_menu(self, x, y):
        """Right-click on a photo: select it, unless it's already part of the
        selection (then the whole selection stays). True if a photo is there."""
        path = self.view.get_path_at_pos(int(x), int(y))
        if path is None:
            return False
        if not self.view.path_is_selected(path):
            self.view.unselect_all()
            self.view.select_path(path)
        self.view.set_cursor(path, None, False)
        return True

    def _on_button_press(self, view, event):
        if (event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3
                and self._on_context_menu is not None):
            self.select_for_menu(event.x, event.y)
            if self.selected_items():
                self._on_context_menu(event, self.view)
            return True
        return False

    def _on_popup_menu(self, view):
        if self._on_context_menu is not None and self.selected_items():
            self._on_context_menu(None, self.view)
            return True
        return False

    def _item_activated(self, view, path):
        index = self._index(path)
        if index < len(self.items):
            self._on_activated(self.items[index])

    # ----- visible range, for loading visible thumbnails first
    def _visible_soon(self):
        if self._visible_timer:
            return
        self._visible_timer = GLib.timeout_add(120, self._report_visible)

    def _report_visible(self):
        self._visible_timer = 0
        self._on_visible_changed(self.visible_items())
        return False

    def visible_items(self):
        found = self.view.get_visible_range()
        if not found:
            return []
        if len(found) == 3:
            ok, start, end = found
            if not ok:
                return []
        else:
            start, end = found
        if start is None or end is None:
            return []
        first, last = self._index(start), self._index(end)
        return self.items[first:last + 1]
