"""The large view of one photo.

The photo's details (rating stars, colored label) are at the top. Previous,
the Zoom drop-down and Next are at the bottom. The mouse wheel zooms, and a
left-click drag pans."""

import threading

import cairo
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango

from ..previews import load_pixbuf
from .grid import label_markup, rating_markup
from .widgets import button, set_margins

ZOOM_LEVELS = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 8.0)
MAX_ZOOM = 16.0
WHEEL_STEP = 1.2


def zoom_percent(scale):
    return "%d%%" % round(scale * 100)


class PhotoViewer(Gtk.Box):
    def __init__(self, scheme, on_previous, on_next, on_close=None, on_context_menu=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.scheme = scheme
        self._on_context_menu = on_context_menu
        self.item = None
        self.image_size = None        # (width, height) of the full photo
        self.levels = []              # [(factor, cairo surface)], largest first
        self._token = 0
        self._position = (0, 1)
        self.fit = True               # follow the window size
        self.zoom = 1.0               # used when not fitting
        self.center = (0.0, 0.0)      # photo point shown at the middle of the view
        self._drag = None

        # Top: which photo this is, its rating as stars and its colored label,
        # shown the same way as under the thumbnails.
        self.info = Gtk.Label(xalign=0)
        self.info.set_line_wrap(True)            # a narrow view wraps instead of cutting off
        self.info.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        set_margins(self.info, 8)
        self.pack_start(self.info, False, False, 0)
        self.pack_start(Gtk.Separator(), False, False, 0)

        # Bottom: Previous in the left corner, Zoom and Close in the middle, Next in
        # the right corner.
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        set_margins(bar, 6)
        self.prev_button = button("_Previous", on_previous, "Show the previous photo (Left arrow)")
        self.next_button = button("_Next", on_next, "Show the next photo (Right arrow)")
        self.zoom_button = self._build_zoom_button()
        self.close_button = button("_Close", on_close or (lambda: None),
                                   "Close the large view and go back to the thumbnails (Escape)")
        middle = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        middle.pack_start(self.zoom_button, False, False, 0)
        middle.pack_start(self.close_button, False, False, 0)
        bar.pack_start(self.prev_button, False, False, 0)
        bar.set_center_widget(middle)
        bar.pack_end(self.next_button, False, False, 0)
        self.bottom_bar = bar

        self.area = Gtk.DrawingArea()
        self.area.set_can_focus(True)
        self.area.get_accessible().set_name("Photo")
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                             | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK
                             | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.area.connect("draw", self._on_draw)
        self.area.connect("button-press-event", self._on_press)
        self.area.connect("button-release-event", self._on_release)
        self.area.connect("motion-notify-event", self._on_motion)
        self.area.connect("scroll-event", self._on_scroll)
        self.area.connect("popup-menu", self._on_popup_menu)     # Menu key, Shift+F10
        self._resize_pending = False
        self.area.connect("size-allocate", self._on_size_allocate)
        overlay = Gtk.Overlay()
        overlay.add(self.area)
        self.message = Gtk.Label()
        self.message.set_halign(Gtk.Align.CENTER)
        self.message.set_valign(Gtk.Align.CENTER)
        self.message.set_no_show_all(True)
        overlay.add_overlay(self.message)
        self.pack_start(overlay, True, True, 0)
        self.pack_start(Gtk.Separator(), False, False, 0)
        self.pack_start(self.bottom_bar, False, False, 0)

    # ----- the Zoom drop-down
    def _build_zoom_button(self):
        menu = Gtk.Menu()

        def add(text, callback, shown=None):
            item = Gtk.MenuItem.new_with_label(text)
            item.connect("activate", lambda *_: callback())
            if shown:
                key, mods = Gtk.accelerator_parse(shown)
                item.get_child().set_accel(key, mods)
            menu.append(item)

        add("Fit to Window", lambda: self.set_fit(True), "z")
        menu.append(Gtk.SeparatorMenuItem())
        for level in ZOOM_LEVELS:
            text = zoom_percent(level) + (" (Actual Size)" if level == 1.0 else "")
            add(text, lambda lv=level: self.set_zoom(lv))
        menu.append(Gtk.SeparatorMenuItem())
        add("Zoom In", self.zoom_in, "plus")
        add("Zoom Out", self.zoom_out, "minus")
        menu.show_all()
        b = Gtk.MenuButton()
        b.set_popup(menu)
        self.zoom_label = Gtk.Label(label="Zoom: Fit to Window")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.pack_start(self.zoom_label, False, False, 0)
        box.pack_start(Gtk.Label(label="▾"), False, False, 0)   # small down triangle
        b.add(box)
        b.set_tooltip_text("Choose how large the photo is shown. The mouse wheel zooms too, "
                           "and dragging moves a zoomed photo.")
        return b

    # ----- showing photos
    def show_item(self, item, index, total, keep_zoom=False):
        """Show a photo. keep_zoom (used by Previous/Next) keeps the zoom level,
        handy for comparing focus across a burst; otherwise it fits the window."""
        self.item = item
        if not keep_zoom:
            self.fit = True
        self.set_position(index, total)
        self._token += 1
        token = self._token
        self.levels = []
        self.image_size = None
        self._drag = None
        self._show_message("Loading photo…")
        self.area.queue_draw()
        orientation = item.meta.orientation if item.meta else 1

        def work():
            pixbuf = load_pixbuf(item.path, item.kind, None, orientation)
            pyramid = []
            if pixbuf is not None:
                full_w = pixbuf.get_width()
                level = pixbuf
                while True:
                    pyramid.append((level.get_width() / float(full_w), level))
                    if max(level.get_width(), level.get_height()) <= 1200:
                        break
                    level = level.scale_simple(max(1, level.get_width() // 2),
                                               max(1, level.get_height() // 2),
                                               GdkPixbuf.InterpType.BILINEAR)
            GLib.idle_add(self._loaded, token, pixbuf, pyramid)

        threading.Thread(target=work, daemon=True).start()

    def _loaded(self, token, pixbuf, pyramid):
        if token != self._token:
            return False
        if pixbuf is None:
            self._show_message("This photo can't be shown. It may be damaged, "
                               "or it has no preview image.")
            self.refresh_info()
            return False
        self.image_size = (pixbuf.get_width(), pixbuf.get_height())
        self.levels = [(factor, Gdk.cairo_surface_create_from_pixbuf(pb, 1, None))
                       for factor, pb in pyramid]
        self.center = (self.image_size[0] / 2.0, self.image_size[1] / 2.0)
        self.message.hide()
        self._after_change()
        self.refresh_info()
        return False

    def set_position(self, index, total):
        self.prev_button.set_sensitive(index > 0)
        self.next_button.set_sensitive(index < total - 1)
        self._position = (index, total)
        self.refresh_info()

    def refresh_info(self):
        item = self.item
        if item is None:
            self.info.set_text("")
            return
        esc = GLib.markup_escape_text
        index, total = self._position
        parts = ["Photo %d of %d" % (index + 1, total), "<b>%s</b>" % esc(item.name)]
        if item.meta:
            parts.append(rating_markup(item.meta.rating))
            parts.append(label_markup(item.meta.label, self.scheme))
        if self.image_size:
            parts.append("%d × %d pixels" % self.image_size)
        self.info.set_markup("   ·   ".join(parts))

    def _show_message(self, text):
        self.message.set_text(text)
        self.message.show()

    def clear(self):
        self._token += 1
        self.item = None
        self.levels = []
        self.image_size = None
        self._drag = None

    # ----- zoom
    def fit_scale(self):
        if not self.image_size:
            return 1.0
        aw = max(1, self.area.get_allocated_width())
        ah = max(1, self.area.get_allocated_height())
        return min(aw / float(self.image_size[0]), ah / float(self.image_size[1]), 1.0)

    def scale(self):
        return self.fit_scale() if self.fit else self.zoom

    def set_fit(self, fit):
        """Fit to Window, or (fit=False) show the photo at 100%."""
        if fit:
            self.fit = True
            if self.image_size:
                self.center = (self.image_size[0] / 2.0, self.image_size[1] / 2.0)
            self._after_change()
        else:
            self.set_zoom(1.0)

    def set_zoom(self, scale, anchor=None):
        """Zoom to scale. anchor (view x, y) stays over the same photo point."""
        if not self.image_size:
            return
        low = self.fit_scale()
        scale = max(low, min(MAX_ZOOM, scale))
        if anchor is not None:
            old = self.scale()
            ax, ay = anchor
            vx, vy = self._view_center()
            px = self.center[0] + (ax - vx) / old
            py = self.center[1] + (ay - vy) / old
            self.center = (px - (ax - vx) / scale, py - (ay - vy) / scale)
        self.fit = abs(scale - low) < 1e-6
        self.zoom = scale
        self._after_change()

    def zoom_in(self, anchor=None):
        self.set_zoom(self.scale() * WHEEL_STEP, anchor)

    def zoom_out(self, anchor=None):
        self.set_zoom(self.scale() / WHEEL_STEP, anchor)

    def toggle_zoom(self, anchor=None):
        """Switch between Fit to Window and 100%."""
        if self.fit and self.fit_scale() < 1.0:
            self.set_zoom(1.0, anchor)
        else:
            self.set_fit(True)

    def _view_center(self):
        return (self.area.get_allocated_width() / 2.0, self.area.get_allocated_height() / 2.0)

    def _clamp(self):
        if not self.image_size:
            return
        s = self.scale()
        iw, ih = self.image_size
        aw, ah = self.area.get_allocated_width(), self.area.get_allocated_height()
        cx, cy = self.center
        cx = iw / 2.0 if iw * s <= aw else min(max(cx, aw / (2 * s)), iw - aw / (2 * s))
        cy = ih / 2.0 if ih * s <= ah else min(max(cy, ah / (2 * s)), ih - ah / (2 * s))
        self.center = (cx, cy)

    def pannable(self):
        if not self.image_size:
            return False
        s = self.scale()
        return (self.image_size[0] * s > self.area.get_allocated_width() + 0.5
                or self.image_size[1] * s > self.area.get_allocated_height() + 0.5)

    def _on_size_allocate(self, *args):
        # Update the zoom label later, so it can't feed back into this layout pass.
        if not self._resize_pending:
            self._resize_pending = True

            def later():
                self._resize_pending = False
                self._after_change()
                return False

            GLib.idle_add(later)

    def _after_change(self):
        self._clamp()
        if self.fit:
            text = "Zoom: Fit to Window (%s)" % zoom_percent(self.fit_scale())
        else:
            text = "Zoom: %s" % zoom_percent(self.zoom)
        self.zoom_label.set_text(text)
        self._set_cursor("grabbing" if self._drag else ("grab" if self.pannable() else None))
        self.area.queue_draw()

    def _set_cursor(self, name):
        window = self.area.get_window()
        if window is None:
            return
        cursor = Gdk.Cursor.new_from_name(window.get_display(), name) if name else None
        window.set_cursor(cursor)

    # ----- mouse
    def _on_popup_menu(self, widget):
        if self._on_context_menu is not None and self.item is not None:
            return bool(self._on_context_menu(None, self.area))
        return False

    def _on_press(self, widget, event):
        widget.grab_focus()
        if (event.button == 3 and event.type == Gdk.EventType.BUTTON_PRESS
                and self._on_context_menu is not None and self.item is not None):
            self._on_context_menu(event, self.area)
            return True
        if event.button != 1 or not self.image_size:
            return False
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            self._drag = None
            self.toggle_zoom((event.x, event.y))
            return True
        if event.type == Gdk.EventType.BUTTON_PRESS and self.pannable():
            self._drag = (event.x, event.y, self.center)
            self._set_cursor("grabbing")
            return True
        return False

    def _on_release(self, widget, event):
        if event.button == 1 and self._drag is not None:
            self._drag = None
            self._after_change()
        return False

    def _on_motion(self, widget, event):
        if self._drag is None:
            return False
        x0, y0, (cx, cy) = self._drag
        s = self.scale()
        self.center = (cx - (event.x - x0) / s, cy - (event.y - y0) / s)
        self._clamp()
        self.area.queue_draw()
        return True

    def _on_scroll(self, widget, event):
        if not self.image_size:
            return False
        anchor = (event.x, event.y)
        if event.direction == Gdk.ScrollDirection.UP:
            self.zoom_in(anchor)
        elif event.direction == Gdk.ScrollDirection.DOWN:
            self.zoom_out(anchor)
        elif event.direction == Gdk.ScrollDirection.SMOOTH:
            ok, dx, dy = event.get_scroll_deltas()
            if ok and dy:
                self.set_zoom(self.scale() * (WHEEL_STEP ** -dy), anchor)
        return True

    # ----- drawing
    def _on_draw(self, widget, cr):
        if not self.levels or not self.image_size:
            return False
        s = self.scale()
        # The smallest stored size that is still at least as large as shown.
        factor, surface = self.levels[0]
        for f, surf in self.levels:
            if f >= s:
                factor, surface = f, surf
        vx, vy = self._view_center()
        cx, cy = self.center
        cr.translate(vx - cx * s, vy - cy * s)
        cr.scale(s / factor, s / factor)
        cr.set_source_surface(surface, 0, 0)
        pattern = cr.get_source()
        pattern.set_filter(cairo.FILTER_GOOD if s / factor <= 1.0 else cairo.FILTER_FAST
                           if s >= 4.0 else cairo.FILTER_GOOD)
        cr.paint()
        return False
