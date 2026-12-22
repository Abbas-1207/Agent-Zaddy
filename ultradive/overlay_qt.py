"""The Qt HUD ("the pill"): AGENT ZADDY's on-screen UI. Falls back to the Tk HUD in overlay.py.

Dynamic Island with one glyph per state,
the current action, and a Stop button. It grows into a card for a question (answer options
plus a text box) or the final summary (rendered Markdown). Drag it anywhere; it remembers
where. It never takes keyboard focus, except while you type an answer. Click rings are
input-transparent.

JSON-lines protocol on stdin (the same as overlay.py):
  {"op":"state","state":"thinking","text":"…"}  ready|listening|thinking|acting|waiting|paused|confirm|done|stopped
  {"op":"ask","text":"Which one?","options":["A","B"]}
  {"op":"approval","text":"Allow this action?","options":["Deny","Approve <nonce>"]}
  {"op":"level","v":0.6}   {"op":"ring","x":500,"y":300}   {"op":"you","text":"…"} (never shown)
Writes to stdout: "stop", "answer <json string>", "geom x y w h", "opts [[x,y,w,h],…]".

Demo:  python -m ultradive.overlay_qt --demo
"""
from __future__ import annotations

import json
import re
import math
import os
import sys
import threading
import time

from PySide6.QtCore import (QEasingCurve, QPoint, QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QAbstractTextDocumentLayout, QRadialGradient, QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication,
                           QImage, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QRegion, QTextDocument)
from PySide6.QtWidgets import QApplication, QLineEdit, QToolTip, QWidget

from . import config
from .ui_style import DANGER, font

LABELS = {"ready": "Ready", "listening": "Listening", "thinking": "Thinking", "acting": "Working",
          "waiting": "Waiting",
          "paused": "Paused · you're in control", "confirm": "Confirm", "done": "Done", "stopped": "Stopped",
          "ask": "Question", "approval": "Approval required"}
STATES = set(LABELS)
W, H, R, M = 410, 66, 33, 16      # pill width / height / radius, shadow margin
WI, HI = 132, 36                  # compact, input-transparent idle state
WX, PAD = 452, 22                 # card width, card padding
CARD_R = 27
ACCENTS = {"listening": "#65EAD9", "thinking": "#B5A1FF", "acting": "#8AC4FF",
           "approval": "#FFC875", "stopped": "#FF9196", "ask": "#8AC4FF", "paused": "#FFC875"}
# The pill's colours: dark by default; light when the app's theme is light (Settings → Appearance).
FG, BG = (255, 255, 255), (12, 12, 13)
SURFACE = QColor(12, 12, 13, 240)
HAIR = QColor(255, 255, 255, 26)
TEXT = QColor(255, 255, 255, 235)
TEXT_2 = QColor(255, 255, 255, 140)


def fg(alpha: int = 255) -> QColor:
    return QColor(*FG, int(alpha))


def bg(alpha: int = 255) -> QColor:
    return QColor(*BG, int(alpha))


def set_theme(choice: str | None):
    """light | dark | system. Call before creating the Hud."""
    global FG, BG, SURFACE, HAIR, TEXT, TEXT_2
    light = choice == "light"
    if choice in (None, "", "system"):
        try:
            light = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light
        except AttributeError:
            light = False
    if light:
        FG, BG = (10, 10, 10), (250, 250, 250)
        SURFACE, HAIR = QColor(250, 250, 250, 245), QColor(0, 0, 0, 28)
        TEXT, TEXT_2 = QColor(10, 10, 10, 235), QColor(10, 10, 10, 175)
    else:
        FG, BG = (255, 255, 255), (12, 12, 13)
        SURFACE, HAIR = QColor(12, 12, 13, 240), QColor(255, 255, 255, 26)
        TEXT, TEXT_2 = QColor(255, 255, 255, 235), QColor(255, 255, 255, 140)


_HAPPY = re.compile(r"\b(done|finished|found|great|perfect|success|nice|all set|ready|sorted|thanks|yay|starred|sent|saved)\b|[!✓✅]", re.I)
_SAD = re.compile(r"\b(sorry|can't|cannot|couldn't|unable|failed|fail|error|no luck|not found|didn't work|unfortunately|blocked)\b", re.I)
_SURPRISE = re.compile(r"\b(wow|oh|whoa|huh|unexpected|surprising)\b", re.I)


_NOT_A_FAILURE = re.compile(
    r"\b(?:no|zero|without|fixed|fixing|fixes|resolved|handled|cleared|solved|no more)\s+(?:\w+\s+)?"
    r"(?:errors?|failures?|issues?|problems?|luck)\b|\bnothing (?:failed|broke)\b", re.I)


def failed(text: str) -> bool:
    """Does this read as "it didn't work"? Only the opening sentence counts, so a summary like
    "Done. The site can't ship to you, but I found…" or "Fixed the error" isn't sad."""
    t = re.sub(r"[*_`#>]+", "", text or "").strip()
    first = re.split(r"(?<=[.!?])\s|\n", t, maxsplit=1)[0][:200]
    first = _NOT_A_FAILURE.sub("", first)
    leads_sad = re.match(r"\W*(sorry|unfortunately|error|failed|failure|i (couldn't|can't|could not|was unable))",
                         first, re.I) or re.search(r"\bnot found\b", first, re.I)
    if _HAPPY.search(first) and not leads_sad:
        return False
    return bool(_SAD.search(first))


def mood_for(state: str, text: str = "") -> str:
    """What the face looks like: happy | sad | surprised | curious | thinking | alert | listening | neutral."""
    t = text or ""
    if state == "confirm":
        return "alert"
    if state == "listening":
        return "listening"
    if state == "thinking":
        return "thinking"
    if state == "stopped":                    # you stopped it: nothing went wrong
        return "neutral"
    if state == "done":                       # a summary is happy unless it leads with a failure
        return "sad" if failed(t) else "curious" if t.rstrip().endswith("?") else "happy"
    if failed(t):
        return "sad"
    if _SURPRISE.search(t):
        return "surprised"
    if state == "ask" or t.rstrip().endswith("?"):
        return "curious"
    if state == "done" or _HAPPY.search(t):
        return "happy"
    return "neutral"


def face_cells(mood: str, blink: bool, look: tuple[int, int], mouth: float | None) -> set[tuple[int, int]]:
    """The lit cells of an 11x10 pixel face: two eyes and a mouth, nothing else.
    `look` moves the eyes a cell towards the pointer (the whole face also moves; see Hud._face)."""
    dx = look[0]
    cells: set[tuple[int, int]] = set()

    def eye(x: int, tall: bool = False):
        x += dx
        if blink or mood == "alert":                          # closed, or narrowed
            cells.update({(x, 4), (x + 1, 4)})
        elif mood == "happy":                                 # ^
            cells.update({(x - 1, 4), (x, 3), (x + 1, 3), (x + 2, 4)})
        elif mood == "sad":                                   # looking down, heavy lids
            cells.update({(x, 4), (x + 1, 4), (x + 1, 3) if x < 5 else (x, 3)})
        elif mood in ("surprised", "listening") or tall:      # wide open
            cells.update({(x, 2), (x + 1, 2), (x, 3), (x + 1, 3), (x, 4), (x + 1, 4)})
        else:
            cells.update({(x, 3), (x + 1, 3), (x, 4), (x + 1, 4)})
    eye(2)
    eye(7, tall=mood == "curious")                            # one eyebrow up, so to speak

    open_ = 0 if mouth is None else (1 if mouth < 0.35 else 2 if mouth < 0.7 else 3)
    if open_:                                                 # talking: an open smile, as wide as the sound
        cells.update({(2, 6), (8, 6)})
        cells.update((x, 7) for x in range(3, 8))
        for row in range(1, open_):
            cells.update((x, 7 + row) for x in range(4, 7))
    elif mood == "happy":                                     # a big D smile
        cells.update({(2, 6), (8, 6)})
        cells.update((x, 7) for x in range(3, 8))
        cells.update((x, 8) for x in range(4, 7))
    elif mood == "sad":                                       # turned down
        cells.update((x, 7) for x in range(4, 7))
        cells.update({(3, 8), (7, 8)})
    elif mood == "surprised":                                 # o
        cells.update({(4, 6), (5, 6), (6, 6), (4, 7), (6, 7), (4, 8), (5, 8), (6, 8)})
    elif mood in ("thinking", "alert"):                       # flat
        cells.update((x, 7) for x in range(4, 7))
    elif mood == "curious":                                   # a lopsided little smile
        cells.update({(7, 6)})
        cells.update((x, 7) for x in range(4, 7))
    else:                                                     # a small smile
        cells.update({(2, 6), (8, 6)})
        cells.update((x, 7) for x in range(3, 8))
    return {(x, y) for x, y in cells if -1 <= x < 12 and 0 <= y < 10}


def _has_compositor() -> bool:
    """Per-pixel alpha needs a compositing manager on X11; otherwise use shape masks."""
    if QGuiApplication.platformName() != "xcb":
        return True
    if os.environ.get("ULTRADIVE_NO_COMPOSITOR"):
        return False
    try:
        from Xlib import display
        d = display.Display()
        owner = d.get_selection_owner(d.intern_atom(f"_NET_WM_CM_S{d.get_default_screen()}"))
        return owner.id != 0 if hasattr(owner, "id") else bool(owner)
    except Exception:
        return True


def _plain(md: str) -> str:
    """Markdown → one plain line (for the collapsed pill)."""
    d = QTextDocument()
    d.setMarkdown(str(md))
    return " ".join(d.toPlainText().split())


def _flags(click_through: bool = False):
    f = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
         | Qt.NoDropShadowWindowHint)
    if QGuiApplication.platformName() == "xcb":
        f |= Qt.X11BypassWindowManagerHint          # like override-redirect: no WM decoration/focus
    if click_through:
        f |= Qt.WindowTransparentForInput
    return f


def _out(line: str):
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


class Bus(QObject):
    cmd = Signal(dict)


def draw_face(p: QPainter, c: QPointF, style: str, mood: str, blink: bool = False, look=(0, 0), talk=None,
              ink: QColor | None = None, warn: QColor | None = None, fgc: QColor | None = None,
              bgc: QColor | None = None, calm: bool = False, scale: float = 1.0, font: QFont | None = None):
    """Paint a face (faces.py) centred on `c`: about 25 px across at scale 1. Used by the pill and by the
    previews in the app's Settings. Colours default to the pill's theme."""
    from . import faces
    style = faces.style_id(style)
    fgc = QColor(fgc) if fgc is not None else fg(255)
    bgc = QColor(bgc) if bgc is not None else QColor(*BG)
    ink = ink or QColor(fgc.red(), fgc.green(), fgc.blue(), 235)
    warn = warn or (QColor(DANGER).lighter(130) if bgc.lightness() < 128 else QColor(DANGER))

    def fgc_a(a):
        return QColor(fgc.red(), fgc.green(), fgc.blue(), a)
    p.save()
    p.setRenderHint(QPainter.Antialiasing, style not in faces.PIXEL)
    if style in faces.PIXEL:
        w, h, cells, rnd, dim, glow = faces.pixel(style, mood, blink, look, talk)
        cell = min(24 / w, 20 / h) * scale
        x0 = c.x() - w * cell / 2 + look[0] * cell * 0.5      # the face leans towards the pointer
        y0 = c.y() - h * cell / 2 + look[1] * cell * 0.5
        p.setPen(Qt.NoPen)
        if rnd:
            p.setRenderHint(QPainter.Antialiasing, True)
        for y in range(h):
            for x in range(w):
                lit = (x, y) in cells
                if not lit and not dim:
                    continue
                r = QRectF(x0 + x * cell, y0 + y * cell, cell, cell)
                if lit and glow and not calm:
                    p.setBrush(QColor(ink.red(), ink.green(), ink.blue(), 60))
                    p.drawEllipse(r.adjusted(-0.6, -0.6, 0.6, 0.6))
                p.setBrush(ink if lit else fgc_a(20))
                if rnd and lit:
                    p.drawRoundedRect(r, cell * 0.35, cell * 0.35)       # crisp, just softened corners
                elif rnd:
                    p.drawEllipse(r.center(), cell * 0.28, cell * 0.28)  # unlit: a faint dot, not a block
                else:
                    p.drawRect(r)
        p.restore()
        return
    k = 0.25 * scale                                                 # the 100 x 100 design box -> 25 px
    ox, oy = c.x() - 50 * k, c.y() - 50 * k
    colors = {"fg": ink, "alert": warn, "bg": QColor(bgc)}

    def col(name):
        return colors.get(name, ink) if name else None

    def pen(name, width):
        if not name:
            return Qt.NoPen
        q = QPen(col(name), max(1.0, width * 1.6 * k))
        q.setCapStyle(Qt.RoundCap)
        q.setJoinStyle(Qt.RoundJoin)
        return q
    for sh in faces.drawn(style, mood, blink, look, talk):
        kind = sh[0]
        if kind == "text":
            p.setPen(ink)
            f = QFont(font) if font is not None else QFont()
            f.setPixelSize(max(6, round(11 * scale)))
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(c.x() - 18 * scale + look[0], c.y() - 9 * scale + look[1], 36 * scale, 18 * scale), Qt.AlignCenter, sh[1])
        elif kind == "orb":
            from PySide6.QtGui import QRadialGradient
            g = QRadialGradient(QPointF(ox + 38 * k, oy + 32 * k), 75 * k)
            g.setColorAt(0, fgc_a(255))
            g.setColorAt(1, fgc_a(150))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(c.x(), c.y()), 44 * k, 44 * k)
        elif kind == "ell":
            _, cx, cy, rx, ry, rot, fill, stroke, sw = sh[:9]
            p.save()
            if len(sh) > 9:
                p.setOpacity(sh[9])
            p.translate(ox + cx * k, oy + cy * k)
            p.rotate(rot)
            p.setPen(pen(stroke, sw))
            p.setBrush(col(fill) or Qt.NoBrush)
            p.drawEllipse(QPointF(0, 0), rx * k, ry * k)
            p.restore()
        elif kind == "rect":
            _, x, y, w, h, rad, fill, stroke, sw = sh
            p.setPen(pen(stroke, sw))
            p.setBrush(col(fill) or Qt.NoBrush)
            p.drawRoundedRect(QRectF(ox + x * k, oy + y * k, w * k, h * k), rad * k, rad * k)
        elif kind == "path":
            _, cmds, fill, stroke, sw = sh
            path = QPainterPath()
            for cmd in cmds:
                if cmd[0] == "M":
                    path.moveTo(ox + cmd[1] * k, oy + cmd[2] * k)
                elif cmd[0] == "L":
                    path.lineTo(ox + cmd[1] * k, oy + cmd[2] * k)
                elif cmd[0] == "Q":
                    path.quadTo(ox + cmd[1] * k, oy + cmd[2] * k, ox + cmd[3] * k, oy + cmd[4] * k)
                elif cmd[0] == "Z":
                    path.closeSubpath()
            p.setPen(pen(stroke, sw))
            p.setBrush(col(fill) or Qt.NoBrush)
            p.drawPath(path)
    p.restore()




class Hud(QWidget):
    _offset = QPointF(0, 0)          # where the drawn shape sits while a resize animates

    def __init__(self, composited: bool, settings: dict | None = None):
        super().__init__(None, _flags(click_through=True))
        self.composited = composited
        self.cfg = settings if settings is not None else config.load().get("hud", {})
        self.calm = bool(self.cfg.get("reduce_motion"))
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.setWindowTitle("AGENT ZADDY · Dynamic Island")
        self.jobs = []
        self.f_text = font(10.5, 550)
        self.f_tag = font(8, 675)
        self.f_tag.setLetterSpacing(QFont.AbsoluteSpacing, 1.25)
        self.f_label = font(8.5, 600)
        self.f_body = font(10.25, 400)
        self.f_chip = font(9.5, 500)
        pal = QApplication.palette()           # Markdown links take their colour from here
        pal.setColor(QPalette.Link, fg())
        QApplication.setPalette(pal)
        self.doc = QTextDocument(self)
        self.doc.setDefaultFont(self.f_body)
        self.doc.setDocumentMargin(0)
        self.doc.setDefaultStyleSheet(f"a {{ color: {fg().name()}; text-decoration: underline; }}")

        self.state, self.text = "ready", ""
        self.level, self.level_t = 0.0, 0.0
        self.levels = [0.0] * 4
        self.conf_end, self.conf_len = 0.0, 1.0
        self.hover = None
        self.t0 = time.monotonic()
        self.expanded, self.body, self.options = False, "", []
        self.scroll_y = 0.0                  # how far a long card body is scrolled (wheel)
        self.progress = None                 # None, 0..1, or -1 for "busy" (indeterminate)
        self.face = bool(self.cfg.get("face"))   # the pixel face instead of the state glyph
        self.mouth = None                    # 0..1 while talking, None when quiet
        self.mouth_t = 0.0
        self.mood = "neutral"
        self.look = (0, 0)
        self.next_blink = time.monotonic() + 2.5
        self.blink_until = 0.0
        self.resumable = False               # a stopped task that Resume can continue
        self.opt_rects: list[QRectF] = []
        self.body_rect = QRectF()
        self.drag_off, self.drag_moved = None, False
        self._typing = False
        self._anim = None

        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Type an answer, then press Enter")
        self.edit.setFont(self.f_body)
        self.edit.setAccessibleName("Your answer")
        self.edit.setStyleSheet(
            f"QLineEdit {{ background: rgba({FG[0]},{FG[1]},{FG[2]},14); color: {fg().name()};"
            f" border: 1px solid rgba({FG[0]},{FG[1]},{FG[2]},60);"
            f" border-radius: 10px; padding: 5px 12px; selection-background-color: {fg().name()};"
            f" selection-color: {bg().name()}; }}"
            f"QLineEdit:focus {{ border: 1px solid {fg().name()}; }}")
        self.edit.returnPressed.connect(lambda: self._answer(self.edit.text()))
        self.edit.installEventFilter(self)
        self.edit.hide()

        self.pw, self.ph = WI, HI
        self.resize(WI + 2 * M, HI + 2 * M)
        self._place()
        self._apply_mask()
        self.state_t = time.monotonic()
        t = QTimer(self)
        t.timeout.connect(self._tick)
        self.frame_timer = t
        t.setTimerType(Qt.PreciseTimer)
        t.start(16)
        # Settings → The pill / Appearance apply straight away: watch the settings file.
        self._hidden_by_setting = False
        self._hidden_by_shortcut = False
        self._prompting = False                # the answer box is open for a new request (a shortcut)
        if settings is None:
            full = config.load()
            self._theme = full.get("theme", "system")
            self._cfg_stamp = None            # the first check reloads: nothing changed while we were starting
            w = QTimer(self)
            w.timeout.connect(self._reload_settings)
            w.start(500)

    @staticmethod
    def _settings_mtime():
        try:
            return config.path().stat().st_mtime_ns
        except OSError:
            return None

    def _reload_settings(self):
        st = self._settings_mtime()
        if st == self._cfg_stamp:
            return
        self._cfg_stamp = st
        try:
            full = config.load()
        except Exception:
            return
        hud = full.get("hud") or {}
        self.cfg = hud
        self.calm = bool(hud.get("reduce_motion"))
        self.face = bool(hud.get("face"))
        theme = full.get("theme", "system")
        if theme != self._theme:
            self._theme = theme
            set_theme(theme)
            pal = QApplication.palette()
            pal.setColor(QPalette.Link, fg())
            QApplication.setPalette(pal)
            self.doc.setDefaultStyleSheet(f"a {{ color: {fg().name()}; text-decoration: underline; }}")
            if self.expanded:
                self._relayout()
        if full.get("overlay") is False and self.isVisible():      # Show the pill: off
            self._hidden_by_setting = True
            self.hide()
        elif full.get("overlay") is not False and self._hidden_by_setting:
            self._hidden_by_setting = False
            self.show()
        self.update()

    def _face_tick(self):
        now = time.monotonic()
        if self.mouth is not None and now - self.mouth_t > 0.5:
            self.mouth = None                 # the speaker went quiet without saying so
        if self.calm:
            self.look = (0, 0)
            return
        if now >= self.next_blink:            # blink every 2.5-7 s, sometimes twice
            import random
            self.blink_until = now + 0.12
            self.next_blink = now + (0.25 if random.random() < 0.15 else random.uniform(2.5, 7.0))
        from PySide6.QtGui import QCursor
        cur = QCursor.pos()
        g = self.geometry()
        cx, cy = g.x() + M + 22, g.y() + M + H / 2
        vx, vy = cur.x() - cx, cur.y() - cy
        def step(v, near):
            return 0 if abs(v) < near else (1 if v > 0 else -1)
        self.look = (step(vx, 30), step(vy, 24))

    def _follow_tick(self):
        """Keep the pill just below-right of the pointer (flipping near screen edges), gliding after it."""
        if self.drag_off is not None or self.expanded and self.state == "ask":
            return                            # not while you drag it or type an answer
        from PySide6.QtGui import QCursor
        cur = QCursor.pos()
        scr = QGuiApplication.screenAt(cur) or QGuiApplication.primaryScreen()
        a = scr.availableGeometry()
        w, h = self.pw, self.ph
        x = cur.x() + 22 if cur.x() + 22 + w < a.right() - 4 else cur.x() - 22 - w
        y = cur.y() + 26 if cur.y() + 26 + h < a.bottom() - 4 else cur.y() - 18 - h
        x, y = max(a.left() + 4, x), max(a.top() + 4, y)
        tx, ty = x - M, y - M
        k = 1.0 if self.calm else 0.35       # ease towards the target each frame
        nx, ny = round(self.x() + (tx - self.x()) * k), round(self.y() + (ty - self.y()) * k)
        if (nx, ny) != (self.x(), self.y()):
            self.move(nx, ny)
            now = time.monotonic()
            if now - getattr(self, "_geom_t", 0.0) > 0.15:   # tell the agent where it is, a few times a second
                self._geom_t = now
                self.report_geometry()

    def _tick(self):
        if self.cfg.get("follow_cursor"):
            self._follow_tick()
        if self.face:
            self._face_tick()
        # "Stopped" is feedback, not a lasting state: fall back to the idle pill.
        if self.state == "stopped" and not self.expanded and \
                time.monotonic() - self.state_t > (60.0 if self.resumable else 2.5):
            self.resumable = False
            self.set_state("ready", "")
            self._relayout()
        if self.isVisible() and (not self.idle or self._anim and self._anim.state() == QVariantAnimation.Running):
            self.update()

    # ---------------------------------------------------------------- geometry
    def _place(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        pos = self.cfg.get("position") if self.cfg.get("remember_position", True) else None
        if pos:                               # where you left it, pulled fully onto the screen
            x, y = self._clamp(int(pos[0]), int(pos[1]))
            self.move(x - M, y - M)
        else:
            self.move(scr.x() + (scr.width() - self.width()) // 2, scr.top() + 12 - M)

    def _clamp(self, x: int, y: int) -> tuple[int, int]:
        """Keep a full-width pill (top-left at x, y) inside the screen it's on."""
        scr = QGuiApplication.screenAt(QPoint(x + self.pw // 2, y + self.ph // 2)) or QGuiApplication.primaryScreen()
        a = scr.availableGeometry()
        return (min(max(x, a.left() + 4), a.right() - self.pw - 4),
                min(max(y, a.top() + 4), a.bottom() - self.ph - 4))

    @property
    def pill(self) -> QRectF:
        return QRectF(M, M, self.pw, self.ph)

    @property
    def radius(self) -> float:
        return CARD_R if self.expanded else self.ph / 2

    @property
    def btn(self) -> QRectF:
        d = 32
        return QRectF(M + self.pw - d - 16, M + (H - d) / 2, d, d)

    def report_geometry(self):
        """Tell the agent where the pill is (change detection ignores it; tests click options)."""
        g = self.geometry()
        _out(f"geom {g.x() + M} {g.y() + M} {self.pw} {self.ph}")
        _out("opts " + json.dumps([[round(g.x() + r.x()), round(g.y() + r.y()), round(r.width()), round(r.height())]
                                   for r in self.opt_rects]))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.report_geometry)

    def _apply_mask(self):
        if not self.composited:              # no per-pixel alpha: clip to the shape instead
            path = QPainterPath()
            path.addRoundedRect(self.pill, self.radius, self.radius)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    @property
    def idle(self) -> bool:
        """Only an idle island lets clicks pass through to the foreground application."""
        return not self.expanded and self.state == "ready" and not self.text   # "listening" shows its label

    def _content_size(self):
        if not self.expanded:
            return (WI, HI) if self.idle else (W, H)
        inner = WX - 2 * PAD
        self.doc.setTextWidth(inner)
        scr_h = QGuiApplication.primaryScreen().availableGeometry().height()
        body_h = min(self.doc.size().height(), scr_h * 0.6)
        y = H + 2
        self.body_rect = QRectF(M + PAD, M + y, inner, body_h)
        y += body_h + 14
        self.opt_rects = []
        if self.options:
            fc = QFontMetrics(self.f_chip)
            x = PAD
            for o in self.options:
                w = (inner - 8) // 2 if self.state == "approval" else min(inner, fc.horizontalAdvance(o) + 28)
                if x + w > WX - PAD and x > PAD:
                    x, y = PAD, y + 38
                self.opt_rects.append(QRectF(M + x, M + y, w, 36))
                x += w + 8
            y += 36 + 18
        if self.state == "ask":
            self.edit.setGeometry(int(M + PAD), int(M + y), int(inner), 34)
            y += 34 + 14
        return WX, int(y)

    def _relayout(self):
        pw, ph = self._content_size()
        if self._anim and self._anim.state() == QVariantAnimation.Running:
            self._anim.stop()
            offset = self._offset
            self._offset = QPointF()
            self.setGeometry(round(self.x() + offset.x()), round(self.y() + offset.y()),
                             self.pw + 2 * M, self.ph + 2 * M)
        if not self.expanded and self._typing:
            self._set_typing(False)
        if (pw, ph) == (self.pw, self.ph):
            self.edit.setVisible(self.expanded and self.state == "ask")
            self.report_geometry()
            return
        self.edit.hide()                      # shown again once the card has its final size
        g = self.geometry()
        scr = QGuiApplication.primaryScreen().availableGeometry()
        nw, nh = pw + 2 * M, ph + 2 * M
        nx = g.x() + (g.width() - nw) // 2
        ny = g.bottom() + 1 - nh if g.center().y() > scr.center().y() else g.y()   # grow away from the edge
        nx = max(scr.left() - M, min(nx, scr.right() - nw + M + 1))
        ny = max(scr.top() - M, min(ny, scr.bottom() - nh + M + 1))
        final = QRect(nx, ny, nw, nh)
        if self._anim:
            self._anim.stop()
        if self.calm:
            self._resize_to(pw, ph, final)
            return
        # Use the larger of the two windows while the drawn shape animates inside it.
        growing = nw * nh >= g.width() * g.height()
        canvas = final if growing else g
        self.setGeometry(canvas)
        sx, sy = g.x() - canvas.x(), g.y() - canvas.y()
        ex, ey = nx - canvas.x(), ny - canvas.y()
        w0, h0 = self.pw, self.ph
        a = QVariantAnimation(self)
        a.setDuration(260 if growing else 200)    # exits a little faster than entrances
        a.setEasingCurve(QEasingCurve.OutQuint)
        a.setStartValue(0.0)
        a.setEndValue(1.0)

        def step(v):
            v = float(v)
            self.pw, self.ph = round(w0 + (pw - w0) * v), round(h0 + (ph - h0) * v)
            self._offset = QPointF(sx + (ex - sx) * v, sy + (ey - sy) * v)
            self.update()

        def finished():
            self._offset = QPointF(0, 0)
            self._resize_to(pw, ph, final)

        a.valueChanged.connect(step)
        a.finished.connect(finished)
        self._anim = a
        a.start()

    def _resize_to(self, pw, ph, rect):
        self.pw, self.ph = pw, ph
        self.setGeometry(rect)
        self._content_size()                  # child positions for the final window
        self.edit.setVisible(self.expanded and self.state == "ask")
        self._apply_mask()
        self.report_geometry()
        self.update()

    def _expand(self, body: str, options=()):
        self.expanded, self.body, self.options = True, body, list(options)
        self.scroll_y = 0.0
        if self.state in ("ask", "approval"):
            self.doc.setPlainText(body)
        else:
            self.doc.setMarkdown(body)
        self._style_doc()
        self._wrap_everything()
        self._relayout()

    def _wrap_everything(self):
        """Nothing may run past the card's edge: code blocks (which don't wrap by default) wrap too, and
        long words, URLs and code lines break anywhere if they must."""
        from PySide6.QtGui import QTextCursor, QTextOption
        opt = self.doc.defaultTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.doc.setDefaultTextOption(opt)
        cur = QTextCursor(self.doc)
        b = self.doc.begin()
        while b.isValid():
            if b.blockFormat().nonBreakableLines():
                cur.setPosition(b.position())
                fmt = b.blockFormat()
                fmt.setNonBreakableLines(False)
                cur.setBlockFormat(fmt)
            b = b.next()

    def _style_doc(self):
        """Underline links (white text alone wouldn't show they're links) and tighten list indents."""
        from PySide6.QtGui import QTextCursor
        self.doc.setIndentWidth(14)
        block = self.doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.charFormat().isAnchor():
                    cur = QTextCursor(self.doc)
                    cur.setPosition(frag.position())
                    cur.setPosition(frag.position() + frag.length(), QTextCursor.KeepAnchor)
                    fmt = frag.charFormat()
                    fmt.setFontUnderline(True)
                    fmt.setForeground(fg())
                    cur.setCharFormat(fmt)
                it += 1
            block = block.next()

    def _collapse(self):
        if self.expanded:
            self.expanded, self.body, self.options = False, "", []
            self.opt_rects = []
            self._relayout()

    # ---------------------------------------------------------------- answering
    def _answer(self, text: str):
        text = text.strip()
        if not text:
            return
        self._end_prompt()
        _out("answer " + json.dumps(text))
        self.edit.clear()
        self.set_state("thinking", "")
        self._collapse()

    def _end_prompt(self):
        """Back to the answer box's usual words after a shortcut opened it for a request."""
        if getattr(self, "_prompting", False):
            self._prompting = False
            self.edit.setPlaceholderText("Type an answer, then press Enter")
            self.edit.setAccessibleName("Your answer")

    def _cancel_prompt(self):
        """Esc in a request box the shortcut opened: close it, nothing is sent."""
        self._end_prompt()
        self.edit.clear()
        self._set_typing(False)
        self.set_state("ready", "")
        self._collapse()
        self._relayout()

    def _set_typing(self, on: bool):
        """The pill never takes keyboard focus, except while you type an answer."""
        if on == self._typing:
            return
        self._typing = on
        g = self.geometry()
        self.setAttribute(Qt.WA_ShowWithoutActivating, not on)
        self.setWindowFlag(Qt.WindowDoesNotAcceptFocus, not on)
        self.setGeometry(g)
        self.show()
        if on:
            self.raise_()
            self.activateWindow()
            self.edit.setFocus(Qt.MouseFocusReason)
            QTimer.singleShot(60, self._take_focus)

    def _take_focus(self):
        """A shortcut opened the box from another app: make sure the keys come here. Window managers may
        refuse a background app's activation request (and with none, nothing activates windows), so on
        X11 also set the input focus directly, as a click would."""
        if not self._typing or not self.isVisible():
            return
        self.activateWindow()
        self.edit.setFocus(Qt.OtherFocusReason)
        if QGuiApplication.platformName() == "xcb":
            try:
                from Xlib import X, display
                d = display.Display()
                d.set_input_focus(int(self.winId()), X.RevertToParent, X.CurrentTime)
                d.sync()
                d.close()
            except Exception:
                pass

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QEvent.MouseButtonPress and not self._typing:
            self._set_typing(True)
        if obj is self.edit and ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape \
                and getattr(self, "_prompting", False):
            self._cancel_prompt()
            return True
        return False

    # ---------------------------------------------------------------- protocol
    def set_state(self, state, text=None):
        self.state = state if state in STATES else "ready"
        self.state_t = time.monotonic()
        through = self.state == "ready" and not text
        if through != bool(self.windowFlags() & Qt.WindowTransparentForInput):
            visible, rect = self.isVisible(), self.geometry()
            # XCB retains the original empty input shape across flag changes.
            if QGuiApplication.platformName() == "xcb":
                self.hide()
                self.destroy()
            self.setWindowFlag(Qt.WindowTransparentForInput, through)
            self.setGeometry(rect)
            if visible:
                self.show()
        if text is not None:
            self.text = text
        self.mood = mood_for(self.state, self.text if text is None else text)

    def handle(self, cmd: dict):
        op = cmd.get("op")
        if op == "quit":
            QApplication.quit()
            return
        if op == "jobs":
            self.jobs = [str(n) for n in cmd.get("names", [])]
            self.update()
            return
        if op == "state":
            st = cmd.get("state", "ready")
            raw = str(cmd.get("text") or "")
            self.resumable = st == "stopped" and bool(cmd.get("resumable"))
            if st in ("ready", "listening", "done", "stopped", "ask"):
                self.progress = None
            self.set_state(st, _plain(raw))
            room = self.btn.left() - (M + 40) - 10
            if st == "done" and raw and ("\n" in raw.strip() or _plain(raw) != raw.strip()
                                         or QFontMetrics(self.f_text).horizontalAdvance(self.text) > room):
                self._expand(raw.strip())    # the final summary: all of it, formatted
            else:
                self._collapse()
        elif op == "type":                  # a shortcut: type a request (or a note mid-task) into the pill
            if not self.isVisible():
                self._hidden_by_shortcut = False
                self.show()
            self._prompting = True
            self.edit.setPlaceholderText("Type a request, then press Enter · Esc cancels")
            self.edit.setAccessibleName("Your request")
            self.set_state("ask", "")
            self._expand(str(cmd.get("text") or "What should I do?"))
            self._set_typing(True)
        elif op == "toggle":                # a shortcut: hide the pill, or bring it back
            if self.isVisible():
                self._hidden_by_shortcut = True
                self.hide()
            else:
                self._hidden_by_shortcut = False
                self.show()
                self.raise_()
        elif op == "progress":              # {"op":"progress","value":0.4} · -1 = busy · null = hide
            v = cmd.get("value")
            self.progress = None if v is None else (-1.0 if float(v) < 0 else max(0.0, min(1.0, float(v))))
            if cmd.get("text"):
                self.set_state(self.state if self.state not in ("ready", "listening") else "acting",
                               _plain(cmd["text"]))
        elif op in ("ask", "approval"):
            self.set_state(op, str(cmd.get("text", "")))
            self._expand(str(cmd.get("text", "")).strip(), [str(o) for o in cmd.get("options", [])][:6])
        elif op == "you":                     # you spoke or typed: never echoed back
            if self.state in ("ready", "done", "stopped"):
                self.set_state("listening", "")
                self._collapse()
        elif op == "agent":
            self.text = _plain(cmd.get("text", ""))
        elif op == "face":                  # turn the pixel face on or off
            self.face = bool(cmd.get("on"))
        elif op == "follow":                # follow the pointer, or stay put
            self.cfg["follow_cursor"] = bool(cmd.get("on"))
        elif op == "mouth":                 # talking: loudness 0..1, or null when it stops
            v = cmd.get("v")
            self.mouth, self.mouth_t = (None if v is None else max(0.0, min(1.0, float(v)))), time.monotonic()
        elif op == "mood":                  # what's being said, for the face
            self.mood = mood_for(self.state, str(cmd.get("text", "")))
        elif op == "level":
            self.level, self.level_t = float(cmd.get("v", 0)), time.monotonic()
        elif op == "ring":
            x, y = float(cmd["x"]), float(cmd["y"])
            if self.frameGeometry().adjusted(-12, -12, 12, 12).contains(int(x), int(y)):
                self._dodge()                 # never sit on what the agent is about to click
            Ring(x, y, self.composited, self.calm)
        elif op == "confirm":
            self.set_state("waiting", _plain(cmd.get("text", "")))
            self._collapse()
        if op in ("state", "you", "agent", "confirm") and not self.expanded:
            self._relayout()                  # idle (small, no text) <-> active (full width)
        self.raise_()

    def _dodge(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        top, bottom = scr.top() - M + 8, scr.bottom() - self.height() + M - 8
        self.move(self.x(), top if self.y() > scr.center().y() - self.height() // 2 else bottom)
        self.report_geometry()

    # ---------------------------------------------------------------- input
    def _link_at(self, pos) -> str:
        if self.expanded and self.body_rect.contains(pos):
            return self.doc.documentLayout().anchorAt(pos - self.body_rect.topLeft() + QPointF(0, self.scroll_y))
        return ""

    def max_scroll(self) -> float:
        if not self.expanded:
            return 0.0
        return max(0.0, self.doc.size().height() - self.body_rect.height())

    def wheelEvent(self, e):
        """Scroll a long card (a summary taller than the screen allows)."""
        top = self.max_scroll()
        if top <= 0:
            e.ignore()
            return
        dy = e.pixelDelta().y() or e.angleDelta().y() / 120 * 48     # touchpads give pixels, wheels notches
        self.scroll_y = max(0.0, min(top, self.scroll_y - dy))
        self.update()
        e.accept()

    def _hit(self, pos):
        if not self.idle and self.btn.adjusted(-6, -6, 6, 6).contains(pos):
            return "btn"
        if self.state == "approval" and self._anim and self._anim.state() == QVariantAnimation.Running:
            return None  # No invisible permission targets while the island opens.
        for i, r in enumerate(self.opt_rects):
            if r.contains(pos):
                return ("opt", i)
        if self._link_at(pos):
            return "link"
        return None

    def mouseMoveEvent(self, e):
        if self.drag_off is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self.drag_off)
            self.drag_moved = True
            return
        hit = self._hit(e.position())
        if hit != self.hover and hit == "btn":
            closing = self.expanded and self.state in ("done", "stopped")
            tip = ("Resume the task" if self.state == "stopped" and self.resumable and not self.expanded
                   else "Close" if closing else "Stop  (Esc Esc)")
            QToolTip.showText(e.globalPosition().toPoint(), tip, self)
        self.hover = hit
        self.setCursor(Qt.PointingHandCursor if hit else Qt.OpenHandCursor)

    def leaveEvent(self, e):
        self.hover = None

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        hit = self._hit(e.position())
        if hit == "btn":
            if self.state == "stopped" and self.resumable and not self.expanded:
                _out("resume")               # carry on with the task that was stopped
                self.resumable = False
                self.set_state("thinking", "Resuming…")
                return
            if self.expanded and self.state in ("done", "stopped"):
                self.set_state("ready", "")
                self._collapse()             # close a finished message: back to the idle pill
                return
            _out("stop")
            self.set_state("stopped", "Stopping…")
            self._collapse()
        elif isinstance(hit, tuple):
            self._answer(self.options[hit[1]])
        elif hit == "link":
            url = QUrl(self._link_at(e.position()))
            if url.scheme() in ("https", "http"):
                QDesktopServices.openUrl(url)
        elif self.pill.contains(e.position()):
            self.drag_off = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.drag_moved = False
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, e):
        if self.drag_off is None:
            return
        self.drag_off = None
        self.setCursor(Qt.OpenHandCursor)
        if self.drag_moved:
            self.report_geometry()
            g = self.geometry()
            x, y = self._clamp(g.x() + M, g.y() + M)
            if (x, y) != (g.x() + M, g.y() + M):
                self.move(x - M, y - M)           # dropped half off-screen: pull it back
                self.report_geometry()
            if self.cfg.get("remember_position", True):
                try:
                    config.update(hud={"position": [x + (self.pw - WI) // 2, y]})
                except OSError:
                    pass

    # ---------------------------------------------------------------- painting
    def _face(self, p: QPainter, c: QPointF, st: str):
        """A tiny face in one of several styles (faces.py): it blinks, looks at the pointer and talks."""
        blink = time.monotonic() < self.blink_until
        mood = self.mood if st not in ("confirm", "listening", "thinking") else mood_for(st)
        warn = QColor(DANGER).lighter(130) if BG[0] < 128 else QColor(DANGER)   # readable on either theme
        draw_face(p, c, self.cfg.get("face_style"), mood, blink, self.look, self.mouth,
                  ink=warn if st == "confirm" else fg(235), warn=warn, calm=self.calm, font=self.f_text)

    def _glyph(self, p: QPainter, c: QPointF, st: str, t: float):
        """One monochrome glyph per state, so state never depends on colour alone."""
        white = fg()
        p.setBrush(Qt.NoBrush)
        if st == "ready":
            accent = QColor("#BAFF64" if BG[0] < 128 else "#265928")
            p.setPen(QPen(accent, 2, Qt.SolidLine, Qt.RoundCap))
            for x1, y1, x2, y2 in [(-5, -6, 5, -6), (5, -6, -5, 6), (-5, 6, 5, 6), (-2, 0, 2, 0)]:
                p.drawLine(c + QPointF(x1, y1), c + QPointF(x2, y2))
        elif st == "listening":
            live = self.level if time.monotonic() - self.level_t < 0.5 else 0.0
            for i in range(4):
                target = live * (0.45 + 0.55 * abs(math.sin(t * 6.3 + i * 1.7)))
                self.levels[i] += (target - self.levels[i]) * 0.4
            p.setPen(Qt.NoPen)
            p.setBrush(white)
            for i, lv in enumerate(self.levels):
                idle = 0.0 if self.calm else 0.12 + 0.1 * math.sin(t * 3 + i)
                h = 3 + 11 * max(lv, idle)
                p.drawRoundedRect(QRectF(c.x() - 7.5 + i * 4.3, c.y() - h / 2, 2.4, h), 1.2, 1.2)
        elif st == "thinking":
            p.setPen(QPen(fg(50), 1.8))
            p.drawEllipse(c, 6, 6)
            p.setPen(QPen(white, 1.8, Qt.SolidLine, Qt.RoundCap))
            start = 90 if self.calm else -int((t * 360 * 1.1) % 360)
            p.drawArc(QRectF(c.x() - 6, c.y() - 6, 12, 12), start * 16, 100 * 16)
        elif st == "acting":
            p.setPen(Qt.NoPen)
            if not self.calm:                 # a soft ripple, like the click rings
                k = (t * 1.2) % 1.0
                p.setBrush(fg(int(90 * (1 - k))))
                p.drawEllipse(c, 3.5 + 6 * k, 3.5 + 6 * k)
            p.setBrush(white)
            p.drawEllipse(c, 3.5, 3.5)
        elif st == "waiting":                 # three dots, brightening in turn
            p.setPen(Qt.NoPen)
            for i in range(3):
                k = 0.6 if self.calm else 0.35 + 0.65 * max(0.0, math.sin(t * 5.0 - i * 0.9))
                p.setBrush(fg(int(255 * k)))
                p.drawEllipse(QPointF(c.x() - 5 + i * 5, c.y()), 1.7, 1.7)
        elif st == "paused":
            p.setPen(Qt.NoPen)
            p.setBrush(white)
            p.drawRoundedRect(QRectF(c.x() - 4.5, c.y() - 5, 3, 10), 1, 1)
            p.drawRoundedRect(QRectF(c.x() + 1.5, c.y() - 5, 3, 10), 1, 1)
        elif st == "confirm":
            pulse = 1.0 if self.calm else 0.5 + 0.5 * math.sin(t * 2 * math.pi)
            p.setPen(Qt.NoPen)
            red = QColor(DANGER)
            red.setAlpha(int(70 * pulse))
            p.setBrush(red)
            p.drawEllipse(c, 8, 8)
            p.setBrush(QColor(DANGER))
            p.drawEllipse(c, 4, 4)
        elif st == "ask":
            p.setPen(QPen(white, 1.5))
            p.drawEllipse(c, 7, 7)
            p.setFont(font(8, 700))
            p.drawText(QRectF(c.x() - 7, c.y() - 7.5, 14, 14), Qt.AlignCenter, "?")
        elif st == "done":
            p.setPen(QPen(white, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            path = QPainterPath(QPointF(c.x() - 5, c.y()))
            path.lineTo(c.x() - 1.5, c.y() + 3.5)
            path.lineTo(c.x() + 5.5, c.y() - 4)
            p.drawPath(path)
        elif st == "stopped":
            p.setPen(Qt.NoPen)
            p.setBrush(white)
            p.drawRoundedRect(QRectF(c.x() - 4, c.y() - 4, 8, 8), 1.5, 1.5)

    @staticmethod
    def _outline(rect, radius):
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)
        return shape

    def _badge(self, p, center, st, accent, t):
        p.save()
        glow = QRadialGradient(center, 42)
        for pos, alpha in ((0, 46), (.5, 20), (1, 0)):
            col = QColor(accent)
            col.setAlpha(alpha)
            glow.setColorAt(pos, col)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(center, 42, 42)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(accent, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = center.x(), center.y()
        if self.face and st != "approval":
            self._face(p, center, st)
        elif st == "listening":
            volume = self.level if time.monotonic() - self.level_t < .5 else 0
            for i in range(-3, 4):
                amp = .65 if self.calm else .58 + .42 * math.sin(t * 9 + i * 1.35)
                h = 2 + (1 - abs(i) / 4) * (4 + volume * 12) * amp
                p.drawLine(QPointF(x + i * 4, y - h), QPointF(x + i * 4, y + h))
        elif st == "thinking":
            for i in range(10):
                angle = (0 if self.calm else t * 3.6) + i * math.pi / 5
                col = QColor(accent)
                col.setAlpha(44 + i * 23)
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(x + 11 * math.cos(angle), y + 11 * math.sin(angle)), 1.8, 1.8)
        elif st == "approval":
            path = QPainterPath(QPointF(x, y - 12))
            path.lineTo(x + 10, y - 8)
            path.cubicTo(x + 10, y + 5, x + 7, y + 8, x, y + 12)
            path.cubicTo(x - 7, y + 8, x - 10, y + 5, x - 10, y - 8)
            path.closeSubpath()
            p.drawPath(path)
            p.drawLine(QPointF(x, y - 5), QPointF(x, y))
            p.drawPoint(QPointF(x, y + 4))
        elif st == "done":
            p.drawEllipse(center, 12, 12)
            p.drawLine(QPointF(x - 5, y), QPointF(x - 1, y + 4))
            p.drawLine(QPointF(x - 1, y + 4), QPointF(x + 6, y - 4))
        elif st == "acting":
            path = QPainterPath()
            for i, (dx, dy) in enumerate([(-8, -11), (11, -2), (3, 1), (0, 10), (-8, -11)]):
                (path.lineTo if i else path.moveTo)(x + dx, y + dy)
            p.drawPath(path)
        else:
            self._glyph(p, center, st, t)
        p.restore()

    def paintEvent(self, _):
        now = time.monotonic()
        t = now - self.t0
        st = self.state
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.translate(self._offset)
        pill, rad = self.pill, self.radius

        if self.composited:                   # soft, low shadow
            p.setPen(Qt.NoPen)
            for i in range(M, 0, -2):
                p.setBrush(QColor(0, 0, 0, int(34 * (1 - i / M) ** 2)))
                p.drawRoundedRect(pill.adjusted(-i, -i + 4, i, i + 4), rad + i, rad + i)
        p.setPen(Qt.NoPen)
        dark = BG[0] < 128
        accent = QColor(ACCENTS.get(st, "#BAFF64"))
        if not dark:
            accent = accent.darker(210)
        surface = QLinearGradient(pill.topLeft(), pill.bottomRight())
        surface.setColorAt(0, QColor("#1D2027" if dark else "#FFFFFF"))
        surface.setColorAt(0.65, QColor("#0D0F14" if dark else "#FAFAFC"))
        surface.setColorAt(1, QColor("#14161C" if dark else "#F4F5F8"))
        p.setBrush(surface)
        p.drawRoundedRect(pill, rad, rad)
        edge = QLinearGradient(pill.topLeft(), pill.bottomLeft())
        edge.setColorAt(0, fg(64))
        edge.setColorAt(1, fg(20))
        p.setPen(QPen(edge, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(pill.adjusted(.5, .5, -.5, -.5), rad, rad)
        p.setClipPath(self._outline(pill, rad))

        if self.idle:
            self._glyph(p, QPointF(M + 21, M + HI / 2), "ready", t)
            p.setPen(fg(232))
            p.setFont(self.f_tag)
            p.drawText(QRectF(M + 37, M, 75, HI), Qt.AlignVCenter, "ZADDY")
            p.setBrush(accent)
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(M + WI - 20, M + HI / 2), 3.25, 3.25)
            p.end()
            return
        if self.pw < 205:
            p.end()
            return
        cy = pill.top() + H / 2
        center = QPointF(pill.left() + 34, cy)
        self._badge(p, center, st, accent, t)
        tx = pill.left() + 64
        maxw = self.btn.left() - tx - 14
        tag = ("New request" if self._prompting and st == "ask" else
               "Acting" if st == "acting" else LABELS[st])
        p.setFont(self.f_tag)
        p.setPen(accent)
        p.drawText(QRectF(tx, pill.top() + (0 if self.expanded else 11), maxw, H if self.expanded else 17),
                   Qt.AlignVCenter | Qt.AlignLeft, tag.upper())
        if self.jobs and not self.expanded and self.pw >= W - 2:
            label = f"{len(self.jobs)} active"
            p.setFont(self.f_label)
            p.setPen(fg(162))
            p.drawText(QRectF(tx, pill.top() + 11, maxw, 17), Qt.AlignVCenter | Qt.AlignRight, label)
            x = tx + maxw - QFontMetrics(self.f_label).horizontalAdvance(label) - 9
            p.setPen(Qt.NoPen)
            for i in range(min(4, len(self.jobs))):
                p.setBrush(accent if i == 0 else fg(110))
                p.drawEllipse(QPointF(x - 7 * i, pill.top() + 20), 2, 2)
        if self.expanded:
            if not self._anim or self._anim.state() != QVariantAnimation.Running:
                top = self.max_scroll()
                self.scroll_y = min(self.scroll_y, top)
                br = self.body_rect
                dpr = self.devicePixelRatioF()
                layer = QImage(int(br.width() * dpr) + 1, int(br.height() * dpr) + 1,
                               QImage.Format_ARGB32_Premultiplied)
                layer.setDevicePixelRatio(dpr)
                layer.fill(Qt.transparent)
                lp = QPainter(layer)
                lp.setRenderHint(QPainter.Antialiasing)
                lp.setRenderHint(QPainter.TextAntialiasing)
                lp.translate(0, -self.scroll_y)
                ctx = QAbstractTextDocumentLayout.PaintContext()
                ctx.palette.setColor(QPalette.Text, TEXT)
                ctx.palette.setColor(QPalette.Link, fg())
                ctx.clip = QRectF(0, self.scroll_y, br.width(), br.height())
                self.doc.documentLayout().draw(lp, ctx)
                lp.resetTransform()
                if top > 0:                   # fade the text out where it continues above or below
                    lp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
                    g = QLinearGradient(0, 0, 0, br.height())
                    edge = min(0.5, 26.0 / max(1.0, br.height()))
                    g.setColorAt(0.0, QColor(0, 0, 0, 0 if self.scroll_y > 1 else 255))
                    g.setColorAt(edge, QColor(0, 0, 0, 255))
                    g.setColorAt(1.0 - edge, QColor(0, 0, 0, 255))
                    g.setColorAt(1.0, QColor(0, 0, 0, 0 if self.scroll_y < top - 1 else 255))
                    lp.fillRect(QRectF(0, 0, br.width(), br.height()), g)
                lp.end()
                p.drawImage(br.topLeft(), layer)
                if top > 0:                   # and a slim scroll bar
                    thumb_h = max(24.0, br.height() * br.height() / (br.height() + top))
                    ty = br.top() + (br.height() - thumb_h) * (self.scroll_y / top)
                    p.setPen(Qt.NoPen)
                    p.setBrush(fg(30))
                    p.drawRoundedRect(QRectF(br.right() + 6, br.top(), 3, br.height()), 1.5, 1.5)
                    p.setBrush(fg(150))
                    p.drawRoundedRect(QRectF(br.right() + 6, ty, 3, thumb_h), 1.5, 1.5)
                p.setFont(self.f_chip)
                for i, (o, rr) in enumerate(zip(self.options, self.opt_rects)):
                    hov = self.hover == ("opt", i)
                    if st == "approval":
                        o = "Approve once" if i == 1 else "Deny"
                        p.setPen(Qt.NoPen)
                        p.setBrush(accent.lighter(112) if hov and i else accent if i else fg(40 if hov else 22))
                        p.drawRoundedRect(rr, 18, 18)
                        p.setPen(bg() if i else TEXT)
                        p.drawText(rr, Qt.AlignCenter, o)
                        continue
                    p.setPen(QPen(fg(255 if hov else 70), 1))
                    p.setBrush(fg() if hov else fg(10))
                    p.drawRoundedRect(rr.adjusted(0.5, 0.5, -0.5, -0.5), 15, 15)
                    p.setPen(bg() if hov else TEXT)      # inverts on hover
                    p.drawText(rr, Qt.AlignCenter,
                               QFontMetrics(self.f_chip).elidedText(o, Qt.ElideRight, int(rr.width() - 18)))
        else:
            fm = QFontMetrics(self.f_text)
            p.setFont(self.f_text)
            subline = self.text or {
                "listening": "Go ahead, homie.",
                "thinking": "Checking what’s on screen",
                "acting": "Working on your request",
            }.get(st, LABELS[st])
            p.setPen(fg(236))
            p.drawText(QRectF(tx, pill.top() + 29, maxw, 24), Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(subline, Qt.ElideRight, max(0, int(maxw))))
            if self.progress is not None and st != "confirm" and self.pw >= W - 1:
                x0, x1 = pill.left() + R, pill.left() + self.pw - R
                y = pill.bottom() - 4
                p.setPen(Qt.NoPen)
                p.setBrush(fg(40))
                p.drawRoundedRect(QRectF(x0, y, x1 - x0, 2), 1, 1)
                p.setBrush(accent)
                if self.progress >= 0:
                    p.drawRoundedRect(QRectF(x0, y, (x1 - x0) * self.progress, 2), 1, 1)
                else:                         # busy: a segment sliding along (still when motion is reduced)
                    seg = (x1 - x0) * 0.28
                    k = 0.36 if self.calm else (t * 0.7) % 1.0
                    sx = x0 - seg + (x1 - x0 + seg) * k
                    a_, b_ = max(x0, sx), min(x1, sx + seg)
                    if b_ > a_:
                        p.drawRoundedRect(QRectF(a_, y, b_ - a_, 2), 1, 1)

        # top-right: Stop while working, × on a finished card, Resume after a stop
        b = self.btn
        hov = self.hover == "btn"
        closing = self.expanded and st in ("done", "stopped")
        p.setPen(Qt.NoPen)
        p.setBrush(fg() if hov else fg(18))
        p.drawEllipse(b)
        ink = bg() if hov else fg(230)
        c = b.center()
        if st == "stopped" and self.resumable and not self.expanded:     # play triangle: Resume
            p.setBrush(ink)
            tri = QPainterPath(QPointF(c.x() - 2.5, c.y() - 4.5))
            tri.lineTo(c.x() + 4.5, c.y())
            tri.lineTo(c.x() - 2.5, c.y() + 4.5)
            tri.closeSubpath()
            p.drawPath(tri)
        elif closing:
            p.setPen(QPen(ink, 1.5, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(c.x() - 3.5, c.y() - 3.5), QPointF(c.x() + 3.5, c.y() + 3.5))
            p.drawLine(QPointF(c.x() + 3.5, c.y() - 3.5), QPointF(c.x() - 3.5, c.y() + 3.5))
        else:
            p.setBrush(ink)
            p.drawRoundedRect(QRectF(c.x() - 3.75, c.y() - 3.75, 7.5, 7.5), 1.5, 1.5)
        p.end()


class Ring(QWidget):
    """The click ripple: a soft press dot, a glow and two thin rings that ease outwards and fade.
    White with a faint dark edge, so it reads on light and dark backgrounds alike."""

    live: list = []
    SIZE = 96

    def __init__(self, x: float, y: float, composited: bool, calm: bool = False):
        super().__init__(None, _flags(click_through=True))
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.size_ = self.SIZE
        self.resize(self.size_, self.size_)
        self.move(int(x - self.size_ / 2), int(y - self.size_ / 2))
        self.composited, self.calm, self.t0 = composited, calm, time.monotonic()
        self.dur = 0.45 if calm else 0.6
        Ring.live.append(self)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self._tick()
        self.show()

    @staticmethod
    def _out(t):                              # ease-out quint: quick start, long soft settle
        return 1 - (1 - max(0.0, min(1.0, t))) ** 5

    def _t(self):
        return min(1.0, (time.monotonic() - self.t0) / self.dur)

    def _tick(self):
        t = self._t()
        if t >= 1:
            self.timer.stop()
            self.close()
            Ring.live.remove(self)
            self.deleteLater()
            return
        if not self.composited:               # no transparency: show the main ring through a shape mask
            c, r = self.size_ / 2, (14 if self.calm else 6 + 30 * self._out(t))
            outer = QRegion(int(c - r - 2), int(c - r - 2), int(2 * r + 4), int(2 * r + 4), QRegion.Ellipse)
            inner = QRegion(int(c - r + 1), int(c - r + 1), int(max(1, 2 * r - 2)), int(max(1, 2 * r - 2)),
                            QRegion.Ellipse)
            self.setMask(outer.subtracted(inner))
        self.update()

    def _ring(self, p, c, r, alpha, width):
        if alpha <= 0.01:
            return
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, int(120 * alpha)), width + 2.2))
        p.drawEllipse(c, r, r)
        p.setPen(QPen(QColor(255, 255, 255, int(240 * alpha)), width))
        p.drawEllipse(c, r, r)

    def paintEvent(self, _):
        t = self._t()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.size_ / 2, self.size_ / 2)
        if not self.composited:
            p.fillRect(self.rect(), QColor(255, 255, 255))
            p.end()
            return
        if self.calm:                          # reduce motion: a still ring that fades
            a = 1 - t
            self._ring(p, c, 14, a, 1.6)
            p.end()
            return
        # ink: a soft dark disc that swells and fades (reads on light pages; rings carry dark ones)
        g = QRadialGradient(c, 8 + 26 * self._out(t))
        ga = (1 - t) ** 2
        g.setColorAt(0.0, QColor(10, 10, 12, int(70 * ga)))
        g.setColorAt(0.7, QColor(10, 10, 12, int(30 * ga)))
        g.setColorAt(1.0, QColor(10, 10, 12, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        r = 8 + 26 * self._out(t)
        p.drawEllipse(c, r, r)
        # two rings, the second a beat behind
        self._ring(p, c, 6 + 30 * self._out(t), (1 - t) ** 1.6, 1.6)
        t2 = (t - 0.14) / 0.86
        if t2 > 0:
            self._ring(p, c, 6 + 20 * self._out(t2), (1 - t2) ** 2 * 0.7, 1.2)
        # press dot: pops in, then shrinks away
        d = (1 - self._out(t * 1.6)) if t < 0.62 else 0
        if d > 0:
            pop = 5.5 * (0.7 + 0.3 * min(1.0, t * 12)) * (0.4 + 0.6 * d)
            p.setPen(QPen(QColor(255, 255, 255, int(255 * d)), 1.6))
            p.setBrush(QColor(10, 10, 12, int(225 * d)))
            p.drawEllipse(c, pop, pop)
        p.end()


def _die_with_parent():
    """Linux: get SIGTERM when the agent process dies, even if it was killed hard."""
    if sys.platform.startswith("linux"):
        try:
            import ctypes
            import signal
            ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
        except Exception:
            pass


def main():  # pragma: no cover - GUI
    _die_with_parent()
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    set_theme(config.load().get("theme", "system"))
    hud = Hud(_has_compositor())
    hud.show()
    bus = Bus()
    bus.cmd.connect(hud.handle)

    if "--demo" in sys.argv:
        script = [(0.8, {"op": "state", "state": "listening"}),
                  (2.0, {"op": "state", "state": "thinking", "text": "Looking at the screen…"}),
                  (3.0, {"op": "state", "state": "acting", "text": "Clicking ‘Search’"}),
                  (3.1, {"op": "ring", "x": 500, "y": 300}),
                  (4.4, {"op": "ask", "text": "Which one should I **star**?", "options": ["yazi", "xplr", "nnn"]}),
                  (7.0, {"op": "approval", "text": "Create a local event for Friday?",
                         "options": ["Deny", "Approve demo"]})]
        for delay, cmd in script:
            QTimer.singleShot(int(delay * 1000), lambda c=cmd: hud.handle(c))
        QTimer.singleShot(14000, app.quit)
    else:
        def reader():
            if hasattr(sys.stdin, "reconfigure"):
                sys.stdin.reconfigure(encoding="utf-8")
            for line in sys.stdin:
                try:
                    bus.cmd.emit(json.loads(line))
                except json.JSONDecodeError:
                    continue
            bus.cmd.emit({"op": "quit"})     # stdin closed: the agent is gone
        threading.Thread(target=reader, daemon=True).start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
