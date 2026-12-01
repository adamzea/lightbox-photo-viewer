"""Side panes that collapse to a thin strip, and the right panel's page switcher."""

from gi.repository import Gdk, Gtk, Pango

STRIP_CSS = b"""
.lightbox-collapse-strip {
    padding: 0;
    margin: 0;
    min-width: 13px;
    border-radius: 0;
    border-top-width: 0;
    border-bottom-width: 0;
}
.lightbox-collapse-strip label {
    font-size: 9pt;
}
"""
_css_installed = False


def install_css():
    global _css_installed
    if _css_installed:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(STRIP_CSS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _css_installed = True


class SidePane(Gtk.Box):
    """A panel with a thin strip on its divider side.

    The strip's triangle points outward (toward the window edge) to collapse
    the panel, and inward to expand it again.
    """

    LEFT_ARROWS = ("◀", "▶")    # expanded: points left (out); collapsed: right (in)
    RIGHT_ARROWS = ("▶", "◀")   # expanded: points right (out); collapsed: left (in)

    def __init__(self, content, side, name, on_toggle):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        install_css()
        self.content = content
        self.side = side
        self.name = name
        self.expanded = True
        self.strip = Gtk.Button()
        self.strip.set_relief(Gtk.ReliefStyle.NONE)
        self.strip.set_can_focus(False)          # the View menu offers the same toggle
        self.strip.get_style_context().add_class("lightbox-collapse-strip")
        self.arrow = Gtk.Label()
        self.strip.add(self.arrow)
        self.strip.connect("clicked", lambda *_: on_toggle(not self.expanded))
        if side == "left":
            self.pack_start(content, True, True, 0)
            self.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
            self.pack_start(self.strip, False, False, 0)
        else:
            self.pack_start(self.strip, False, False, 0)
            self.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
            self.pack_start(content, True, True, 0)
        self._update()

    def set_expanded(self, expanded):
        self.expanded = expanded
        self.content.set_visible(expanded)
        self._update()

    def _update(self):
        arrows = self.LEFT_ARROWS if self.side == "left" else self.RIGHT_ARROWS
        self.arrow.set_text(arrows[0] if self.expanded else arrows[1])
        text = ("Hide the %s" if self.expanded else "Show the %s") % self.name
        self.strip.set_tooltip_text(text)
        self.strip.get_accessible().set_name(text)

    def strip_width(self):
        return self.strip.get_allocated_width() + 2


class PanelSwitcher(Gtk.Box):
    """Word-labeled page buttons above the pages. The buttons wrap onto more
    rows as the panel gets narrower, so every name stays readable."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.flow = Gtk.FlowBox()
        self.flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow.set_homogeneous(True)
        self.flow.set_min_children_per_line(2)   # at most three rows of page buttons
        self.flow.set_max_children_per_line(6)
        self.flow.set_column_spacing(4)
        self.flow.set_row_spacing(4)
        for edge in ("start", "end", "top", "bottom"):
            getattr(self.flow, "set_margin_" + edge)(6)
        self.stack = Gtk.Stack()
        self.pack_start(self.flow, False, False, 0)
        self.pack_start(Gtk.Separator(), False, False, 0)
        self.pack_start(self.stack, True, True, 0)
        self.pages = []
        self.buttons = []

    def append_page(self, widget, title):
        group = self.buttons[0] if self.buttons else None
        b = Gtk.RadioButton.new_with_label_from_widget(group, title)
        b.set_mode(False)                    # looks like a button, labeled with words
        label = b.get_child()
        label.set_line_wrap(True)            # narrow panel: "Rating &" / "Label"
        label.set_justify(Gtk.Justification.CENTER)
        b.connect("toggled", self._on_toggled, widget)
        child = Gtk.FlowBoxChild()
        child.set_can_focus(False)
        child.add(b)
        self.flow.add(child)
        self.stack.add(widget)
        self.pages.append(widget)
        self.buttons.append(b)
        return len(self.pages) - 1

    def _on_toggled(self, b, widget):
        if b.get_active():
            self.stack.set_visible_child(widget)

    def page_num(self, widget):
        return self.pages.index(widget) if widget in self.pages else -1

    def set_current_page(self, index):
        if 0 <= index < len(self.pages):
            self.buttons[index].set_active(True)
            self.stack.set_visible_child(self.pages[index])

    def get_current_page(self):
        return self.page_num(self.stack.get_visible_child())


def make_shrinkable(widget):
    """Let a panel get narrow: long labels wrap, drop-downs shorten their text
    with "…", and text boxes stop asking for a wide minimum."""
    if isinstance(widget, Gtk.ComboBox):
        for cell in widget.get_cells():
            if isinstance(cell, Gtk.CellRendererText):
                cell.set_property("ellipsize", Pango.EllipsizeMode.END)
        return
    if isinstance(widget, Gtk.SpinButton):
        widget.set_width_chars(5)
        return
    if isinstance(widget, Gtk.Entry):
        if widget.get_width_chars() < 0:
            widget.set_width_chars(6)
        return
    if isinstance(widget, Gtk.Label):
        if widget.get_ellipsize() == Pango.EllipsizeMode.NONE and not widget.get_line_wrap():
            widget.set_line_wrap(True)
            widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        return
    if isinstance(widget, Gtk.Button) and isinstance(widget.get_child(), Gtk.Label):
        label = widget.get_child()
        if label.get_ellipsize() == Pango.EllipsizeMode.NONE:
            label.set_line_wrap(True)
            if not isinstance(widget, Gtk.CheckButton):
                label.set_justify(Gtk.Justification.CENTER)
        return
    if isinstance(widget, Gtk.Frame) and widget.get_label_widget() is not None:
        make_shrinkable(widget.get_label_widget())
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            make_shrinkable(child)
