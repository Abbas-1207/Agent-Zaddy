"""Render the actual Qt widget with fixed, illustrative state inputs."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QImage
from PySide6.QtWidgets import QApplication
from ultradive.overlay_qt import Hud, set_theme
from ultradive.ui_style import font

app = QApplication([])
set_theme("dark")
out = Path(__file__).resolve().parents[1] / "docs/island"
out.mkdir(parents=True, exist_ok=True)
states = [
    ("idle", {"op": "state", "state": "ready"}),
    ("listening", {"op": "state", "state": "listening", "text": "I’m listening, homie."}),
    ("thinking", {"op": "state", "state": "thinking", "text": "Comparing train and flight options"}),
    ("acting", {"op": "state", "state": "acting", "text": "Typing once in Notepad"}),
    ("approval", {"op": "approval", "text": "Close the current Chrome tab?\nThis may close a pinned tab.",
                  "options": ["Deny", "Approve demo"]}),
    ("done", {"op": "state", "state": "done", "text": "Verified one copy in Notepad"}),
    ("stopped", {"op": "state", "state": "stopped", "text": "Paused after 18 characters", "resumable": True}),
]
board = QImage(1160, 2050, QImage.Format_ARGB32_Premultiplied)
board.setDevicePixelRatio(2)
p = QPainter(board)
g = QLinearGradient(0, 0, 580, 1025)
g.setColorAt(0, QColor("#232739"))
g.setColorAt(.55, QColor("#101722"))
g.setColorAt(1, QColor("#1D2433"))
p.fillRect(QRectF(0, 0, 580, 1025), g)
p.setPen(QColor("#BAFF64"))
p.setFont(font(9, 650))
p.drawText(QRectF(30, 22, 520, 24), Qt.AlignCenter, "A G E N T    Z A D D Y")
p.setPen(Qt.white)
p.setFont(font(23, 640))
p.drawText(QRectF(30, 48, 520, 45), Qt.AlignCenter, "Dynamic Island")
y = 103
for name, event in states:
    hud = Hud(True, settings={"reduce_motion": True, "remember_position": False})
    hud.handle(event)
    if name == "listening":
        hud.handle({"op": "level", "v": .92})
    if name == "thinking":
        hud.handle({"op": "jobs", "names": ["Travel", "Places", "Checker"]})
    if name == "acting":
        hud.handle({"op": "progress", "value": .65})
    snap = hud.grab()
    assert snap.save(str(out / (name + ".png")))
    p.drawPixmap(round((580 - hud.width()) / 2), y, snap)
    y += hud.height() + 13
    hud.close()
p.end()
assert board.save(str(out / "states.png"))
