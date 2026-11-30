"""Small widget helpers. Every control carries words; nothing is icon-only."""

from gi.repository import Gdk, GLib, Gtk


def heading(text):
    label = Gtk.Label(xalign=0)
    label.set_markup("<b>%s</b>" % GLib.markup_escape_text(text))
    return label


def note(text, max_chars=46):
    """Explanatory text in the theme's dimmed style."""
    label = Gtk.Label(label=text, xalign=0)
    label.set_line_wrap(True)
    label.set_max_width_chars(max_chars)
    label.get_style_context().add_class("dim-label")
    return label


def text_label(text="", wrap=True, selectable=False):
    label = Gtk.Label(label=text, xalign=0)
    label.set_line_wrap(wrap)
    label.set_selectable(selectable)
    return label


def button(text, callback=None, tooltip=None):
    b = Gtk.Button.new_with_mnemonic(text)
    if callback is not None:
        b.connect("clicked", lambda *_: callback())
    if tooltip:
        b.set_tooltip_text(tooltip)
    return b


def mnemonic_label(text, widget):
    label = Gtk.Label.new_with_mnemonic(text)
    label.set_xalign(0)
    label.set_mnemonic_widget(widget)
    return label


def vbox(spacing=6, margin=0):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    if margin:
        set_margins(box, margin)
    return box


def hbox(spacing=6):
    return Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing)


def set_margins(widget, margin):
    widget.set_margin_start(margin)
    widget.set_margin_end(margin)
    widget.set_margin_top(margin)
    widget.set_margin_bottom(margin)


def frame(title, child):
    f = Gtk.Frame()
    label = Gtk.Label()
    label.set_markup("<b>%s</b>" % GLib.markup_escape_text(title))
    f.set_label_widget(label)
    set_margins(child, 8)
    f.add(child)
    return f


def scrolled(child, hpolicy=Gtk.PolicyType.NEVER):
    sw = Gtk.ScrolledWindow()
    sw.set_policy(hpolicy, Gtk.PolicyType.AUTOMATIC)
    sw.add(child)
    return sw


class Swatch(Gtk.DrawingArea):
    """A small square of a label color, always shown next to the color's name."""

    def __init__(self, hex_color, size=14, description=""):
        super().__init__()
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.rgba = Gdk.RGBA()
        self.rgba.parse(hex_color)
        self.connect("draw", self._draw)
        if description:
            self.get_accessible().set_name(description)

    def _draw(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        Gdk.cairo_set_source_rgba(cr, self.rgba)
        cr.fill_preserve()
        cr.set_source_rgba(0, 0, 0, 0.45)
        cr.set_line_width(1)
        cr.stroke()
        return False


def swatch_button(text, hex_color, callback):
    b = Gtk.Button()
    box = hbox(6)
    if hex_color:
        box.pack_start(Swatch(hex_color), False, False, 0)
    label = Gtk.Label.new_with_mnemonic(text)
    label.set_xalign(0)
    box.pack_start(label, True, True, 0)
    b.add(box)
    b.connect("clicked", lambda *_: callback())
    b.label = label
    return b


def show_message(parent, title, detail="", error=True):
    dialog = Gtk.MessageDialog(
        transient_for=parent, modal=True,
        message_type=Gtk.MessageType.ERROR if error else Gtk.MessageType.INFO,
        buttons=Gtk.ButtonsType.CLOSE, text=title)
    if detail:
        dialog.format_secondary_text(detail)
    dialog.connect("response", lambda d, r: d.destroy())
    dialog.show_all()
    return dialog


def choose_folder(parent, title, current="", accept_text="_Use This Folder"):
    """Ask for a folder. Returns its path, or None when cancelled."""
    import os
    dialog = Gtk.FileChooserDialog(title=title, transient_for=parent,
                                   action=Gtk.FileChooserAction.SELECT_FOLDER)
    dialog.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, accept_text, Gtk.ResponseType.ACCEPT)
    current = os.path.expanduser(current or "")
    if os.path.isdir(current):
        dialog.set_current_folder(current)
    chosen = None
    if dialog.run() == Gtk.ResponseType.ACCEPT:
        chosen = dialog.get_filename()
    dialog.destroy()
    return chosen


def confirm(parent, title, detail, yes_text):
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True,
                               message_type=Gtk.MessageType.QUESTION,
                               buttons=Gtk.ButtonsType.NONE, text=title)
    if detail:
        dialog.format_secondary_text(detail)
    dialog.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, yes_text, Gtk.ResponseType.ACCEPT)
    answer = dialog.run() == Gtk.ResponseType.ACCEPT
    dialog.destroy()
    return answer


def set_suggested(button_widget, on):
    ctx = button_widget.get_style_context()
    if on:
        ctx.add_class("suggested-action")
    else:
        ctx.remove_class("suggested-action")
