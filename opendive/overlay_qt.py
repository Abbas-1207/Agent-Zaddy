"""The Qt HUD: OpenDive's on-screen UI (preferred; falls back to the Tk HUD in overlay.py).

Anti-aliased, translucent, animated, and it never takes keyboard focus on Linux,
Windows or macOS (Qt.WindowDoesNotAcceptFocus + WA_ShowWithoutActivating); click
rings are input-transparent. Same JSON-lines protocol as overlay.py, so the agent
doesn't care which HUD is running:

  {"op":"state","state":"thinking","text":"Planning…"}   ready|listening|thinking|acting|paused|confirm|done|stopped
  {"op":"you","text":"open the browser…","partial":true}  your live caption
  {"op":"agent","text":"Clicking 'Search'"}               what OpenDive is doing / saying
  {"op":"level","v":0.6}                                  mic level 0..1 (waveform)
  {"op":"ring","x":500,"y":300}                           ripple around a click target (screen coords)
  {"op":"confirm","text":"Send the message?","seconds":3} red countdown, "Esc to cancel"
Writes "stop" on stdout when the Stop button is clicked.

Run standalone for a demo:  python -m opendive.overlay_qt --demo
"""
from __future__ import annotations

import json
import math
import os
import sys
import threading
import time

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QGuiApplication, QLinearGradient, QPainter,
                           QPainterPath, QPen, QRadialGradient, QRegion)
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

STATES = {  # orb colour, label
    "ready": ("#8b93a7", "Ready"),
    "listening": ("#4da3ff", "Listening"),
    "thinking": ("#a78bfa", "Thinking"),
    "acting": ("#34d399", "Working"),
    "paused": ("#fbbf24", "Paused: you're in control"),
    "confirm": ("#f87171", "Confirm"),
    "done": ("#34d399", "Done"),
    "stopped": ("#f87171", "Stopped"),
    "ask": ("#60a5fa", "Question"),
}
W, H, R, M = 340, 40, 20, 12     # pill width/height/radius, shadow margin
WX, PAD, MAX_LINES = 460, 16, 14  # expanded card width, padding, most lines of text shown


def _c(hexstr: str, a: int = 255) -> QColor:
    c = QColor(hexstr)
    c.setAlpha(a)
    return c


def _mix(a: str, b: str, t: float) -> QColor:
    ca, cb = QColor(a), QColor(b)
    return QColor(round(ca.red() + (cb.red() - ca.red()) * t), round(ca.green() + (cb.green() - ca.green()) * t),
                  round(ca.blue() + (cb.blue() - ca.blue()) * t))


def _has_compositor() -> bool:
    """Per-pixel alpha needs a compositing manager on X11; otherwise use shape masks."""
    if QGuiApplication.platformName() != "xcb":
        return True
    if os.environ.get("OPENDIVE_NO_COMPOSITOR"):
        return False
    try:
        from Xlib import display
        d = display.Display()
        owner = d.get_selection_owner(d.intern_atom(f"_NET_WM_CM_S{d.get_default_screen()}"))
        return owner.id != 0 if hasattr(owner, "id") else bool(owner)
    except Exception:
        return True


def _flags(click_through: bool = False):
    f = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
         | Qt.NoDropShadowWindowHint)
    if QGuiApplication.platformName() == "xcb":
        f |= Qt.X11BypassWindowManagerHint          # like override-redirect: no WM decoration/focus
    if click_through:
        f |= Qt.WindowTransparentForInput
    return f


class Bus(QObject):
    cmd = Signal(dict)


class Hud(QWidget):
    """A compact one-line pill: status dot · (waveform while you talk) · text · stop.

    It grows into a card to show a long final message, or a question with answer options
    and a text box. Drag it anywhere."""

    def __init__(self, composited: bool):
        super().__init__(None, _flags())
        self.composited = composited
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.pw, self.ph = W, H
        self.resize(W + 2 * M, H + 2 * M)
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + geo.height() - self.height() - 6)
        base = QFont(QApplication.font())
        self.f_main = QFont(base); self.f_main.setPointSizeF(10); self.f_main.setWeight(QFont.DemiBold)
        self.f_body = QFont(base); self.f_body.setPointSizeF(10.5)
        self.f_chip = QFont(base); self.f_chip.setPointSizeF(9.5); self.f_chip.setWeight(QFont.DemiBold)
        self.state, self.you, self.you_t, self.agent = "ready", "", 0.0, ""
        self.level, self.level_t = 0.0, 0.0
        self.conf_end, self.conf_len = 0.0, 1.0
        self.hover = None                    # "btn" | ("opt", i) | None
        self.t0 = time.monotonic()
        self.levels = [0.0] * 4
        # expanded card
        self.expanded, self.body, self.options = False, "", []
        self.opt_rects: list[QRectF] = []
        self.body_rect = QRectF()
        self.drag_off = None
        self.drag_moved = False
        self._typing = False
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Type your answer and press Enter")
        self.edit.setFont(self.f_body)
        self.edit.setStyleSheet("QLineEdit { background: rgba(255,255,255,16); color: #f3f5f9; border: 1px solid "
                                "rgba(255,255,255,40); border-radius: 9px; padding: 4px 10px; }"
                                "QLineEdit:focus { border: 1px solid #60a5fa; }")
        self.edit.returnPressed.connect(self._submit_text)
        self.edit.installEventFilter(self)
        self.edit.hide()
        self._apply_mask()
        t = QTimer(self)
        t.timeout.connect(self.update)
        t.start(33)

    # -- geometry -------------------------------------------------------------------
    @property
    def pill(self) -> QRectF:
        return QRectF(M, M, self.pw, self.ph)

    @property
    def radius(self) -> float:
        return R if not self.expanded else 18

    @property
    def btn(self) -> QRectF:
        d = H - 14
        return QRectF(M + self.pw - d - 7, M + 7, d, d)

    def report_geometry(self):
        """Tell the agent where the pill is, so screen-change detection can ignore it."""
        g = self.geometry()
        sys.stdout.write(f"geom {g.x() + M} {g.y() + M} {self.pw} {self.ph}\n")
        sys.stdout.flush()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.report_geometry)

    def _apply_mask(self):
        if not self.composited:              # no per-pixel alpha: clip to the shape instead
            path = QPainterPath()
            path.addRoundedRect(self.pill, self.radius, self.radius)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def _relayout(self):
        """Size the pill for its content; keep the edge nearest the screen edge in place."""
        if self.expanded:
            pw = WX
            inner = pw - 2 * PAD
            fm = QFontMetrics(self.f_body)
            br = fm.boundingRect(0, 0, int(inner), 100000, int(Qt.TextWordWrap), self.body)
            body_h = min(br.height(), fm.lineSpacing() * MAX_LINES)
            y = H + 2
            self.body_rect = QRectF(M + PAD, M + y, inner, body_h)
            y += body_h + 12
            self.opt_rects = []
            if self.options:
                fc = QFontMetrics(self.f_chip)
                x = PAD
                for o in self.options:
                    w = min(inner, fc.horizontalAdvance(o) + 26)
                    if x + w > pw - PAD and x > PAD:
                        x, y = PAD, y + 34
                    self.opt_rects.append(QRectF(M + x, M + y, w, 28))
                    x += w + 8
                y += 28 + 12
            if self.state == "ask":
                self.edit.setGeometry(int(M + PAD), int(M + y), int(inner), 32)
                self.edit.show()
                y += 32 + 12
            else:
                self.edit.hide()
            ph = y
        else:
            pw, ph = W, H
            self.opt_rects = []
            self.edit.hide()
            if self._typing:
                self._set_typing(False)
        if (pw, ph) == (self.pw, self.ph):
            return
        g = self.geometry()
        scr = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        nw, nh = pw + 2 * M, ph + 2 * M
        nx = g.center().x() - nw // 2
        ny = g.bottom() + 1 - nh if g.center().y() > scr.center().y() else g.y()
        nx = max(scr.left(), min(nx, scr.right() - nw + 1))
        ny = max(scr.top(), min(ny, scr.bottom() - nh + 1))
        self.pw, self.ph = pw, ph
        self.setGeometry(nx, ny, nw, nh)
        self._apply_mask()
        self.report_geometry()

    def _expand(self, body: str, options=()):
        self.expanded, self.body, self.options = True, body, list(options)
        self._relayout()

    def _collapse(self):
        if self.expanded:
            self.expanded, self.body, self.options = False, "", []
            self._relayout()

    # -- answering --------------------------------------------------------------------
    def _answer(self, text: str):
        text = text.strip()
        if not text:
            return
        sys.stdout.write("answer " + json.dumps(text) + "\n")
        sys.stdout.flush()
        self.edit.clear()
        self.you, self.you_t = text, time.monotonic()
        self.set_state("thinking", "")
        self._collapse()

    def _submit_text(self):
        self._answer(self.edit.text())

    def _set_typing(self, on: bool):
        """The pill normally never takes keyboard focus; only while you type an answer."""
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

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QEvent.MouseButtonPress and not self._typing:
            self._set_typing(True)
        return False

    # -- state ----------------------------------------------------------------------
    def set_state(self, state, text=None):
        self.state = state if state in STATES else "ready"
        if text is not None:
            self.agent = text

    def handle(self, cmd: dict):
        op = cmd.get("op")
        if op == "quit":
            QApplication.quit()
            return
        if op == "state":
            st = cmd.get("state", "ready")
            self.set_state(st, cmd.get("text"))
            text = " ".join(str(self.agent).split())
            room = W - 36 - (H - 14) - 22
            if st in ("done", "stopped") and QFontMetrics(self.f_main).horizontalAdvance(text) > room:
                self._expand(text)           # long final message: show all of it
            else:
                self._collapse()
        elif op == "ask":
            self.set_state("ask", cmd.get("text", ""))
            self._expand(" ".join(str(cmd.get("text", "")).split()), [str(o) for o in cmd.get("options", [])][:6])
        elif op == "you":
            self.you, self.you_t = cmd.get("text", ""), time.monotonic()
            if self.state in ("ready", "done", "stopped", "ask"):
                self.set_state("listening" if self.state != "ask" else "thinking", "")
            self._collapse()
        elif op == "agent":
            self.agent = cmd.get("text", "")
        elif op == "level":
            self.level, self.level_t = float(cmd.get("v", 0)), time.monotonic()
        elif op == "ring":
            x, y = float(cmd["x"]), float(cmd["y"])
            if self.frameGeometry().adjusted(-12, -12, 12, 12).contains(int(x), int(y)):
                self._dodge()                 # never sit on top of what the agent is about to click
            Ring(x, y, cmd.get("color", "#7c9cff"), self.composited)
        elif op == "confirm":
            self.conf_len = float(cmd.get("seconds", 3))
            self.conf_end = time.monotonic() + self.conf_len
            self.set_state("confirm", cmd.get("text", ""))
            self._collapse()
        self.raise_()

    def _dodge(self):
        geo = QGuiApplication.primaryScreen().availableGeometry()
        top = geo.y() + 6
        bottom = geo.y() + geo.height() - self.height() - 6
        self.move(self.x(), top if self.y() > geo.center().y() else bottom)
        self.report_geometry()

    # -- input ------------------------------------------------------------------------
    def _hit(self, pos):
        if self.btn.adjusted(-4, -4, 4, 4).contains(pos):
            return "btn"
        for i, r in enumerate(self.opt_rects):
            if r.contains(pos):
                return ("opt", i)
        return None

    def mouseMoveEvent(self, e):
        if self.drag_off is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self.drag_off)
            self.drag_moved = True
            return
        self.hover = self._hit(e.position())
        self.setCursor(Qt.PointingHandCursor if self.hover else Qt.OpenHandCursor)

    def leaveEvent(self, e):
        self.hover = None

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        hit = self._hit(e.position())
        if hit == "btn":
            if self.state in ("done", "stopped") and self.expanded:
                self._collapse()             # the × on a finished message just closes it
                return
            sys.stdout.write("stop\n")
            sys.stdout.flush()
            self.set_state("stopped", "Stopping…")
            self._collapse()
            return
        if isinstance(hit, tuple):
            self._answer(self.options[hit[1]])
            return
        if self.pill.contains(e.position()):  # anywhere else on the pill: drag it
            self.drag_off = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.drag_moved = False
            self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, e):
        if self.drag_off is not None:
            self.drag_off = None
            self.setCursor(Qt.OpenHandCursor)
            if self.drag_moved:
                self.report_geometry()

    # -- painting -----------------------------------------------------------------------
    def paintEvent(self, _):
        now = time.monotonic()
        t = now - self.t0
        st = self.state
        if st == "confirm" and now >= self.conf_end:
            st = self.state = "acting"
        speed = {"listening": 1.1, "thinking": 2.0, "acting": 2.8, "confirm": 4.0, "ask": 1.0}.get(st, 0.5)
        pulse = 0.5 + 0.5 * math.sin(t * speed * math.pi)
        busy = st in ("listening", "thinking", "acting", "confirm", "ask")

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        pill, rad = self.pill, self.radius
        cy = pill.top() + H / 2              # the header row

        if self.composited:                   # soft shadow
            p.setPen(Qt.NoPen)
            for i in range(M, 0, -2):
                p.setBrush(QColor(0, 0, 0, int(40 * (1 - i / M) ** 2)))
                p.drawRoundedRect(pill.adjusted(-i, -i + 3, i, i + 3), rad + i, rad + i)

        g = QLinearGradient(pill.topLeft(), pill.bottomLeft())
        g.setColorAt(0, QColor(32, 35, 46, 242))
        g.setColorAt(1, QColor(17, 19, 26, 242))
        p.setBrush(QBrush(g))
        if st == "confirm":
            border = _mix("#343a4c", "#f87171", pulse)
        elif st == "ask":
            border = _mix("#343a4c", "#60a5fa", 0.4 + 0.3 * pulse)
        else:
            border = QColor(255, 255, 255, 24)
        p.setPen(QPen(border, 1.5 if st in ("confirm", "ask") else 1.0))
        p.drawRoundedRect(pill, rad, rad)

        # status dot with a soft glow
        color, label = STATES[st]
        orb_c = _mix("#a78bfa", "#60a5fa", pulse) if st == "thinking" else QColor(color)
        cx = pill.left() + 20
        r = 5.5 + (1.3 * pulse if busy else 0.0)
        if st != "ready":
            glow = QRadialGradient(QPointF(cx, cy), r * 2.4)
            gc = QColor(orb_c); gc.setAlpha(int(100 * (0.5 + 0.5 * pulse)))
            glow.setColorAt(0, gc)
            glow.setColorAt(1, QColor(orb_c.red(), orb_c.green(), orb_c.blue(), 0))
            p.setPen(Qt.NoPen); p.setBrush(QBrush(glow))
            p.drawEllipse(QPointF(cx, cy), r * 2.4, r * 2.4)
        p.setPen(Qt.NoPen); p.setBrush(orb_c)
        p.drawEllipse(QPointF(cx, cy), r, r)

        tx = pill.left() + 36
        if not self.expanded:
            # waveform, only while there's sound
            live = self.level if now - self.level_t < 0.5 else 0.0
            for i in range(len(self.levels)):
                target = live * (0.45 + 0.55 * abs(math.sin(t * 6.3 + i * 1.7)))
                self.levels[i] += (target - self.levels[i]) * 0.4
            if max(self.levels) > 0.03:
                for i, lv in enumerate(self.levels):
                    hgt = 4 + 18 * lv
                    p.setBrush(_mix("#3b4357", "#5fb0ff", min(1.0, 0.3 + lv * 1.6)))
                    p.drawRoundedRect(QRectF(tx + i * 5, cy - hgt / 2, 3, hgt), 1.5, 1.5)
                tx += 26

        # header text (one line)
        suffix = ""
        if self.expanded:
            text, col = label, "#aab2c3"
        elif st == "confirm":
            text, col, suffix = self.agent, "#ffdada", "  ·  Esc cancels"
        elif self.you and now - self.you_t < 6:
            text, col = f"“{self.you}”", "#f3f5f9"
        else:
            text = self.agent or ("OpenDive · ready" if st == "ready" else label)
            col = "#f3f5f9" if self.agent else "#aab2c3"
        p.setFont(self.f_main)
        p.setPen(QColor(col))
        maxw = self.btn.left() - tx - 8
        fm = QFontMetrics(self.f_main)
        mode = Qt.ElideLeft if text.startswith("“") else Qt.ElideRight
        sw = fm.horizontalAdvance(suffix)
        shown = fm.elidedText(" ".join(str(text).split()), mode, int(maxw - sw))
        p.drawText(QRectF(tx, pill.top(), maxw, H), Qt.AlignVCenter | Qt.AlignLeft, shown)
        if suffix:
            p.setPen(QColor("#fca5a5"))
            p.drawText(QRectF(tx + fm.horizontalAdvance(shown), pill.top(), sw, H), Qt.AlignVCenter | Qt.AlignLeft, suffix)

        if self.expanded:
            p.setFont(self.f_body)
            p.setPen(QColor("#eef1f6"))
            p.drawText(self.body_rect, int(Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop), self.body)
            p.setFont(self.f_chip)
            for i, (o, rr) in enumerate(zip(self.options, self.opt_rects)):
                hov = self.hover == ("opt", i)
                p.setPen(QPen(QColor(96, 165, 250, 200 if hov else 110), 1))
                p.setBrush(QColor(96, 165, 250, 70 if hov else 28))
                p.drawRoundedRect(rr, 14, 14)
                p.setPen(QColor("#e8f1ff"))
                p.drawText(rr, Qt.AlignCenter, QFontMetrics(self.f_chip).elidedText(o, Qt.ElideRight, int(rr.width() - 16)))

        # top-right button: stop (working) or close (finished message)
        b = self.btn
        hov = self.hover == "btn"
        closing = self.expanded and st in ("done", "stopped")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(248, 113, 113, 60) if hov and not closing else QColor(255, 255, 255, 40 if hov else 22))
        p.drawEllipse(b)
        if closing:
            p.setPen(QPen(QColor("#e6e9f0"), 1.6, Qt.SolidLine, Qt.RoundCap))
            c = b.center()
            p.drawLine(QPointF(c.x() - 4, c.y() - 4), QPointF(c.x() + 4, c.y() + 4))
            p.drawLine(QPointF(c.x() + 4, c.y() - 4), QPointF(c.x() - 4, c.y() + 4))
        else:
            p.setBrush(QColor("#fca5a5") if hov else QColor("#e6e9f0"))
            p.drawRoundedRect(QRectF(b.center().x() - 4, b.center().y() - 4, 8, 8), 1.5, 1.5)

        if st == "confirm":                   # countdown
            frac = max(0.0, self.conf_end - now) / max(0.01, self.conf_len)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#f87171"))
            p.drawRoundedRect(QRectF(pill.left() + R, pill.bottom() - 4, (self.pw - 2 * R) * frac, 2), 1, 1)
        p.end()


class Ring(QWidget):
    """A ripple around a click target. Input-transparent; deletes itself after the animation."""
    live: list = []

    def __init__(self, x: float, y: float, color: str, composited: bool):
        super().__init__(None, _flags(click_through=True))
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.size_ = 84
        self.resize(self.size_, self.size_)
        self.move(int(x - self.size_ / 2), int(y - self.size_ / 2))
        self.color, self.composited, self.t0, self.dur = QColor(color), composited, time.monotonic(), 0.45
        Ring.live.append(self)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(25)
        self._tick()
        self.show()

    def _geom(self):
        t = min(1.0, (time.monotonic() - self.t0) / self.dur)
        e = 1 - (1 - t) ** 3
        return t, 6 + 28 * e, max(1.5, 4 * (1 - t))

    def _tick(self):
        t, r, w = self._geom()
        if t >= 1:
            self.timer.stop()
            self.close()
            Ring.live.remove(self)
            self.deleteLater()
            return
        if not self.composited:
            c = self.size_ / 2
            outer = QRegion(int(c - r - w / 2), int(c - r - w / 2), int(2 * r + w), int(2 * r + w), QRegion.Ellipse)
            inner = QRegion(int(c - r + w / 2), int(c - r + w / 2), int(max(1, 2 * r - w)), int(max(1, 2 * r - w)),
                            QRegion.Ellipse)
            dot = QRegion(int(c - 4), int(c - 4), 8, 8, QRegion.Ellipse)
            self.setMask(outer.subtracted(inner).united(dot))
        self.update()

    def paintEvent(self, _):
        t, r, w = self._geom()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.size_ / 2, self.size_ / 2)
        col = QColor(self.color)
        col.setAlpha(int(255 * (1 - t * 0.85)))
        p.setPen(QPen(col, w))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, r, r)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(c, 4, 4)
        p.end()


def _die_with_parent():
    """Linux: get SIGTERM when the agent process dies, even if it was killed hard."""
    if sys.platform.startswith("linux"):
        try:
            import ctypes, signal
            ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
        except Exception:
            pass


def main():  # pragma: no cover - GUI
    _die_with_parent()
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    hud = Hud(_has_compositor())
    hud.show()
    bus = Bus()
    bus.cmd.connect(hud.handle)

    if "--demo" in sys.argv:
        script = [(0.8, {"op": "state", "state": "listening"}),
                  (1.6, {"op": "you", "text": "open the browser and search for the weather in Paris"}),
                  (2.6, {"op": "state", "state": "thinking", "text": "Planning…"}),
                  (3.4, {"op": "state", "state": "acting", "text": "Clicking 'Search'"}),
                  (3.5, {"op": "ring", "x": 500, "y": 300}),
                  (4.6, {"op": "confirm", "text": "Send the message to Dana?", "seconds": 3}),
                  (8.0, {"op": "state", "state": "done", "text": "Sent: “Meeting moved to 3pm”"})]
        for delay, cmd in script:
            QTimer.singleShot(int(delay * 1000), lambda c=cmd: hud.handle(c))
        QTimer.singleShot(11000, app.quit)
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
