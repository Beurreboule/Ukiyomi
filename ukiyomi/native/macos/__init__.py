"""macOS version of the names listed in ukiyomi/native/__init__.py (macOS 13 Ventura and later).

Coordinates: the rest of Ukiyomi works in "physical pixels", like Windows. On a Mac they are the pixels of the
screen's backing store: Quartz points times the screen's scale (2 on a Retina screen), so that the screen is
captured and read at full sharpness. Each screen is scaled from its own origin, as Qt does in
app.qt_screen_at_physical(); several screens with different scales may therefore overlap in this space.
"""
