"""Color labels.

Adobe programs store a label as plain text in xmp:Label, and the text differs
between programs: Lightroom writes "Red", while Adobe Bridge writes "Select" for
the same red label. A LabelScheme recognizes every known set when reading and
writes the names of the set the user picked.
"""

COLORS = ("red", "yellow", "green", "blue", "purple")

COLOR_WORDS = {
    "red": "Red",
    "yellow": "Yellow",
    "green": "Green",
    "blue": "Blue",
    "purple": "Purple",
    "other": "Other",
}

# (background, text) colors for label chips. These stay the same in light and
# dark themes so a label always looks like the same label.
COLOR_HEX = {
    "red": ("#c62828", "#ffffff"),
    "yellow": ("#f2c200", "#1a1a1a"),
    "green": ("#2e7d32", "#ffffff"),
    "blue": ("#1565c0", "#ffffff"),
    "purple": ("#6a1b9a", "#ffffff"),
    "other": ("#6d6d6d", "#ffffff"),
}

LABEL_SETS = {
    "lightroom": ("Lightroom default",
                  ("Red", "Yellow", "Green", "Blue", "Purple")),
    "bridge": ("Adobe Bridge default",
               ("Select", "Second", "Approved", "Review", "To Do")),
    "review": ("Lightroom Review Status",
               ("To Delete", "Color Correction Needed", "Good to Use",
                "Retouching Needed", "To Print")),
}

LABEL_SET_ORDER = ("lightroom", "bridge", "review", "custom")

# Keys used by filters: the five colors, "other" (unrecognized text) and
# "none" (no label).
ALL_LABEL_KEYS = frozenset(COLORS + ("other", "none"))


class LabelScheme:
    """Maps label text to colors and back, for one chosen set of names."""

    def __init__(self, set_key="lightroom", custom_names=None):
        if set_key not in LABEL_SETS and set_key != "custom":
            set_key = "lightroom"
        self.set_key = set_key
        given = list(custom_names or [])
        self.custom = tuple(
            given[i].strip() if i < len(given) and str(given[i]).strip()
            else COLOR_WORDS[color]
            for i, color in enumerate(COLORS)
        )
        self._lookup = {}
        # The active set goes first so it wins if two sets share a name.
        all_sets = [self.names()] + [names for _, names in LABEL_SETS.values()]
        all_sets.append(self.custom)
        for names in all_sets:
            for color, name in zip(COLORS, names):
                self._lookup.setdefault(name.strip().casefold(), color)

    def names(self):
        """The five names this scheme writes, in color order."""
        if self.set_key == "custom":
            return self.custom
        return LABEL_SETS[self.set_key][1]

    def write_name(self, color):
        """The text written to xmp:Label for a color key."""
        return self.names()[COLORS.index(color)]

    def color_of(self, text):
        """Color key for label text: a color, "other", or None when empty."""
        text = (text or "").strip()
        if not text:
            return None
        return self._lookup.get(text.casefold(), "other")

    def filter_key(self, text):
        """Like color_of, but "none" instead of None."""
        return self.color_of(text) or "none"

    def describe(self, text):
        """Words for a label, e.g. "Red", "Red (Select)" or "No label"."""
        color = self.color_of(text)
        if color is None:
            return "No label"
        text = text.strip()
        if color == "other":
            return "Other label: " + text
        word = COLOR_WORDS[color]
        if text.casefold() == word.casefold():
            return word
        return "%s (%s)" % (word, text)

    def button_text(self, color):
        """Words for a label button, showing the name that will be written."""
        return self.describe(self.write_name(color))
