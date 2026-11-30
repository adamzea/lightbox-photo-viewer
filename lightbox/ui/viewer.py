"""The large view of one photo, with word-labeled navigation buttons."""

import threading

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango

from ..previews import load_pixbuf
from .grid import rating_words
from .widgets import button, set_margins


class PhotoViewer(Gtk.Box):
    def __init__(self, scheme, on_back, on_previous, on_next):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.scheme = scheme
        self.item = None
        self.pixbuf = None
        self._scaled = None
        self._scaled_for = None
        self._token = 0
        self.fit = True

        bar = Gtk.FlowBox()  # wraps onto two lines in a narrow window
        bar.set_selection_mode(Gtk.SelectionMode.NONE)
        bar.set_max_children_per_line(10)
        bar.set_column_spacing(6)
        bar.set_row_spacing(6)
        set_margins(bar, 6)
        self.prev_button = button("_Previous Photo", on_previous, "Show the previous photo (Left arrow)")
        self.next_button = button("_Next Photo", on_next, "Show the next photo (Right arrow)")
        self.fit_button = Gtk.RadioButton.new_with_mnemonic(None, "_Fit to Window")
        self.actual_button = Gtk.RadioButton.new_with_mnemonic_from_widget(
            self.fit_button, "_Actual Size (100%)")
        for b in (self.fit_button, self.actual_button):
            b.set_mode(False)  # look like buttons, still labeled with words
        self.fit_button.connect("toggled", self._on_mode_toggled)
        for widget in (button("_Back to Thumbnails", on_back,
                              "Return to the thumbnail grid (Escape)"),
                       self.prev_button, self.next_button, self.fit_button, self.actual_button):
            child = Gtk.FlowBoxChild()
            child.set_can_focus(False)
            child.set_halign(Gtk.Align.START)
            child.add(widget)
            bar.add(child)
        self.pack_start(bar, False, False, 0)
        self.info = Gtk.Label(xalign=0)
        self.info.set_ellipsize(Pango.EllipsizeMode.END)
        self.info.set_margin_start(10)
        self.info.set_margin_end(10)
        self.info.set_margin_bottom(6)
        self.pack_start(self.info, False, False, 0)
        self.pack_start(Gtk.Separator(), False, False, 0)

        self.area = Gtk.DrawingArea()
        self.area.connect("draw", self._on_draw)
        self.area.get_accessible().set_name("Photo")
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.area.connect("button-press-event", self._on_click)
        self.on_back = on_back
        self.scroller = Gtk.ScrolledWindow()
        self.scroller.add(self.area)
        overlay = Gtk.Overlay()
        overlay.add(self.scroller)
        self.message = Gtk.Label()
        self.message.set_halign(Gtk.Align.CENTER)
        self.message.set_valign(Gtk.Align.CENTER)
        self.message.set_no_show_all(True)
        overlay.add_overlay(self.message)
        self.pack_start(overlay, True, True, 0)

    # ----- showing photos
    def show_item(self, item, index, total):
        self.item = item
        self.set_position(index, total)
        self._token += 1
        token = self._token
        self.pixbuf = None
        self._scaled = None
        self._show_message("Loading photo…")
        self.area.queue_draw()
        orientation = item.meta.orientation if item.meta else 1

        def work():
            pixbuf = load_pixbuf(item.path, item.kind, None, orientation)
            GLib.idle_add(self._loaded, token, pixbuf)

        threading.Thread(target=work, daemon=True).start()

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
        index, total = getattr(self, "_position", (0, 1))
        parts = ["Photo %d of %d" % (index + 1, total), item.name]
        if item.meta:
            parts.append(rating_words(item.meta.rating))
            parts.append(self.scheme.describe(item.meta.label))
        if self.pixbuf is not None:
            parts.append("%d × %d pixels shown" % (self.pixbuf.get_width(),
                                                  self.pixbuf.get_height()))
        self.info.set_text("   ·   ".join(parts))

    def _loaded(self, token, pixbuf):
        if token != self._token:
            return False
        self.pixbuf = pixbuf
        self._scaled = None
        if pixbuf is None:
            self._show_message("This photo can't be shown. It may be damaged, "
                               "or it has no preview image.")
        else:
            self.message.hide()
        self._apply_mode()
        self.refresh_info()
        return False

    def _show_message(self, text):
        self.message.set_text(text)
        self.message.show()

    def clear(self):
        self._token += 1
        self.item = None
        self.pixbuf = None
        self._scaled = None

    # ----- fit / actual size
    def _on_mode_toggled(self, button_widget):
        self.fit = self.fit_button.get_active()
        self._apply_mode()

    def set_fit(self, fit):
        (self.fit_button if fit else self.actual_button).set_active(True)

    def _apply_mode(self):
        if self.fit or self.pixbuf is None:
            self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)
            self.area.set_size_request(-1, -1)
        else:
            self.scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            self.area.set_size_request(self.pixbuf.get_width(), self.pixbuf.get_height())
        self.area.queue_draw()

    def _on_click(self, widget, event):
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            self.on_back()
        return False

    def _on_draw(self, widget, cr):
        if self.pixbuf is None:
            return False
        aw, ah = widget.get_allocated_width(), widget.get_allocated_height()
        pw, ph = self.pixbuf.get_width(), self.pixbuf.get_height()
        if self.fit:
            scale = min(aw / float(pw), ah / float(ph), 1.0)
            dw, dh = max(1, int(pw * scale)), max(1, int(ph * scale))
            if (dw, dh) == (pw, ph):
                shown = self.pixbuf
            else:
                if self._scaled_for != (dw, dh) or self._scaled is None:
                    self._scaled = self.pixbuf.scale_simple(dw, dh, GdkPixbuf.InterpType.BILINEAR)
                    self._scaled_for = (dw, dh)
                shown = self._scaled
        else:
            shown, dw, dh = self.pixbuf, pw, ph
        x = max(0, (aw - dw) // 2)
        y = max(0, (ah - dh) // 2)
        Gdk.cairo_set_source_pixbuf(cr, shown, x, y)
        cr.paint()
        return False
