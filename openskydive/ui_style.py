"""Shared look for OpenSkydive's Qt surfaces (the pill and the app): monochrome, Inter.

Inter (SIL Open Font License, see assets/fonts/Inter-LICENSE.txt) ships with the package
so the UI looks the same on Linux, Windows and macOS.
"""
from __future__ import annotations

from pathlib import Path

FONT_FILE = Path(__file__).parent / "assets" / "fonts" / "InterVariable.ttf"
FALLBACKS = ["Inter", "SF Pro Text", "Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", "Noto Sans",
             "DejaVu Sans"]

# monochrome palette (dark surfaces = the pill, light surfaces = the app)
INK = "#0A0A0A"          # near-black
PAPER = "#FFFFFF"
GREY_50 = "#FAFAFA"
GREY_100 = "#F4F4F5"
GREY_200 = "#E4E4E7"     # hairlines on white
GREY_400 = "#A1A1AA"
GREY_500 = "#71717A"     # secondary text on white (4.8:1)
GREY_700 = "#3F3F46"
DANGER = "#FF453A"       # used only with text ("Esc cancels", "Delete"), on the dark pill
LINE = "#8A8A93"         # boundaries of controls (inputs, buttons, switch tracks): 3.4:1 on white (WCAG 1.4.11)
DANGER_TEXT = "#C4231B"  # destructive actions on light surfaces: 5.8:1 on white
INK_HOVER = "#262626"

# The app's themes. Names are roles: INK = strongest foreground, PAPER = background, GREY_500 = secondary
# text (≥4.5:1 on PAPER and GREY_50), LINE = control boundaries (≥3:1), GREY_200 = decorative hairlines.
THEMES = {
    "light": dict(INK=INK, PAPER=PAPER, GREY_50=GREY_50, GREY_100=GREY_100, GREY_200=GREY_200, GREY_400=GREY_400,
                  GREY_500=GREY_500, GREY_700=GREY_700, LINE=LINE, DANGER_TEXT=DANGER_TEXT, INK_HOVER=INK_HOVER),
    "dark": dict(INK="#F4F4F5", PAPER="#0B0B0C", GREY_50="#111113", GREY_100="#1C1C1F", GREY_200="#2A2A2E",
                 GREY_400="#63636B", GREY_500="#A1A1AA", GREY_700="#D4D4D8", LINE="#6E6E78", DANGER_TEXT="#FF7A70",
                 INK_HOVER="#D4D4D8"),
}

_family: str | None = None


def font_family() -> str:
    """Load the bundled Inter once and return the family to use."""
    global _family
    if _family:
        return _family
    from PySide6.QtGui import QFontDatabase
    fams = []
    if FONT_FILE.exists():
        fid = QFontDatabase.addApplicationFont(str(FONT_FILE))
        if fid >= 0:
            fams = QFontDatabase.applicationFontFamilies(fid)
    if not fams:
        installed = set(QFontDatabase.families())
        fams = [f for f in FALLBACKS if f in installed] or [""]
    _family = fams[0]
    return _family


def font(point_size: float, weight: int = 400):
    from PySide6.QtGui import QFont
    f = QFont(font_family())
    f.setPointSizeF(point_size)
    f.setWeight(QFont.Weight(weight))
    f.setHintingPreference(QFont.PreferNoHinting)
    return f
