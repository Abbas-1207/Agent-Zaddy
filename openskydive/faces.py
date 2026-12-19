"""The pill's face styles: pixel faces drawn from lit cells, and drawn faces made of smooth shapes.

Pure geometry, no Qt, so every style can be checked anywhere. overlay_qt.Hud._face paints the result.

Moods: neutral | happy | sad | surprised | curious | thinking | alert | listening (see overlay_qt.mood_for).
`look` is (dx, dy) in -1..1 towards the pointer; `talk` is the mouth opening 0..1 while speaking, else None.
"""
from __future__ import annotations

# id, label shown in Settings
STYLES = [
    ("classic", "Classic pixels"),
    ("led", "LED matrix"),
    ("bigeyes", "Big eyes"),
    ("dots", "Dot eyes"),
    ("visor", "Visor robot"),
    ("cat", "Cat"),
    ("soft", "Soft"),
    ("line", "Line art"),
    ("orb", "Orb"),
    ("eyes", "Eyes only"),
    ("halo", "Halo"),
    ("screen", "Screen"),
    ("bars", "Level bars"),
    ("text", "Text face"),
]
IDS = [s for s, _ in STYLES]
PIXEL = {"classic", "led", "bigeyes", "dots", "visor", "cat"}
DEFAULT = "classic"


def style_id(value) -> str:
    return value if value in IDS else DEFAULT


def _row(y, a, b):
    return [(x, y) for x in range(a, b + 1)]


def _open_level(talk):
    return 0 if talk is None else (1 if talk < 0.35 else 2 if talk < 0.7 else 3)


# ------------------------------------------------------------------------------------------ pixels
def pixel(style: str, mood: str, blink: bool, look=(0, 0), talk=None):
    """-> (w, h, lit cells, round, show unlit cells, glow)."""
    dx = int(look[0])
    o = _open_level(talk)
    m = "neutral" if o and mood not in ("happy",) else mood
    if style in ("classic", "led"):
        from .overlay_qt import face_cells          # the original face, unchanged
        cells = face_cells(mood, blink, (dx, 0), talk)
        return 11, 10, cells, style == "led", style == "led", style == "led"
    c: list[tuple[int, int]] = []
    if style == "bigeyes":
        w, h = 13, 10

        def eye(x, tall=False):
            x += dx
            if blink:
                c.extend(_row(4, x, x + 2))
            elif m == "alert":
                c.extend(_row(3, x, x + 2) + _row(4, x, x + 2))
            elif m == "happy":
                c.extend([(x, 4), (x + 1, 3), (x + 2, 4)])
            elif m == "sad":
                c.extend(_row(4, x, x + 2) + [(x + 2, 3) if x < 6 else (x, 3)])
            else:
                top = 1 if (m in ("surprised", "listening") or tall) else 2
                c.extend((x + i, y) for y in range(top, 5) for i in range(3) if not (y == top and i == 2))
        eye(2)
        eye(8, m == "curious")
        if o:
            c.extend([(4, 6), (8, 6)] + _row(7, 5, 7))
            for r in range(1, o):
                c.extend(_row(7 + r, 5, 7))
        elif m == "happy":
            c.extend([(4, 6), (8, 6)] + _row(7, 4, 8) + _row(8, 5, 7))
        elif m == "sad":
            c.extend(_row(7, 5, 7) + [(4, 8), (8, 8)])
        elif m == "surprised":
            c.extend([(6, 6), (5, 7), (7, 7), (6, 8)])
        elif m in ("thinking", "alert"):
            c.extend(_row(7, 5, 7))
        elif m == "curious":
            c.extend(_row(7, 5, 7) + [(8, 6)])
        else:
            c.extend([(4, 6), (8, 6)] + _row(7, 5, 7))
        return w, h, set(c), False, False, False
    if style == "dots":
        w, h = 9, 7

        def eye(x, tall=False):
            x += dx
            if blink or m == "alert":
                c.append((x, 2))
            elif m == "happy":
                c.extend([(x - 1, 2), (x, 1), (x + 1, 2)])
            elif m == "sad":
                c.extend([(x, 2), (x + 1, 1) if x < 4 else (x - 1, 1)])
            elif m in ("surprised", "listening") or tall:
                c.extend([(x, 0), (x, 1), (x, 2)])
            else:
                c.extend([(x, 1), (x, 2)])
        eye(2)
        eye(6, m == "curious")
        if o:
            c.extend(_row(4, 3, 5))
            for r in range(1, min(o, 3)):
                c.append((4, 4 + r))
        elif m == "happy":
            c.extend([(2, 4), (6, 4)] + _row(5, 3, 5))
        elif m == "sad":
            c.extend(_row(4, 3, 5) + [(2, 5), (6, 5)])
        elif m == "surprised":
            c.extend([(4, 4), (3, 5), (5, 5), (4, 6)])
        elif m in ("thinking", "alert"):
            c.extend(_row(5, 3, 5))
        elif m == "curious":
            c.extend(_row(5, 3, 4) + [(5, 4)])
        else:
            c.extend([(2, 4), (6, 4)] + _row(5, 3, 5))
        return w, h, set(c), False, False, False
    if style == "visor":
        w, h = 13, 8

        def eye(x, tall=False):
            x += dx
            if blink or m == "alert":
                c.extend(_row(3, x, x + 2))
            elif m == "happy":
                c.extend([(x, 3), (x + 1, 2), (x + 2, 3)])
            elif m == "sad":
                c.extend(_row(3, x, x + 2) + [(x + 2, 2) if x < 6 else (x, 2)])
            elif m in ("surprised", "listening") or tall:
                c.extend(_row(1, x, x + 2) + _row(2, x, x + 2) + _row(3, x, x + 2))
            else:
                c.extend(_row(2, x, x + 2) + _row(3, x, x + 2))
        eye(2)
        eye(8, m == "curious")
        if o:
            c.extend(_row(5, 4, 8))
            if o > 1:
                c.extend([(4, 6), (6, 6), (8, 6)])
            if o > 2:
                c.extend(_row(7, 4, 8))
        elif m == "happy":
            c.extend([(3, 5), (9, 5)] + _row(6, 4, 8))
        elif m == "sad":
            c.extend(_row(5, 4, 8) + [(3, 6), (9, 6)])
        elif m == "surprised":
            c.extend(_row(5, 5, 7) + [(5, 6), (7, 6)] + _row(7, 5, 7))
        elif m == "thinking":
            c.extend([(4, 6), (6, 6), (8, 6)])
        elif m == "curious":
            c.extend(_row(6, 4, 7) + [(8, 5)])
        else:
            c.extend(_row(6, 4, 8))
        return w, h, set(c), False, False, False
    # cat
    w, h = 11, 9

    def eye(x, tall=False):
        x += dx
        if blink or m == "alert":
            c.extend([(x, 4), (x + 1, 4)])
        elif m == "happy":
            c.extend([(x - 1, 4), (x, 3), (x + 1, 3), (x + 2, 4)])
        elif m == "sad":
            c.extend([(x, 4), (x + 1, 4), (x + 1, 3) if x < 5 else (x, 3)])
        elif m in ("surprised", "listening") or tall:
            c.extend(_row(2, x, x + 1) + _row(3, x, x + 1) + _row(4, x, x + 1))
        else:
            c.extend(_row(3, x, x + 1) + _row(4, x, x + 1))
    eye(2)
    eye(7, m == "curious")
    if o:
        c.extend([(3, 6), (4, 7), (5, 6), (6, 7), (7, 6)])
        for r in range(1, o):
            c.extend(_row(7 + r, 4, 6))
    elif m == "happy":
        c.extend([(2, 6), (3, 7), (4, 7), (5, 6), (6, 7), (7, 7), (8, 6)])
    elif m == "sad":
        c.extend([(4, 7), (5, 6), (6, 7), (3, 8), (7, 8)])
    elif m == "surprised":
        c.extend([(5, 6), (4, 7), (6, 7), (5, 8)])
    elif m in ("thinking", "alert"):
        c.extend(_row(7, 4, 6))
    else:
        c.extend([(3, 6), (4, 7), (5, 6), (6, 7), (7, 6)])
    return w, h, {(x, y) for x, y in c if 0 <= x < w and 0 <= y < h}, False, False, False


# ------------------------------------------------------------------------------------------ drawn
# Shapes in a 100 x 100 box. "fg" is the face colour, "bg" the pill's (for faces set into a filled shape).
#   ("ell", cx, cy, rx, ry, rotate_deg, fill, stroke, width)
#   ("path", [("M", x, y), ("L", x, y), ("Q", cx, cy, x, y), ("Z",)], fill, stroke, width)
#   ("rect", x, y, w, h, radius, fill, stroke, width)
#   ("orb",)        a lit sphere behind the face
#   ("text", str)

def _face(mood, blink, lx, ly, lv, *, ink="fg", eyes="fill", thin=False, mouth=True, ey=45, sp=15, rx=6, ry=9,
          my=67, mw=10, msw=4.0, lid=None, look_x=5, look_y=4):
    out = []
    col = "alert" if mood == "alert" else ink
    x_off, y_off = lx * look_x, ly * look_y
    if mood == "thinking":
        x_off, y_off = 4, -5
    ey += y_off
    ring = eyes == "ring"

    def eye_ell(x, y, a, b, rot=0.0):
        out.append(("ell", x, y, a, b, rot, None if ring else col, col if ring else None, 3.0 if ring else 0))
    for x, side in ((50 - sp + x_off, -1), (50 + sp + x_off, 1)):
        if blink:
            out.append(("path", [("M", x - rx, ey + 1), ("L", x + rx, ey + 1)], None, col, lid or 3.5))
        elif mood == "happy":
            out.append(("path", [("M", x - rx - 1, ey + 3), ("Q", x, ey - 9, x + rx + 1, ey + 3)], None, col, lid or 4.5))
        elif mood == "sad":
            eye_ell(x, ey + 2, rx, ry * 0.7, side * -16)
        elif mood == "alert":
            eye_ell(x, ey, rx + 1, ry * 0.45)
        elif mood in ("surprised", "listening"):
            eye_ell(x, ey, rx * 1.2, ry * 1.2)
        elif mood == "curious":
            eye_ell(x, ey, rx * (1.15 if side > 0 else 0.95), ry * (1.2 if side > 0 else 0.8))
        else:
            eye_ell(x, ey, rx, ry)
    if mouth:
        y, x, w = my + y_off * 0.5, 50 + x_off * 0.6, mw
        if lv is not None:
            out.append(("ell", x, y, w * 0.5 + 2 * lv, 1.5 + 6 * lv, 0, col, None, 0))
        elif mood == "happy":
            if thin:
                out.append(("path", [("M", x - w - 2, y - 3), ("Q", x, y + 10, x + w + 2, y - 3)], None, col, msw))
            else:
                out.append(("path", [("M", x - w - 2, y - 4), ("Q", x, y + 14, x + w + 2, y - 4), ("Z",)], col, col, 2))
        elif mood == "sad":
            out.append(("path", [("M", x - w + 1, y + 3), ("Q", x, y - 5, x + w - 1, y + 3)], None, col, msw))
        elif mood == "surprised":
            out.append(("ell", x, y, 4, 5, 0, None, col, msw * 0.8))
        elif mood == "listening":
            out.append(("ell", x, y, 3, 2.5, 0, col, None, 0))
        elif mood == "thinking":
            out.append(("path", [("M", x - 6, y + 1), ("L", x + 8, y - 1)], None, col, msw))
        elif mood == "alert":
            out.append(("path", [("M", x - 7, y), ("L", x + 7, y)], None, col, msw))
        elif mood == "curious":
            out.append(("path", [("M", x - 8, y), ("Q", x + 2, y + 5, x + 9, y - 4)], None, col, msw))
        else:
            out.append(("path", [("M", x - w, y - 2), ("Q", x, y + 7, x + w, y - 2)], None, col, msw))
    return out


_TEXT = {"neutral": "•‿•", "happy": "^‿^", "thinking": "¬_¬", "curious": "•ᴗ•?", "surprised": "°o°",
         "listening": "•ω•", "alert": "•_•!", "sad": ";_;"}


def drawn(style: str, mood: str, blink: bool, look=(0.0, 0.0), talk=None):
    """The shapes of a drawn face (see the comment above for the forms)."""
    lx, ly = max(-1.0, min(1.0, look[0])), max(-1.0, min(1.0, look[1]))
    lv = talk
    if style == "text":
        if blink:
            return [("text", _TEXT["neutral"].replace("•", "-"))]
        if talk is not None:
            return [("text", "•o•" if talk > 0.5 else "•▽•")]
        return [("text", _TEXT.get(mood, _TEXT["neutral"]))]
    if style == "soft":
        return _face(mood, blink, lx, ly, lv)
    if style == "line":
        return _face(mood, blink, lx, ly, lv, eyes="ring", thin=True, msw=2.6, lid=3)
    if style == "orb":
        return [("orb",)] + _face(mood, blink, lx, ly, lv, ink="bg", rx=5, ry=8, sp=13, ey=44, my=64, mw=8, msw=3.5)
    if style == "eyes":
        return _face(mood, blink, lx, ly, None, mouth=False, rx=9, ry=14, sp=17, ey=50, lid=5.5, look_x=7, look_y=5)
    if style == "halo":
        live = mood == "listening" or talk is not None
        ring = ("ell", 50, 50, 44, 44, 0, None, "alert" if mood == "alert" else "fg", 3.0)
        return [ring + (0.45 + 0.55 * (talk or 0.5) if live else 0.35,)] + \
            _face(mood, blink, lx, ly, lv, rx=4, ry=4.5, sp=13, ey=46, my=63, mw=8, msw=3)
    if style == "screen":
        return [("rect", 12, 16, 76, 64, 16, None, "fg", 4.0), ("rect", 40, 84, 20, 4, 2, "fg", None, 0)] + \
            _face(mood, blink, lx, ly, lv, rx=4.5, ry=7, sp=12, ey=46, my=62, mw=7, msw=3)
    if style == "bars":
        out = []
        col = "alert" if mood == "alert" else "fg"
        for x, k in ((36 + lx * 5, 0), (64 + lx * 5, 1)):
            if blink:
                out.append(("rect", x - 6, 48, 12, 5, 2.5, col, None, 0))
                continue
            if mood == "happy":
                out.append(("path", [("M", x - 7, 54), ("Q", x, 40, x + 7, 54)], None, col, 6))
                continue
            h = {"thinking": 14, "curious": 32 if k else 18, "surprised": 38, "alert": 10, "sad": 12}.get(mood, 26)
            if mood == "listening" or talk is not None:
                lvl = talk if talk is not None else 0.5
                h = 12 + 34 * (lvl if k else max(0.05, lvl * 0.8))
            y = 54 if mood == "sad" else 36 if mood == "thinking" else 50 - h / 2
            out.append(("rect", x - 5, y, 10, h, 5, col, None, 0))
        return out
    return _face(mood, blink, lx, ly, lv)
