"""The "Rating & Label" tab."""

from gi.repository import Gtk

from ..labels import COLOR_HEX, COLORS, LABEL_SETS
from .grid import rating_words
from .widgets import (button, frame, heading, note, scrolled, set_suggested, swatch_button,
                      text_label, vbox)


def uniform(values):
    values = set(values)
    return values.pop() if len(values) == 1 else None


class RatingPanel(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.items = []
        content = vbox(10, margin=12)
        content.pack_start(heading("Rating and label"), False, False, 0)
        self.applies = text_label()
        content.pack_start(self.applies, False, False, 0)
        self.current = text_label(selectable=True)
        content.pack_start(self.current, False, False, 0)

        grid = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        self.rating_buttons = {}
        choices = [(0, "_No rating")] + [(n, "_%d star%s" % (n, "" if n == 1 else "s"))
                                         for n in range(1, 6)] + [(-1, "_Rejected")]
        for index, (value, text) in enumerate(choices):
            b = button(text, lambda v=value: self.window.set_rating(v),
                       "Set the rating of the selected photos to: %s"
                       % rating_words(value))
            self.rating_buttons[value] = b
            grid.attach(b, index % 2, index // 2, 1, 1)
        content.pack_start(frame("Star rating", grid), False, False, 0)

        label_box = vbox(6)
        self.label_buttons = {}
        b = swatch_button("No _label", None, lambda: self.window.set_label(None))
        self.label_buttons[None] = b
        label_box.pack_start(b, False, False, 0)
        for color in COLORS:
            b = swatch_button("", COLOR_HEX[color][0],
                              lambda c=color: self.window.set_label(c))
            self.label_buttons[color] = b
            label_box.pack_start(b, False, False, 0)
        self.label_set_note = note("")
        label_box.pack_start(self.label_set_note, False, False, 0)
        content.pack_start(frame("Color label", label_box), False, False, 0)

        content.pack_start(note(
            "Keyboard: press 0 to 5 to set stars, and 6 Red, 7 Yellow, 8 Green, "
            "9 Blue. Pressing a label's key again removes that label. Alt+Delete "
            "marks photos as Rejected. Adobe Bridge's Ctrl+0 to Ctrl+9 work too."),
            False, False, 0)
        self.pack_start(scrolled(content), True, True, 0)
        self.refresh_label_names()
        self.set_selection([])

    def refresh_label_names(self):
        scheme = self.window.scheme
        for color in COLORS:
            self.label_buttons[color].label.set_text_with_mnemonic(
                scheme.button_text(color).replace("_", "__"))
        title = ("Custom names" if scheme.set_key == "custom"
                 else LABEL_SETS[scheme.set_key][0])
        self.label_set_note.set_text(
            "Label names written to files: %s (%s). Change this in Edit > Preferences."
            % (title, ", ".join(scheme.names())))

    def set_selection(self, items):
        self.items = items
        count = len(items)
        for b in list(self.rating_buttons.values()) + list(self.label_buttons.values()):
            b.set_sensitive(count > 0)
            set_suggested(b, False)
        if not count:
            self.applies.set_text("Select one or more photos to rate or label them.")
            self.current.set_text("")
            return
        self.applies.set_text("Changes apply to the %s." % (
            "selected photo" if count == 1 else "%d selected photos" % count))
        metas = [i.meta for i in items if i.meta is not None]
        if not metas:
            self.current.set_text("Reading photo information…")
            return
        scheme = self.window.scheme
        rating = uniform(m.rating for m in metas)
        color = uniform(scheme.color_of(m.label) for m in metas)
        same_label = uniform(m.label.casefold() for m in metas) is not None
        rating_text = rating_words(rating) if rating is not None else "mixed"
        if same_label:
            label_text = scheme.describe(metas[0].label)
        else:
            label_text = "mixed"
        self.current.set_text("Current rating: %s\nCurrent label: %s" % (rating_text, label_text))
        if rating is not None and rating in self.rating_buttons:
            set_suggested(self.rating_buttons[rating], True)
        if same_label and color in self.label_buttons:
            set_suggested(self.label_buttons[color], True)
