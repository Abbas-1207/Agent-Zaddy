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

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QGuiApplication, QLinearGradient, QPainter,
                           QPainterPath, QPen, QRadialGradient, QRegion)
from PySide6.QtWidgets import QApplication, QWidget

STATES = {  # orb colour, label
    "ready": ("#8b93a7", "Ready"),
    "listening": ("#4da3ff", "Listening"),
    "thinking": ("#a78bfa", "Thinking"),
    "acting": ("#34d399", "Working"),
    "paused": ("#fbbf24", "Paused: you're in control"),
    "confirm": ("#f87171", "Confirm"),
    "done": ("#34d399", "Done"),
    "stopped": ("#f87171", "Stopped"),
}
W, H, R, M = 680, 88, 30, 22     # pill width/height/radius, shadow margin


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
    def __init__(self, composited: bool):
        super().__init__(None, _flags())
        self.composited = composited
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.resize(W + 2 * M, H + 2 * M)
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + geo.height() - self.height() - 18)
        if not composited:   # no per-pixel alpha: clip to the pill shape instead
            path = QPainterPath()
            path.addRoundedRect(QRectF(M, M, W, H), R, R)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        base = QFont(QApplication.font())
        self.f_main = QFont(base); self.f_main.setPointSizeF(13.5); self.f_main.setWeight(QFont.DemiBold)
        self.f_sub = QFont(base); self.f_sub.setPointSizeF(10.5)
        self.f_btn = QFont(base); self.f_btn.setPointSizeF(10); self.f_btn.setWeight(QFont.DemiBold)
        self.state, self.you, self.you_t, self.agent = "ready", "", 0.0, ""
        self.level, self.level_t = 0.0, 0.0
        self.conf_end, self.conf_len = 0.0, 1.0
        self.hover_btn = False
        self.t0 = time.monotonic()
        self.levels = [0.0] * 7
        t = QTimer(self)
        t.timeout.connect(self.update)
        t.start(16)

    # -- geometry helpers ---------------------------------------------------------
    @property
    def pill(self) -> QRectF:
        return QRectF(M, M, W, H)

    @property
    def btn(self) -> QRectF:
        return QRectF(M + W - 104, M + H / 2 - 18, 84, 36)

    # -- state ----------------------------------------------------------------------
    def set_state(self, state, text=None):
        self.state = state if state in STATES else "ready"
        if text is not None:
            self.agent = text

    def handle(self, cmd: dict):
        op = cmd.get("op")
        if op == "state":
            self.set_state(cmd.get("state", "ready"), cmd.get("text"))
        elif op == "you":
            self.you, self.you_t = cmd.get("text", ""), time.monotonic()
            if self.state in ("ready", "done", "stopped"):
                self.set_state("listening", "")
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
        self.raise_()

    def _dodge(self):
        geo = QGuiApplication.primaryScreen().availableGeometry()
        top = geo.y() + 10
        bottom = geo.y() + geo.height() - self.height() - 18
        self.move(self.x(), top if self.y() > geo.center().y() else bottom)

    # -- input ------------------------------------------------------------------------
    def mouseMoveEvent(self, e):
        self.hover_btn = self.btn.contains(e.position())

    def leaveEvent(self, e):
        self.hover_btn = False

    def mousePressEvent(self, e):
        if self.btn.contains(e.position()):
            sys.stdout.write("stop\n")
            sys.stdout.flush()
            self.set_state("stopped", "Stopping…")

    # -- painting -----------------------------------------------------------------------
    def paintEvent(self, _):
        now = time.monotonic()
        t = now - self.t0
        st = self.state
        if st == "confirm" and now >= self.conf_end:
            st = self.state = "acting"
        speed = {"listening": 1.1, "thinking": 2.0, "acting": 2.8, "confirm": 4.0}.get(st, 0.5)
        pulse = 0.5 + 0.5 * math.sin(t * speed * math.pi)

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        pill = self.pill

        # soft shadow
        if self.composited:
            for i in range(M, 0, -2):
                a = int(46 * (1 - i / M) ** 2)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, a))
                p.drawRoundedRect(pill.adjusted(-i, -i + 6, i, i + 6), R + i, R + i)

        # body: dark glass with a faint vertical sheen
        g = QLinearGradient(pill.topLeft(), pill.bottomLeft())
        g.setColorAt(0, QColor(32, 35, 46, 244))
        g.setColorAt(1, QColor(16, 18, 25, 244))
        p.setBrush(QBrush(g))
        border = _mix("#343a4c", "#f87171", pulse) if st == "confirm" else QColor(255, 255, 255, 26)
        p.setPen(QPen(border, 1.2 if st != "confirm" else 1.8))
        p.drawRoundedRect(pill, R, R)

        # orb with glow
        color, label = STATES[st]
        if st == "thinking":
            orb_c = _mix("#a78bfa", "#60a5fa", pulse)
        else:
            orb_c = QColor(color)
        cx, cy = pill.left() + 40, pill.center().y()
        r = 11.5 + (2.5 * pulse if st in ("listening", "thinking", "acting", "confirm") else 0.0)
        glow = QRadialGradient(QPointF(cx, cy), r * 2.6)
        gc = QColor(orb_c)
        gc.setAlpha(int(110 * (0.55 + 0.45 * pulse)) if st != "ready" else 30)
        glow.setColorAt(0, gc)
        glow.setColorAt(1, QColor(orb_c.red(), orb_c.green(), orb_c.blue(), 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(QPointF(cx, cy), r * 2.6, r * 2.6)
        core = QRadialGradient(QPointF(cx - r / 3, cy - r / 3), r * 1.3)
        core.setColorAt(0, orb_c.lighter(150))
        core.setColorAt(1, orb_c)
        p.setBrush(QBrush(core))
        p.drawEllipse(QPointF(cx, cy), r, r)
        if st == "done":                      # check mark
            p.setPen(QPen(QColor("#0b2e22"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            path = QPainterPath(QPointF(cx - 5, cy))
            path.lineTo(cx - 1.5, cy + 4)
            path.lineTo(cx + 5.5, cy - 4)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)

        # waveform
        live = self.level if now - self.level_t < 0.5 else 0.0
        for i in range(len(self.levels)):
            target = live * (0.45 + 0.55 * abs(math.sin(t * 6.3 + i * 1.7)))
            self.levels[i] += (target - self.levels[i]) * 0.35
        bx = pill.left() + 76
        for i, lv in enumerate(self.levels):
            idle = 0.12 + 0.08 * math.sin(t * 2.4 + i * 0.9) if st in ("ready", "listening") else 0.08
            hgt = 5 + 30 * max(lv, idle)
            col = _mix("#3b4357", "#5fb0ff", min(1.0, 0.25 + lv * 1.6))
            p.setBrush(col)
            p.drawRoundedRect(QRectF(bx + i * 7, cy - hgt / 2, 4, hgt), 2, 2)

        # text
        tx = pill.left() + 140
        maxw = self.btn.left() - tx - 14
        you_recent = self.you and now - self.you_t < 6
        if st == "confirm":
            main, sub, main_c, sub_c = self.agent, "Esc to cancel", "#ffe2e2", "#fca5a5"
        elif you_recent:
            main, sub, main_c, sub_c = f"“{self.you}”", self.agent or label, "#f3f5f9", "#9aa3b6"
        else:
            main = self.agent or ("OpenDive" if st == "ready" else label)
            sub = label if self.agent else "Type or speak a request"
            main_c, sub_c = "#f3f5f9", "#9aa3b6"
        p.setFont(self.f_main)
        p.setPen(QColor(main_c))
        fm = QFontMetrics(self.f_main)
        p.drawText(QPointF(tx, cy - 4), fm.elidedText(" ".join(str(main).split()), Qt.ElideLeft, int(maxw)))
        p.setFont(self.f_sub)
        p.setPen(QColor(sub_c))
        fs = QFontMetrics(self.f_sub)
        p.drawText(QPointF(tx, cy + 18), fs.elidedText(" ".join(str(sub).split()), Qt.ElideRight, int(maxw)))

        # stop button
        b = self.btn
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 40 if self.hover_btn else 20))
        p.drawRoundedRect(b, 18, 18)
        p.setBrush(QColor("#f87171") if self.hover_btn else QColor("#e6e9f0"))
        p.drawRoundedRect(QRectF(b.left() + 18, b.center().y() - 5, 10, 10), 2.5, 2.5)
        p.setFont(self.f_btn)
        p.setPen(QColor("#e6e9f0"))
        p.drawText(QRectF(b.left() + 34, b.top(), b.width() - 38, b.height()), Qt.AlignVCenter | Qt.AlignLeft, "Stop")

        # confirmation countdown
        if st == "confirm":
            frac = max(0.0, self.conf_end - now) / max(0.01, self.conf_len)
            p.setBrush(QColor("#f87171"))
            p.drawRoundedRect(QRectF(pill.left() + R, pill.bottom() - 6, (W - 2 * R) * frac, 3), 1.5, 1.5)
        p.end()


class Ring(QWidget):
    """A ripple around a click target. Input-transparent; deletes itself after the animation."""
    live: list = []

    def __init__(self, x: float, y: float, color: str, composited: bool):
        super().__init__(None, _flags(click_through=True))
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.size_ = 120
        self.resize(self.size_, self.size_)
        self.move(int(x - self.size_ / 2), int(y - self.size_ / 2))
        self.color, self.composited, self.t0, self.dur = QColor(color), composited, time.monotonic(), 0.6
        Ring.live.append(self)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self._tick()
        self.show()

    def _geom(self):
        t = min(1.0, (time.monotonic() - self.t0) / self.dur)
        e = 1 - (1 - t) ** 3
        return t, 8 + 40 * e, max(1.5, 5 * (1 - t))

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


def main():  # pragma: no cover - GUI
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
            QTimer.singleShot(0, app.quit)
        threading.Thread(target=reader, daemon=True).start()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
