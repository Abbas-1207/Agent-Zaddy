"""AGENT ZADDY: the desktop app. Run tasks, read past sessions, change settings.

Black and white, one font (Inter), three sections:
  Run       type a request, Start / Stop, answer questions, see what it did
  History   past session transcripts, rendered
  Settings  model, speed, voice, the pill, safety, privacy (saved as you change them)

The agent runs as a background `ultradive -i` session that stays warm between tasks.
Launch:  ultradive-app   (or  python -m ultradive.app)
"""
from __future__ import annotations

import os
import time
import re
import sys
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QProcess, QProcessEnvironment, QPropertyAnimation, QRectF, QSize, Qt, QTimer, QUrl, Property, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractButton, QApplication, QBoxLayout, QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFrame,
                               QInputDialog,
                               QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListView, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSizePolicy, QSplitter, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

from . import config
from .ui_style import (DANGER_TEXT, GREY_50, GREY_100, GREY_200, GREY_400, GREY_500, GREY_700, INK, INK_HOVER,
                       LINE, PAPER, THEMES, font, font_family)

CLAUDE_CODE_MODELS = [  # (claude --model value, label)
    ("sonnet", "Sonnet (latest): balanced"),
    ("haiku", "Haiku (latest): fastest"),
    ("opus", "Opus (latest): most careful"),
    ("claude-fable-5-2", "Claude Fable 5.2"),
    ("claude-opus-5-5", "Claude Opus 5.5"),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5"),
    ("claude-haiku-5-5", "Claude Haiku 5.5"),
    ("sonnet[1m]", "Sonnet (latest), 1M context"),
    ("opus[1m]", "Opus (latest), 1M context"),
]
ANTHROPIC_MODELS = [(m, n) for m, n in CLAUDE_CODE_MODELS if m.startswith("claude-")]
OPENROUTER_PRESETS = [  # (id, label, note)
    ("google/gemma-4-31b-it:free", "Gemma 4 31B", "free"),
    ("nvidia/nemotron-3.5-super-vl:free", "Nemotron 3.5 Super", "free"),
    ("nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free", "Nemotron 3 Nano Omni", "free, hears audio"),
]


def _openrouter_vision() -> list[str]:
    """OpenRouter models that take images (the public list, no key needed)."""
    import httpx
    try:
        data = httpx.get("https://openrouter.ai/api/v1/models", timeout=8).json()["data"]
        return sorted(m["id"] for m in data if m["id"].endswith(":free") and "image" in m.get("architecture", {}).get("input_modalities", []))
    except Exception:
        return []
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


CHEVRON = (Path(__file__).parent / "assets" / "chevron-down.svg").as_posix()
CHEVRON_LIGHT = (Path(__file__).parent / "assets" / "chevron-down-light.svg").as_posix()


THEME = "light"


def resolve_theme(choice: str | None) -> str:
    """light | dark | system (follows the desktop's colour scheme)."""
    if choice in ("light", "dark"):
        return choice
    app = QApplication.instance()
    try:
        return "dark" if app and app.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
    except AttributeError:                       # Qt < 6.5
        return "light"


def apply_theme(choice: str | None = None):
    """Switch every token to the theme's value and restyle the running app."""
    global THEME
    THEME = resolve_theme(choice if choice is not None else config.load().get("theme", "system"))
    globals().update(THEMES[THEME])
    app = QApplication.instance()
    if app:
        app.setPalette(light_palette())
        app.setStyleSheet(qss())
        for w in app.allWidgets():
            w.update()


def reduce_motion() -> bool:
    return bool((config.load().get("hud") or {}).get("reduce_motion"))


def light_palette() -> "QPalette":
    """The app's own palette (from the current theme), so the desktop's theme can't recolour parts of it."""
    from PySide6.QtGui import QPalette
    pal = QPalette()
    for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        dis = group == QPalette.Disabled
        for role, col in ((QPalette.Window, PAPER), (QPalette.Base, PAPER), (QPalette.AlternateBase, GREY_100),
                          (QPalette.Button, PAPER), (QPalette.ToolTipBase, INK), (QPalette.ToolTipText, PAPER),
                          (QPalette.Highlight, INK), (QPalette.HighlightedText, PAPER),
                          (QPalette.WindowText, GREY_400 if dis else INK), (QPalette.Text, GREY_400 if dis else INK),
                          (QPalette.ButtonText, GREY_400 if dis else INK),
                          (QPalette.PlaceholderText, GREY_500), (QPalette.Link, INK)):
            pal.setColor(group, role, QColor(col))
    return pal


def qss() -> str:
    fam = font_family()
    return f"""
    * {{ font-family: "{fam}"; }}
    QMainWindow, QWidget#page, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {PAPER}; }}
    QWidget {{ color: {INK}; font-size: 10pt; }}
    QWidget#sidebar {{ background: {GREY_50}; border-right: 1px solid {GREY_200}; }}
    QLabel#wordmark {{ font-size: 13pt; font-weight: 700; letter-spacing: -0.2px; }}
    QLabel#h1 {{ font-size: 17pt; font-weight: 600; letter-spacing: -0.4px; }}
    QLabel#h2 {{ font-size: 8.5pt; font-weight: 650; color: {GREY_500}; letter-spacing: 0.8px; }}
    QLabel#muted {{ color: {GREY_500}; }}
    QLabel#preview {{ border-radius: 10px; }}
    QListWidget#schedules {{ border: 1px solid {LINE}; border-radius: 8px; padding: 4px; }}
    QFrame#sample {{ border: 1px solid {GREY_200}; border-radius: 12px; background: {PAPER}; }}
    QPushButton#link {{ background: transparent; border: none; color: {GREY_500}; padding: 8px 4px; }}
    QPushButton#link:hover {{ color: {INK}; text-decoration: underline; }}
    QPushButton#link:focus {{ outline: none; color: {INK}; text-decoration: underline; }}
    QLabel#hint {{ color: {GREY_500}; font-size: 9pt; }}
    QLabel#saved {{ color: {GREY_500}; font-size: 9pt; }}
    QPushButton#nav {{ text-align: left; padding: 8px 12px; border: none; border-radius: 8px; color: {GREY_700};
                       font-weight: 500; background: transparent; }}
    QPushButton#nav:hover {{ background: {GREY_100}; color: {INK}; }}
    QPushButton#nav:checked {{ background: {INK}; color: {PAPER}; }}
    QPushButton#nav:focus {{ outline: none; border: 1px solid {INK}; }}
    QPushButton#primary {{ background: #BAFF64; color: #10151C; border: 1px solid #9BD450; border-radius: 10px;
                           padding: 9px 18px; font-weight: 600; }}
    QPushButton#primary:hover {{ background: #A8EE50; border-color: #82BC39; }}
    QPushButton#primary:disabled {{ background: {GREY_200}; border-color: {GREY_200}; color: {GREY_500}; }}
    QPushButton#secondary {{ background: {PAPER}; color: {INK}; border: 1px solid {LINE}; border-radius: 10px;
                             padding: 9px 16px; font-weight: 500; }}
    QPushButton#secondary:hover {{ border-color: {INK}; }}
    QPushButton#talk {{ background: {PAPER}; color: {INK}; border: 1px solid {LINE}; border-radius: 10px;
        padding: 9px 16px; font-weight: 500; }}
    QPushButton#talk:hover {{ border-color: {INK}; }}
    QPushButton#talk:checked {{ background: {INK}; color: {PAPER}; border-color: {INK}; }}
    QPushButton#talk:focus {{ border: 2px solid {INK}; }}
    QPushButton#secondary:disabled {{ color: {GREY_400}; border-color: {GREY_200}; }}
    QPushButton#danger {{ background: {PAPER}; color: {DANGER_TEXT}; border: 1px solid {DANGER_TEXT};
                          border-radius: 10px; padding: 9px 16px; font-weight: 500; }}
    QPushButton#danger:hover {{ background: {DANGER_TEXT}; color: {PAPER}; }}
    QPushButton#danger:focus {{ outline: none; border: 2px solid {DANGER_TEXT}; }}
    QPushButton#danger:disabled {{ color: {GREY_400}; border-color: {GREY_200}; }}
    QPushButton#primary:focus, QPushButton#secondary:focus {{ outline: none; border: 2px solid {INK}; }}
    QPushButton#seg {{ background: transparent; border: none; border-radius: 7px; padding: 6px 14px;
                       color: {GREY_700}; font-weight: 500; }}
    QPushButton#seg:checked {{ background: {INK}; color: {PAPER}; font-weight: 600; border: none; }}
    QPushButton#seg:hover:!checked {{ background: {GREY_200}; color: {INK}; }}
    QPushButton#seg:focus {{ border: 2px solid {INK}; }}
    QPushButton#seg:checked:focus {{ border: 2px solid {LINE}; }}
    QFrame#segbox {{ background: {GREY_100}; border: 1px solid {LINE}; border-radius: 9px; }}
    QPlainTextEdit, QLineEdit, QComboBox, QDoubleSpinBox, QTextBrowser, QListWidget {{
        background: {PAPER}; color: {INK}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px 10px;
        selection-background-color: {INK}; selection-color: {PAPER}; }}
    QLineEdit[echoMode="2"] {{ lineedit-password-character: 9679; }}
    QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QListWidget:focus {{
        border: 1px solid {INK}; }}
    QPlainTextEdit#prompt {{ font-size: 12pt; padding: 12px 14px; }}
    QPlainTextEdit#log {{ background: {GREY_50}; color: {GREY_700}; font-size: 9.5pt; }}
    QComboBox {{ padding-right: 30px; combobox-popup: 0; }}
    QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; border: none;
        width: 30px; }}
    QComboBox::down-arrow {{ image: url("{CHEVRON_LIGHT if THEME == 'dark' else CHEVRON}"); width: 12px; height: 12px; }}
    QComboBox::down-arrow:on {{ top: 1px; }}
    QComboBox:hover {{ border-color: {INK}; }}
    QComboBox:on {{ border-color: {INK}; }}
    QComboBox QAbstractItemView {{ background: {PAPER}; color: {INK}; border: none;
        outline: none; padding: 4px; selection-background-color: {INK};
        selection-color: {PAPER}; }}
    QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 10px; border-radius: 7px; color: {INK}; }}
    QComboBox QAbstractItemView::item:hover {{ background: {GREY_100}; color: {INK}; }}
    QComboBox QAbstractItemView::item:selected {{ background: {INK}; color: {PAPER}; }}
    QComboBox QAbstractItemView::separator {{ height: 1px; background: {GREY_200}; margin: 4px 8px; }}
    QComboBox QFrame {{ background: {PAPER}; border: 1px solid {LINE}; }}
    QToolTip {{ background: {INK}; color: {PAPER}; border: none; padding: 6px 8px; border-radius: 6px; }}
    QMenu {{ background: {PAPER}; color: {INK}; border: 1px solid {GREY_200}; padding: 4px; }}
    QMenu::item:selected {{ background: {INK}; color: {PAPER}; }}
    QListWidget {{ padding: 4px; outline: none; }}
    QListWidget::item {{ padding: 10px 10px; border-radius: 8px; }}
    QListWidget::item:selected {{ background: {INK}; color: {PAPER}; }}
    QListWidget::item:hover:!selected {{ background: {GREY_100}; }}
    QFrame#rule {{ background: {GREY_200}; max-height: 1px; min-height: 1px; border: none; }}
    QScrollBar:vertical {{ width: 10px; background: transparent; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {GREY_400}; border-radius: 4px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: {GREY_500}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QToolTip {{ background: {INK}; color: {PAPER}; border: none; padding: 5px 8px; border-radius: 6px; }}
    """


# ------------------------------------------------------------------------------------- widgets
class Toggle(QAbstractButton):
    """A black/white switch. Checked = black track."""

    def __init__(self, checked=False, label=""):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(label)
        self.setFixedSize(40, 24)            # it's drawn at this size: never let a layout squeeze it
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)   # not "pos": that is QWidget's position
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._go)

    def sizeHint(self):
        return QSize(40, 24)

    def _go(self, on):
        self._anim.stop()
        if reduce_motion():                  # Settings → Reduce motion: snap, don't slide
            self._set(1.0 if on else 0.0)
            return
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _get(self):
        return self._pos

    def _set(self, v):
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 2, 38, 20)
        track = QColor(INK) if self.isChecked() else QColor(LINE)
        if not self.isEnabled():
            track = QColor(GREY_100)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, 10, 10)
        if self.hasFocus():
            p.setPen(QPen(QColor(INK), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 11, 11)
        x = 3 + self._pos * 18
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(PAPER))
        p.drawEllipse(QRectF(x, 4, 16, 16))
        p.end()


class Segmented(QFrame):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str):
        super().__init__()
        self.setObjectName("segbox")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for key, label in options:
            b = QPushButton(label)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("key", key)
            b.setChecked(key == value)
            self.group.addButton(b)
            lay.addWidget(b)
        self.group.buttonClicked.connect(lambda b: self.changed.emit(b.property("key")))


def label(text, name=None):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(True)
    return w


def rule():
    f = QFrame()
    f.setObjectName("rule")
    return f


class SettingRow(QWidget):
    """A labelled setting: title + helper text, and its control.

    Side by side when there's room; when there isn't (narrow window, large text) the control
    moves under the text instead of being squeezed or overlapping it."""

    TEXT_MIN = 240

    def __init__(self, title: str, hint: str, control: QWidget):
        super().__init__()
        self.control = control
        self.box = QBoxLayout(QBoxLayout.LeftToRight, self)
        self.box.setContentsMargins(0, 12, 0, 12)
        self.box.setSpacing(24)
        text_box = QWidget()
        text_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        text = QVBoxLayout(text_box)
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        t = self.title = label(title)
        t.setFont(font(10, 550))
        t.setBuddy(control)
        text.addWidget(t)
        self._hint = label(hint, "hint")
        self._hint.setVisible(bool(hint))
        text.addWidget(self._hint)
        self.box.addWidget(text_box, 1)
        control.setSizePolicy(QSizePolicy.Fixed if isinstance(control, Toggle) else QSizePolicy.Preferred,
                              QSizePolicy.Fixed)
        control.setMaximumWidth(max(control.minimumSizeHint().width(), 320))
        self.box.addWidget(control, 0, Qt.AlignRight | Qt.AlignVCenter)
        control.setAccessibleName(title)

    def set_hint(self, text: str):
        self._hint.setText(text)
        self._hint.setVisible(bool(text))

    def resizeEvent(self, e):
        need = self.TEXT_MIN + self.box.spacing() + self.control.sizeHint().width()
        wide = e.size().width() >= need
        direction = QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom
        if self.box.direction() != direction:
            self.box.setDirection(direction)
            self.box.setSpacing(24 if wide else 8)
            self.box.setAlignment(self.control, (Qt.AlignRight | Qt.AlignVCenter) if wide else Qt.AlignLeft)
        super().resizeEvent(e)


class ShortcutEdit(QPushButton):
    """Click, then press the keys: records a global shortcut. Esc cancels, Backspace turns it off."""

    changed = Signal(str)

    _NAMES = {Qt.Key_Space: "Space", Qt.Key_Return: "Enter", Qt.Key_Enter: "Enter", Qt.Key_Tab: "Tab",
              Qt.Key_Delete: "Delete", Qt.Key_Insert: "Insert", Qt.Key_Home: "Home", Qt.Key_End: "End",
              Qt.Key_PageUp: "PageUp", Qt.Key_PageDown: "PageDown", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
              Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Pause: "Pause", Qt.Key_Print: "PrintScreen"}
    _MOD_KEYS = {Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_Super_L, Qt.Key_Super_R,
                 Qt.Key_AltGr}

    def __init__(self, combo: str):
        super().__init__()
        self.setObjectName("secondary")
        self.combo = combo
        self.recording = False
        self.setMinimumWidth(190)
        self.setFocusPolicy(Qt.StrongFocus)
        self.clicked.connect(self._start)
        self._show()

    def _show(self):
        from .hotkeys import display
        self.setText("Press keys\u2026  (Esc cancels)" if self.recording else display(self.combo))
        self.setAccessibleDescription("Click, then press the new key combination. Backspace turns it off.")

    def _start(self):
        self.recording = True
        self._show()
        self.grabKeyboard()

    def _end(self):
        self.recording = False
        self.releaseKeyboard()
        self._show()

    def focusOutEvent(self, e):
        if self.recording:
            self._end()
        super().focusOutEvent(e)

    def keyPressEvent(self, e):
        if not self.recording:
            return super().keyPressEvent(e)
        k, mods = e.key(), e.modifiers()
        if k in self._MOD_KEYS:
            return                                  # wait for the key that goes with them
        if k == Qt.Key_Escape and not mods:
            return self._end()
        if k in (Qt.Key_Backspace, Qt.Key_Delete) and not mods:
            self.combo = ""
            self._end()
            self.changed.emit("")
            return
        mac = sys.platform == "darwin"              # Qt calls Cmd "Control" on a Mac
        parts = []
        if mods & (Qt.MetaModifier if mac else Qt.ControlModifier):
            parts.append("Ctrl")
        if mods & Qt.AltModifier:
            parts.append("Alt")
        if mods & Qt.ShiftModifier:
            parts.append("Shift")
        if mods & (Qt.ControlModifier if mac else Qt.MetaModifier):
            parts.append("Super")
        if Qt.Key_F1 <= k <= Qt.Key_F20:
            key = f"F{k - Qt.Key_F1 + 1}"
        elif k in self._NAMES:
            key = self._NAMES[k]
        elif Qt.Key_A <= k <= Qt.Key_Z or Qt.Key_0 <= k <= Qt.Key_9:
            key = chr(k)
        else:
            key = QKeySequence(k).toString()
            if len(key) != 1:
                return
        from .hotkeys import normalize
        try:
            combo = normalize("+".join(parts + [key]))
        except ValueError:
            self.setText("Add Ctrl, Alt or Super\u2026")   # still listening for a proper combination
            return
        self.combo = combo
        self._end()
        self.changed.emit(combo)


def _app_is_dark() -> bool:
    return QApplication.palette().window().color().lightness() < 128


def face_pixmap(style: str, mood: str = "happy", blink: bool = False, size=(48, 30), scale: float = 1.0,
                talk=None) -> QPixmap:
    """A face on a little piece of pill, in the app's light or dark colours (for Settings)."""
    from .overlay_qt import draw_face
    from PySide6.QtCore import QPointF
    dpr = 2.0
    pm = QPixmap(int(size[0] * dpr), int(size[1] * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    dark = _app_is_dark()
    fgc, bgc = (QColor(255, 255, 255), QColor(12, 12, 13)) if not dark else (QColor(10, 10, 10), QColor(250, 250, 250))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(128, 128, 128, 150), 1))      # a hairline, so it shows on a highlighted row too
    p.setBrush(bgc)
    r = size[1] / 2
    p.drawRoundedRect(QRectF(0.5, 0.5, size[0] - 1, size[1] - 1), r - 0.5, r - 0.5)
    draw_face(p, QPointF(size[0] / 2, size[1] / 2), style, mood, blink, (0, 0), talk, fgc=fgc, bgc=bgc,
              calm=True, scale=scale)
    p.end()
    return pm


class FaceCombo(QComboBox):
    """The Face style dropdown: each style shows its face, and hovering one previews it (see FacePreview)."""

    hovered = Signal(str)
    closed = Signal()

    def __init__(self, current: str):
        super().__init__()
        from . import faces
        self.setIconSize(QSize(54, 32))
        for sid, text in faces.STYLES:
            self.addItem(QIcon(face_pixmap(sid, "happy", size=(54, 32), scale=1.2)), text, sid)
        self.setMaxVisibleItems(len(faces.STYLES))
        self.setCurrentIndex(max(0, self.findData(faces.style_id(current))))
        self.highlighted.connect(lambda i: self.hovered.emit(self.itemData(i)))
        self._hook_view()

    def setView(self, view):                            # the window swaps in its own styled list view
        super().setView(view)
        self._hook_view()

    def _hook_view(self):
        v = self.view()
        v.setIconSize(self.iconSize())
        v.setMouseTracking(True)                        # hover previews even where the style doesn't track
        v.entered.connect(lambda idx: self.hovered.emit(idx.data(Qt.UserRole)))

    def hidePopup(self):
        super().hidePopup()
        self.closed.emit()


class FacePreview(QLabel):
    """A bigger, live preview of one face style: it runs through its moods, blinks and talks."""

    MOODS = ["happy", "neutral", "curious", "thinking", "listening", "talking", "surprised", "sad"]

    def __init__(self, style: str):
        super().__init__()
        self.face_style = style
        self.i = 0
        self.blink = False
        self.setFixedSize(96, 56)
        self.setAccessibleName("Face preview")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(140)
        self.n = 0
        self._draw()

    def set_style(self, style: str):
        if style != self.face_style:
            self.face_style = style
            self.i = 0
            self._draw()

    def _tick(self):
        if reduce_motion():
            if self.i or self.blink:
                self.i, self.blink = 0, False
                self._draw()
            return
        self.n += 1
        if self.n % 9 == 0:                       # a new mood every ~1.3 s
            self.i = (self.i + 1) % len(self.MOODS)
        self.blink = self.n % 23 == 0
        self._draw()

    def _draw(self):
        import random
        mood = self.MOODS[self.i]
        talk = random.uniform(0.1, 1.0) if mood == "talking" else None
        self.setPixmap(face_pixmap(self.face_style, "neutral" if mood == "talking" else mood, self.blink,
                                   size=(96, 56), scale=1.9, talk=talk))
        self.setToolTip(f"{mood.capitalize()}")


def setting_row(title: str, hint: str, control: QWidget) -> QWidget:
    return SettingRow(title, hint, control)


def app_icon() -> QIcon:
    pm = QPixmap(128, 128)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#10151C"))
    p.drawRoundedRect(QRectF(8, 8, 112, 112), 28, 28)
    p.setPen(QPen(QColor("#BAFF64"), 11, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(37, 36, 91, 36)
    p.drawLine(91, 36, 37, 92)
    p.drawLine(37, 92, 91, 92)
    p.drawLine(52, 64, 76, 64)
    p.end()
    return QIcon(pm)


# ------------------------------------------------------------------------------------- pages
class RunPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.win = win
        self.proc: QProcess | None = None
        self.running = False
        self.waiting = False
        self.session_voice, self.session_stamp = False, None
        self._settings_timer = QTimer(self)
        self._settings_timer.timeout.connect(self._restart_if_needed)
        self._settings_timer.start(600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 36, 40, 32)
        lay.setSpacing(14)
        title = label("Yo, homie. What are we doing today?", "h1")
        lay.addWidget(title)
        self.prompt = QPlainTextEdit()
        self.prompt.setObjectName("prompt")
        self.prompt.setPlaceholderText("Try “Open Notepad and type exactly once: Hello!” or /skills")
        self.prompt.setAccessibleName("Request")
        self.prompt.setFixedHeight(96)
        title.setBuddy(self.prompt)
        lay.addWidget(self.prompt)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("primary")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setToolTip("Start  (Ctrl+Enter)")
        self.start_btn.clicked.connect(self.start)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("secondary")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setToolTip("Stop the current task  (or Esc Esc anywhere)")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        self.talk_btn = QPushButton("Talk")
        self.talk_btn.setObjectName("talk")
        self.talk_btn.setCheckable(True)
        self.talk_btn.setCursor(Qt.PointingHandCursor)
        self.talk_btn.setToolTip("Listen on the microphone: say what you want done, then pause  (Ctrl+T)")
        self.talk_btn.toggled.connect(self.talk)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=self.talk_btn.toggle)
        row.addWidget(self.start_btn)
        row.addWidget(self.talk_btn)
        row.addWidget(self.stop_btn)
        row.addSpacing(8)
        self.status = label("Idle. Your mouse and keyboard stay yours: move the mouse to pause it.", "muted")
        row.addWidget(self.status, 1)
        lay.addLayout(row)
        for seq in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(seq), self, activated=self.start)
        QTimer.singleShot(300, self._open_session)   # the pill is there as soon as the app opens

        self.preview = QLabel()
        self.preview.setObjectName("preview")
        self.preview.setAccessibleName("Background screen")
        self.preview.setToolTip("What AGENT ZADDY sees on its background screen (Beta: Background mode)")
        self.preview.setFixedHeight(200)
        self.preview.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.preview.setVisible(False)
        self._preview_t = 0
        lay.addSpacing(10)
        self.preview_title = label("BACKGROUND SCREEN", "h2")
        self.preview_title.setVisible(False)
        lay.addWidget(self.preview_title)
        lay.addWidget(self.preview)
        t = QTimer(self)
        t.timeout.connect(self._refresh_preview)
        t.start(1000)

        lay.addSpacing(10)
        lay.addWidget(label("ACTIVITY", "h2"))
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setAccessibleName("Activity")
        self.log.setPlaceholderText("What AGENT ZADDY does shows up here.")
        lay.addWidget(self.log, 1)

    def _refresh_preview(self):
        from . import background
        p = background.preview_path()
        try:
            st = p.stat()
        except OSError:
            st = None
        live = st is not None and time.time() - st.st_mtime < 10 and self.proc is not None \
            and self.proc.state() != QProcess.NotRunning
        self.preview.setVisible(live)
        self.preview_title.setVisible(live)
        if live and st.st_mtime_ns != self._preview_t:
            self._preview_t = st.st_mtime_ns
            pm = QPixmap(str(p))
            if not pm.isNull():
                self.preview.setPixmap(pm.scaledToHeight(200, Qt.SmoothTransformation))

    # session ---------------------------------------------------------------
    @staticmethod
    def _config_stamp():
        """The settings a running session can't take on by itself (live.RESTART). Everything else it applies
        live, so changing it doesn't restart anything."""
        import json
        from .live import RESTART, flatten
        try:
            flat = flatten(config.load())
        except Exception:
            return None
        return json.dumps({k: flat.get(k) for k in sorted(RESTART)}, sort_keys=True, default=str)

    def _restart_if_needed(self):
        """A setting that needs a new session changed: start one now, unless a task is running (then right
        after it)."""
        if not self.proc or self.proc.state() == QProcess.NotRunning or self.running:
            return
        if self._config_stamp() == self.session_stamp:
            return
        self._append("Settings changed: restarting the session…")
        self._ensure_session(voice=self.session_voice)

    def _ensure_session(self, voice: bool = False):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            same = self.session_voice == voice and self.session_stamp == self._config_stamp()
            if same or self.running:
                return
            self.proc.finished.disconnect(self._ended)
            self.shutdown()                  # settings or listening changed while idle: start afresh
        self.session_voice, self.session_stamp = voice, self._config_stamp()
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("ULTRADIVE_APP", "1")        # the app restarts the session for settings that need it
        self.proc.setProcessEnvironment(env)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._ended)
        self.proc.start(sys.executable, ["-m", "ultradive.cli", "-i", "--voice" if voice else "--no-voice"])
        self.stop_btn.setEnabled(self.proc.waitForStarted(5000))
        self._append("Starting a session…" if not voice else "Starting to listen…")
        if voice:
            self.status.setText("Loading speech recognition… (a few seconds the first time)")

    @staticmethod
    def _model_ready() -> bool:
        try:
            return WelcomePage._model_status()[1]
        except Exception:
            return False

    def _open_session(self):
        """Start a session when the app opens, so the pill (and the keyboard shortcuts) are there straight
        away: listening if "Listen when the app opens" is on, otherwise ready for typed requests. Not before
        a model is set up, which would only end in an error."""
        if os.environ.get("PYTEST_CURRENT_TEST") or "--screenshot" in sys.argv:
            return                             # tests and docs screenshots don't start real sessions
        if config.load().get("voice"):
            self.talk_btn.setChecked(True)
        elif self._model_ready():
            self._ensure_session(voice=False)
            from . import hotkeys
            key = hotkeys.resolve(config.load().get("hotkeys"))[0].get("type")
            self.status.setText("Ready. Type a request or click Talk" +
                                (f", or press {hotkeys.display(key)} in any app." if key else "."))

    def talk(self, on: bool):
        self.talk_btn.setText("Listening" if on else "Talk")
        if on:
            self._ensure_session(voice=True)
        elif not self.running:
            self._ensure_session(voice=False)  # stop listening, but keep the pill
            self.status.setText("Idle. Type a request, or click Talk and say it.")

    def start(self):
        text = " ".join(self.prompt.toPlainText().split())
        if not text:
            self.prompt.setFocus()
            return
        self._ensure_session(voice=self.talk_btn.isChecked())
        self.proc.write((text + "\n").encode("utf-8"))
        self._append(("Answer: " if self.waiting else "› ") + text)
        self.prompt.clear()
        self._set_running(True, "Working… See Dynamic Island for progress.")

    def stop(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.write(b"/stop\n")
        self._set_running(False, "Stopping…")

    def shutdown(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.write(b"/quit\n")         # stops a running task too
            self.proc.closeWriteChannel()
            if not self.proc.waitForFinished(2500):
                self.proc.terminate()              # SIGTERM: it still closes its pill and background screen
                if not self.proc.waitForFinished(2500):
                    self.proc.kill()
                    self.proc.waitForFinished(1000)

    def _set_running(self, on: bool, status: str, waiting: bool = False):
        self.running, self.waiting = on, waiting
        self.stop_btn.setEnabled(on or bool(self.proc and self.proc.state() != QProcess.NotRunning))
        if not on and self.talk_btn.isChecked() and status in ("Done.", "Stopped."):
            status = status[:-1] + ". Still listening: say the next thing."
        self.start_btn.setText("Answer" if waiting else ("Send" if on else "Start"))
        self.status.setText(status)

    def _append(self, line: str):
        self.log.appendPlainText(line)
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _read(self):
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        for raw in data.replace("\r", "\n").splitlines():
            line = ANSI.sub("", raw).rstrip()
            if not line.strip() or "Warning" in line or line.startswith("AGENT ZADDY ·"):
                continue
            line = line.strip()
            if line.startswith("🎙") and "listening" not in line:
                continue                     # live partial captions: too chatty for the log
            if line.startswith("🎙"):
                self.status.setText("Listening. Say “Hey Zaddy” and your request." if config.load()["wake_word"] else "Listening.")
                continue
            if line.startswith("🗣"):
                said = line.split("you:", 1)[-1].split("   (", 1)[0].strip()
                self._append("› " + said + "  (spoken)")
                self._set_running(True, "Working… See Dynamic Island for progress.")
                continue
            if line.startswith("▸ "):
                line = "   " + _describe_action(line[2:])
            self._append(line)
            if line.startswith("✅"):
                self._set_running(False, "Done.")
            elif line.startswith("■"):
                self._set_running(False, "Stopped.")
            elif line.startswith("▶ resumed"):
                self._set_running(True, "Resuming…")
            elif line.startswith("❓"):
                self._set_running(True, "Waiting for your answer: type it above, or click an option on the pill.",
                                  waiting=True)
                self.prompt.setFocus()
            elif line.startswith("⚠ About to"):
                self.status.setText("Approve once or deny on the pill. No answer cancels.")

    def _ended(self, *_):
        if self.sender() is not self.proc:
            return                           # an older session we replaced
        self._append("Session ended.")
        self.talk_btn.blockSignals(True)
        self.talk_btn.setChecked(False)
        self.talk_btn.setText("Talk")
        self.talk_btn.blockSignals(False)
        self._set_running(False, "Idle.")


def _describe_action(js: str) -> str:
    import json
    try:
        a = json.loads(js)
    except ValueError:
        return js
    kind = a.get("a", "")
    tgt = a.get("target")
    if kind in ("click", "double_click", "right_click"):
        return f"{kind.replace('_', ' ').capitalize()} {tgt or ''}".strip()
    if kind == "type":
        return f"Type “{a.get('text', '')}”"
    if kind in ("key", "hotkey"):
        return f"Press {a.get('keys', '')}"
    return kind.capitalize()


def _inline_md(text: str) -> str:
    """Escape, then render **bold**, *italic*, `code` and [links](url)."""
    import html
    s = html.escape(text)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<i>\1</i>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", rf"<a style='color:{INK}' href='\2'>\1</a>", s)
    return s


def transcript_html(md: str) -> str:
    """A transcript as a quiet timeline: time · who · what."""
    import html
    title, model, rows = "", "", []
    for line in md.splitlines():
        if line.startswith("# "):
            title = line[2:].replace("AGENT ZADDY session ", "")
        elif line.startswith("Model:"):
            model = line.split(":", 1)[1].strip().strip("`")
        else:
            m = re.match(r"- `([^`]*)` \*\*([^*]+)\*\*: (.*)", line)
            if m:
                rows.append(m.groups())
    out = [f"<p style='color:{GREY_500}; font-size:9pt; margin:0 0 2px 0'>{html.escape(model)}</p>",
           f"<p style='font-size:13pt; font-weight:600; margin:0 0 14px 0'>{html.escape(title)}</p>",
           "<table cellspacing='0' cellpadding='0' width='100%'>"]
    for t, who, what in rows:
        you = who.startswith("You")
        who_txt = "You" if you else ("AGENT ZADDY" if who == "AGENT ZADDY" else who.capitalize())
        what = re.sub(r"^done: ", "", what)
        weight = "600" if you or who == "AGENT ZADDY" else "400"
        colour = INK if you or who == "AGENT ZADDY" else GREY_500
        out.append(f"<tr><td style='color:{GREY_500}; font-variant-numeric: tabular-nums; padding:5px 14px 5px 0; white-space:nowrap' valign='top'>"
                   f"{html.escape(t[:5])}</td>"
                   f"<td style='padding:5px 14px 5px 0; white-space:nowrap; font-weight:{weight}' valign='top'>"
                   f"{html.escape(who_txt)}</td>"
                   f"<td style='padding:5px 0; color:{colour}' valign='top'>{_inline_md(what)}</td></tr>")
    out.append("</table>")
    return "".join(out)


class HistoryPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 36, 40, 32)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(label("History", "h1"), 1)
        self.open_btn = QPushButton("Open folder")
        self.open_btn.setObjectName("secondary")
        self.open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder()))))
        self.del_btn = QPushButton("Delete")
        self.del_btn.setObjectName("secondary")
        self.del_btn.clicked.connect(self.delete)
        for b in (self.open_btn, self.del_btn):
            b.setCursor(Qt.PointingHandCursor)
            head.addWidget(b)
        lay.addLayout(head)
        lay.addWidget(label("Every session keeps a text transcript: what you asked and what AGENT ZADDY did. "
                            "Never screenshots or audio.", "muted"))
        split = QSplitter()
        split.setHandleWidth(12)
        self.list = QListWidget()
        self.list.setAccessibleName("Sessions")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setMinimumWidth(220)
        self.list.currentItemChanged.connect(self.show_item)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.view.setAccessibleName("Transcript")
        split.addWidget(self.list)
        split.addWidget(self.view)
        split.setSizes([240, 520])
        lay.addWidget(split, 1)

    def folder(self) -> Path:
        return config.home() / "transcripts"

    def refresh(self):
        cur = self.list.currentItem().data(Qt.UserRole) if self.list.currentItem() else None
        self.list.clear()
        files = sorted(self.folder().glob("*.md"), reverse=True) if self.folder().exists() else []
        for f in files:
            first = ""
            try:
                for line in f.read_text(encoding="utf-8").splitlines():
                    m = re.search(r"\*\*You[^*]*\*\*: (.*)", line)
                    if m:
                        first = m.group(1)
                        break
            except OSError:
                continue
            stamp = f.stem
            when = f"{stamp[6:8]}/{stamp[4:6]} {stamp[9:11]}:{stamp[11:13]}" if len(stamp) >= 13 else stamp
            from PySide6.QtGui import QFontMetrics
            fm = QFontMetrics(self.list.font())
            short = fm.elidedText(first or "(no request)", Qt.ElideRight, max(120, self.list.viewport().width() - 34))
            item = QListWidgetItem(f"{short}\n{when}")
            item.setToolTip(first)
            item.setSizeHint(QSize(0, fm.lineSpacing() * 2 + 22))
            item.setData(Qt.UserRole, str(f))
            self.list.addItem(item)
            if str(f) == cur:
                self.list.setCurrentItem(item)
        if self.list.count() and not self.list.currentItem():
            self.list.setCurrentRow(0)
        if not self.list.count():
            self.view.setMarkdown("No sessions yet.")
        self.del_btn.setEnabled(self.list.count() > 0)

    def show_item(self, item, _prev=None):
        if not item:
            return
        try:
            self.view.setHtml(transcript_html(Path(item.data(Qt.UserRole)).read_text(encoding="utf-8")))
        except OSError as e:
            self.view.setPlainText(str(e))

    def delete(self):
        item = self.list.currentItem()
        if not item:
            return
        if QMessageBox.question(self, "Delete transcript", "Delete this session's transcript?") != QMessageBox.Yes:
            return
        Path(item.data(Qt.UserRole)).unlink(missing_ok=True)
        self.refresh()


class _ShowHook(QWidget):
    """A page that runs a callback each time it's shown."""

    def __init__(self, on_show):
        super().__init__()
        self._on_show = on_show

    def showEvent(self, e):
        self._on_show()
        super().showEvent(e)


class SettingsPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.cfg = config.load()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # rows reflow instead
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("page")
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(40, 36, 40, 40)
        lay.setSpacing(0)
        head = QHBoxLayout()
        head.addWidget(label("Settings", "h1"), 1)
        self.saved = label("", "saved")
        head.addWidget(self.saved)
        lay.addLayout(head)
        lay.addSpacing(4)
        lay.addWidget(label("Changes save and apply straight away, even mid-task.", "muted"))
        self._fade = QGraphicsOpacityEffect(self.saved)
        self.saved.setGraphicsEffect(self._fade)

        # Advanced: a second page (its own sidebar entry) for settings most people never need.
        self.advanced_page = _ShowHook(self._on_advanced_shown)
        self.advanced_page.setObjectName("page")
        aouter = QVBoxLayout(self.advanced_page)
        aouter.setContentsMargins(0, 0, 0, 0)
        ascroll = QScrollArea()
        ascroll.setWidgetResizable(True)
        ascroll.setFrameShape(QFrame.NoFrame)
        ascroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        aouter.addWidget(ascroll)
        abody = QWidget()
        abody.setObjectName("page")
        ascroll.setWidget(abody)
        alay = QVBoxLayout(abody)
        alay.setContentsMargins(40, 36, 40, 40)
        alay.setSpacing(0)
        ahead = QHBoxLayout()
        ahead.addWidget(label("Advanced", "h1"), 1)
        self.saved_adv = label("", "saved")
        ahead.addWidget(self.saved_adv)
        alay.addLayout(ahead)
        alay.addSpacing(4)
        alay.addWidget(label("Fine-tuning, safety, privacy and extensions. Changes apply straight away.", "muted"))
        self._fade_adv = QGraphicsOpacityEffect(self.saved_adv)
        self.saved_adv.setGraphicsEffect(self._fade_adv)
        target = {"lay": lay}

        def section(name, advanced=False):
            target["lay"] = alay if advanced else lay
            t = target["lay"]
            t.addSpacing(26)
            t.addWidget(label(name.upper(), "h2"))
            t.addSpacing(4)
            t.addWidget(rule())

        def add(row):
            box = QWidget()                  # the row and its divider, so hiding a row hides both
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(0)
            bl.addWidget(row)
            bl.addWidget(rule())
            target["lay"].addWidget(box)
            return box

        # Model ----------------------------------------------------------------
        section("Model")
        from .model import PROVIDERS
        self.provider = QComboBox()
        self.provider.setMaxVisibleItems(14)
        for pid in ("ollama", "openrouter"):
            self.provider.addItem(PROVIDERS[pid][0] + (" · free models" if pid == "openrouter" else ""), pid)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        add(setting_row("Provider", "Ollama runs locally with 16,384 tokens. OpenRouter free models "
                                    "receive screen images if selected.", self.provider))

        mw = QWidget()
        ml = QHBoxLayout(mw)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(8)
        self.model = QComboBox()
        self.model.setMaxVisibleItems(16)
        self.model.setMinimumWidth(220)
        self.model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.model.setMinimumContentsLength(20)
        self.model.activated.connect(self._model_picked)
        self.model.setAccessibleName("Model")
        self.refresh = QPushButton("Refresh")
        self.refresh.setObjectName("secondary")
        self.refresh.setToolTip("Ask the provider or server which models it has")
        self.refresh.clicked.connect(lambda: self._load_models(force=True))
        ml.addWidget(self.model)
        ml.addWidget(self.refresh)
        self.model_hint = label("", "hint")
        add(setting_row("Model", "Pick from the list, or choose Other… to type a model id.", mw))

        kw = QWidget()
        kl = QHBoxLayout(kw)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.setSpacing(8)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setMinimumWidth(200)
        save_key = QPushButton("Save")
        save_key.setObjectName("secondary")
        save_key.clicked.connect(self._save_key)
        kl.addWidget(self.key)
        kl.addWidget(save_key)
        self.key_row = setting_row("API key", "Stored on this computer in a file only you can read. "
                                              "Leave empty and save to remove it.", kw)
        self.key_title = self.key_row.title
        self.key_box = add(self.key_row)

        self.url = QLineEdit()
        self.url.setMinimumWidth(260)
        self.url.editingFinished.connect(self._save_url)
        self.url_row = setting_row("Server address", "The server's OpenAI-compatible API address, "
                                                     "usually ending in /v1.", self.url)
        self.url_box = add(self.url_row)

        self._models_ready.connect(self._fill_models)
        self._update_ready.connect(self._on_update_any)
        self._update_progress.connect(self._on_progress)
        self._model_cache: dict[str, list[str]] = {}
        cur_prov = self._provider_of(self.cfg.get("model") or "ollama:qwen2.5vl:7b")
        self.provider.blockSignals(True)
        self.provider.setCurrentIndex(max(0, self.provider.findData(cur_prov)))
        self.provider.blockSignals(False)
        self._provider_changed(keep_model=True)

        # Speed ----------------------------------------------------------------
        section("Speed")
        sp = Segmented([("default", "Balanced"), ("fastest", "Fastest")], self.cfg.get("speed", "default"))
        sp.changed.connect(lambda v: self.set(speed=v))
        add(setting_row("Speed", "Fastest sends smaller frames and waits less between steps.", sp))
        sm = Toggle(bool(self.cfg.get("smooth_mouse")), "Smooth mouse movement")
        sm.toggled.connect(lambda on: self.set(smooth_mouse=on))
        add(setting_row("Smooth mouse movement", "The pointer glides to each target like a person's would, "
                                                 "instead of jumping. Easier to follow; adds about a quarter "
                                                 "of a second per move.", sm))


        section("Agent", advanced=True)
        md = Segmented([("dive", "Dive"), ("classic", "Classic")], self.cfg.get("mode", "dive"))
        md.changed.connect(lambda v: self.set(mode=v))
        add(setting_row("Mode", "Dive plans several actions at once while watching the screen. "
                                "Classic takes one screenshot per action (slower, for comparison).", md))


        # Voice ----------------------------------------------------------------
        section("Voice")
        v = Toggle(bool(self.cfg.get("voice")), "Listen on the microphone")
        v.toggled.connect(lambda on: self.set(voice=on))
        add(setting_row("Listen when the app opens", "The pill opens with the app either way; this also starts "
                                                    "listening right away, as if you clicked Talk. Speech is "
                                                    "transcribed on this computer; audio is never saved.", v))
        tb = Toggle(bool(self.cfg.get("talk_back")), "Talk back when I speak")
        tb.toggled.connect(lambda on: self.set(talk_back=on))
        add(setting_row("Talk back when I speak",
                        "When you speak a request, AGENT ZADDY answers out loud: its questions, updates and the "
                        "final summary. Typed requests stay silent. Uses a natural voice on this computer "
                        "(downloaded once, about 60 MB) or the system voice.", tb))

        self._voice_rows(add)

        section("Voice recognition", advanced=True)
        wm = QComboBox()
        for m in ("tiny", "base", "small", "medium"):
            wm.addItem(m.capitalize(), m)
        wm.setCurrentIndex(max(0, wm.findData(self.cfg.get("whisper_model", "base"))))
        wm.currentIndexChanged.connect(lambda i: self.set(whisper_model=wm.itemData(i)))
        add(setting_row("Transcription accuracy", "Larger is more accurate but slower. Tiny suits older "
                                                  "laptops.", wm))
        vp = QComboBox()
        for key, text in (("short", "Short (0.8 s)"), ("normal", "Normal (1.2 s)"), ("long", "Long (2 s)")):
            vp.addItem(text, key)
        vp.setCurrentIndex(max(0, vp.findData(self.cfg.get("voice_pause") or "normal")))
        vp.currentIndexChanged.connect(lambda i: self.set(voice_pause=vp.itemData(i)))
        add(setting_row("Pause before sending", "How long you can pause mid-sentence before AGENT ZADDY takes what "
                                                "you said. Choose Long if it cuts you off.", vp))
        lang = QLineEdit(self.cfg.get("language") or "")
        lang.setPlaceholderText("auto")
        lang.setFixedWidth(120)
        lang.editingFinished.connect(lambda: self.set(language=lang.text().strip()))
        add(setting_row("Language", "A language code such as en or de. Leave empty to detect it.", lang))

        # Pill -----------------------------------------------------------------
        section("Appearance")
        th = Segmented([("system", "Match system"), ("light", "Light"), ("dark", "Dark")],
                       self.cfg.get("theme", "system"))
        th.changed.connect(lambda key: (self.set(theme=key), apply_theme(key)))
        add(setting_row("Theme", "Light, dark, or follow your desktop.", th))

        section("Dynamic Island")
        hud = self.cfg.get("hud", {})
        ov = Toggle(bool(self.cfg.get("overlay", True)), "Show Dynamic Island")
        ov.toggled.connect(lambda on: self.set(overlay=on))
        add(setting_row("Show Dynamic Island", "Top-centre by default. Drag when active. Ctrl+Alt+H hides or shows it.", ov))
        fc = Toggle(bool(hud.get("face")), "Face")
        add(setting_row("Face", "A tiny face instead of the status symbol. It blinks, looks towards the "
                                "pointer, reacts to what's being said, and moves its mouth when it talks.", fc))
        fs = FaceCombo(hud.get("face_style"))
        fs.setAccessibleName("Face style")
        prev = FacePreview(fs.currentData())
        fs.hovered.connect(prev.set_style)                       # hovering a style previews it
        fs.closed.connect(lambda: prev.set_style(fs.currentData()))
        fs.currentIndexChanged.connect(lambda i: (self.set(hud={"face_style": fs.itemData(i)}),
                                                  prev.set_style(fs.itemData(i))))
        pick = QWidget()
        pl = QHBoxLayout(pick)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(12)
        pl.addWidget(prev)
        pl.addWidget(fs)
        fs_row = add(setting_row("Face style", "Pixel faces (Classic, LED, Big eyes, Dot eyes, Visor, Cat) or drawn "
                                               "ones (Soft, Line art, Orb, Eyes only, Halo, Screen, Level bars, "
                                               "Text). Hover one to preview it; it changes on the pill straight "
                                               "away.", pick))
        fs_row.setVisible(bool(hud.get("face")))
        fc.toggled.connect(lambda on: (self.set(hud={"face": on}), fs_row.setVisible(on)))
        rm = Toggle(bool(hud.get("reduce_motion")), "Reduce motion")
        rm.toggled.connect(lambda on: self.set(hud={"reduce_motion": on}))
        add(setting_row("Reduce motion", "No pulsing or spinning on the pill, and switches in this app snap instead of sliding.", rm))
        section("Dynamic Island", advanced=True)
        fl = Toggle(bool(hud.get("follow_cursor")), "Follow the cursor")
        fl.toggled.connect(lambda on: self.set(hud={"follow_cursor": on}))
        add(setting_row("Follow the cursor", "The pill stays next to the mouse pointer wherever it goes, so it's "
                                             "always where you're looking. Off: it stays where you put it.", fl))
        rp = Toggle(bool(hud.get("remember_position", True)), "Remember where I put it")
        rp.toggled.connect(lambda on: self.set(hud={"remember_position": on}))
        add(setting_row("Remember where I put it", "Drag the pill anywhere; it comes back there next time.", rp))
        reset = QPushButton("Reset")
        reset.setObjectName("secondary")
        reset.clicked.connect(lambda: self.set(hud={"position": None}))
        add(setting_row("Pill position", "Put it back at the bottom centre.", reset))

        section("Keyboard shortcuts")
        self._hotkey_rows(add)

        # Safety ---------------------------------------------------------------
        section("Safety", advanced=True)
        cs = QComboBox()
        for sec in (30, 60, 90, 120):
            cs.addItem(f"{sec} seconds", float(sec))
        cur_s = float(self.cfg.get("confirm_seconds", 90))
        if cs.findData(cur_s) < 0:
            cs.addItem(f"{cur_s:g} seconds", cur_s)
        cs.setCurrentIndex(cs.findData(cur_s))
        cs.currentIndexChanged.connect(lambda i: self.set(confirm_seconds=float(cs.itemData(i))))
        add(setting_row("Approval timeout", "Choose Approve on the pill for each protected action. "
                        "Deny, Stop or no answer cancels it.", cs))
        rv = Toggle(self.cfg.get("guard_model") != "", "Second-opinion check")
        rv.toggled.connect(lambda on: self.set(guard_model=None if on else ""))
        add(setting_row("Second-opinion check", "A separate model call can reject risky actions. "
                                                "Your approval is still required.", rv))

        # Privacy --------------------------------------------------------------
        section("Privacy", advanced=True)
        tr = Toggle(bool(self.cfg.get("transcripts", True)), "Keep transcripts")
        tr.toggled.connect(lambda on: self.set(transcripts=on))
        add(setting_row("Keep transcripts", "A text record of each session, shown in History. "
                                            "Screens and audio are never saved.", tr))

        # Beta -------------------------------------------------------------------
        section("Beta")
        lay.addSpacing(6)
        note = label("Early features. They may change, and may not work everywhere yet.", "hint")
        lay.addWidget(note)
        from . import background
        beta = self.cfg.get("beta") or {}
        bg_ok, bg_why = background.available()
        bgt = Toggle(bool(beta.get("background")) and bg_ok, "Background mode")
        bgt.setEnabled(bg_ok)
        bgt.toggled.connect(lambda on: self.set(beta={"background": on}))
        add(setting_row("Background mode",
                        "AGENT ZADDY works on its own invisible screen with its own browser, so you keep your mouse, "
                        "keyboard and screen. Watch it on the Run page. "
                        + ("Stop it with the Stop button: Esc Esc can't reach that screen." if bg_ok
                           else f"Not available here: {bg_why}."), bgt))
        bgp = Toggle(bool(beta.get("background_pill")), "Show the pill in background mode")
        bgp.setEnabled(bg_ok)
        bgp.toggled.connect(lambda on: self.set(beta={"background_pill": on}))
        add(setting_row("Show the pill in background mode",
                        "Off: background work stays out of sight (the Run page shows it). On: the pill shows on "
                        "your screen what it's doing, with Stop and Resume.", bgp))
        signin = QPushButton("Open")
        signin.setObjectName("secondary")
        signin.setCursor(Qt.PointingHandCursor)
        signin.setEnabled(bg_ok)
        signin.clicked.connect(self._background_sign_in)
        add(setting_row("Sign in to the background browser",
                        "Opens the background browser on your screen, so you can sign in to sites it should use. "
                        "Close it when you're done.", signin))

        mem = Toggle(bool(beta.get("memory")), "Memory")
        mem.toggled.connect(lambda on: self.set(beta={"memory": on}))
        add(setting_row("Memory", "AGENT ZADDY learns about you as you use it (your name, the apps and sites you "
                                  "use, how you like things done) and remembers it next time. Stored only on this "
                                  "computer. Never passwords, codes or card numbers.", mem))
        mw2 = QWidget()
        ml2 = QHBoxLayout(mw2)
        ml2.setContentsMargins(0, 0, 0, 0)
        ml2.setSpacing(8)
        view = QPushButton("View and edit")
        view.setObjectName("secondary")
        view.setCursor(Qt.PointingHandCursor)
        view.clicked.connect(self._edit_memory)
        forget = QPushButton("Forget everything")
        forget.setObjectName("danger")
        forget.setCursor(Qt.PointingHandCursor)
        forget.clicked.connect(self._forget_memory)
        ml2.addWidget(view)
        ml2.addWidget(forget)
        self.mem_row = SettingRow("What it knows about you", "Nothing yet.", mw2)
        add(self.mem_row)
        self._memory_hint()

        self.sched_list = QListWidget()
        self.sched_list.setObjectName("schedules")
        self.sched_list.setFixedHeight(92)
        self.sched_list.setWordWrap(True)
        self.sched_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sched_list.setAccessibleName("Scheduled check-ins")
        rm = QPushButton("Remove")
        rm.setObjectName("danger")
        rm.setCursor(Qt.PointingHandCursor)
        rm.clicked.connect(self._remove_schedule)
        sched_row = SettingRow("Check-ins and schedules",
                               "Ask for things later or on repeat (\"every morning at 9, check my calendar\"). "
                               "They run while AGENT ZADDY is open. Select one to remove it.", rm)
        box = add(sched_row)
        box.layout().insertWidget(1, self.sched_list)
        box.layout().insertSpacing(2, 12)
        idle = Toggle(bool(beta.get("wait_for_idle", True)), "Wait until I'm away")
        idle.toggled.connect(lambda on: self.set(beta={"wait_for_idle": on}))
        add(setting_row("Don't start while I'm using the computer",
                        "A check-in or schedule that comes due while you're using the mouse or keyboard waits until "
                        "you've left them alone for 30 seconds. Just watching doesn't count. Not needed in "
                        "background mode.", idle))
        self._refresh_schedules()

        wt = Toggle(bool(beta.get("windows")), "Windows")
        wt.toggled.connect(lambda on: self.set(beta={"windows": on}))
        add(setting_row("Windows",
                        "AGENT ZADDY can show results in a window of its own (a table of prices, a chart, a "
                        "summary to keep), written in Python. If the code could change files, run programs or "
                        "go online, you must approve the action first.", wt))
        from . import camera as _camera
        cam_ok, cam_why = _camera.available()
        ct = Toggle(bool(self.cfg.get("camera")) and cam_ok, "Camera")
        ct.setEnabled(cam_ok)
        ct.toggled.connect(lambda on: self.set(camera=on))
        add(setting_row("Camera",
                        "AGENT ZADDY may look through your webcam when it helps (\u201cwhat am I holding up?\u201d, "
                        "\u201cread this card\u201d). It takes one picture at a time, only when needed, and says "
                        "so on the pill. Pictures are never saved." + ("" if cam_ok else f" {cam_why}."), ct))
        cdev = QLineEdit(str(self.cfg.get("camera_device") or ""))
        cdev.setPlaceholderText("first camera")
        cdev.setFixedWidth(160)
        cdev.setAccessibleName("Camera device")
        cdev.editingFinished.connect(lambda: self.set(camera_device=cdev.text().strip()))
        add(setting_row("Which camera", "Leave empty for the first camera, or type 1, 2… for another.", cdev))

        # Plugins ------------------------------------------------------------------
        section("Plugins", advanced=True)
        pw = QWidget()
        pl = QHBoxLayout(pw)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(8)
        for text, fn in (("Open folder", self._open_plugins), ("Add example", self._add_example_plugin)):
            b = QPushButton(text)
            b.setObjectName("secondary")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            pl.addWidget(b)
        add(setting_row("Add actions with plugins",
                        "A plugin is a small Python file in the plugins folder that gives AGENT ZADDY a new action "
                        "(look something up, call an API, control an app). Plugins run with your permissions: "
                        "only turn on ones you trust. Changes apply straight away.", pw))
        self.plugin_box = QWidget()
        self.plugin_lay = QVBoxLayout(self.plugin_box)
        self.plugin_lay.setContentsMargins(0, 0, 0, 0)
        self.plugin_lay.setSpacing(0)
        target["lay"].addWidget(self.plugin_box)
        self._refresh_plugins()
        section("MCP", advanced=True)
        self._mcp_rows(add)

        # Updates ------------------------------------------------------------------
        section("Updates")
        from . import __version__, update
        uw = QWidget()
        ul = QHBoxLayout(uw)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(8)
        self.update_btn = QPushButton("Check now")
        self.update_btn.setObjectName("secondary")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.clicked.connect(self._update_clicked)
        ul.addWidget(self.update_btn)
        how = ("Downloaded app: installs the new version and restarts." if update.frozen() else
               "Running from source: pulls the latest code with git.")
        self.update_title = SettingRow(f"AGENT ZADDY {__version__}", how, uw)
        add(self.update_title)
        self.update_info = None
        au = Toggle(bool((self.cfg.get("updates") or {}).get("auto_check", True)), "Check automatically")
        au.toggled.connect(lambda on: self.set(updates={"auto_check": on}))
        add(setting_row("Check for updates automatically", "Once a day, when the app opens.", au))
        lay.addStretch(1)
        alay.addStretch(1)

    _models_ready = Signal(str, list)
    _update_ready = Signal(object, str)          # (info or None, error)
    _update_progress = Signal(float)

    # beta -----------------------------------------------------------------------
    def _background_sign_in(self):
        from . import background
        if background.browser_in_use():
            QMessageBox.information(self, "AGENT ZADDY", "The background browser is open in a background task. "
                                                      "Stop that task first, then try again.")
            return
        try:
            background.sign_in_browser()
        except Exception as e:
            QMessageBox.warning(self, "AGENT ZADDY", f"Couldn't open the browser: {e}")

    def _memory_hint(self):
        from . import memory
        n = len(memory.load())
        hint = self.mem_row.findChildren(QLabel, "hint")
        if hint:
            hint[0].setText(f"{n} fact{'s' if n != 1 else ''} saved." if n else "Nothing yet.")

    def _edit_memory(self):
        from . import memory
        d = QDialog(self)
        d.setWindowTitle("What AGENT ZADDY knows about you")
        d.resize(560, 420)
        v = QVBoxLayout(d)
        v.addWidget(label("One fact per line. Delete a line to make AGENT ZADDY forget it.", "muted"))
        ed = QPlainTextEdit("\n".join(memory.load()))
        ed.setObjectName("prompt")
        v.addWidget(ed, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(d.reject)
        ok = QPushButton("Save")
        ok.setObjectName("primary")
        ok.clicked.connect(d.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        v.addLayout(row)
        if d.exec():
            facts = [ln.strip().lstrip("-").strip() for ln in ed.toPlainText().splitlines()]
            memory.save([f for f in facts if f])
            self._memory_hint()
            self._flash("Saved")

    def _forget_memory(self):
        from . import memory
        if QMessageBox.question(self, "AGENT ZADDY", "Forget everything AGENT ZADDY has learned about you?") \
                == QMessageBox.Yes:
            memory.clear()
            self._memory_hint()
            self._flash("Forgotten")

    def _refresh_schedules(self):
        from . import schedule
        self.sched_list.clear()
        items = sorted(schedule.load(), key=lambda i: i["next"])
        for i in items:
            it = QListWidgetItem(schedule.describe(i))
            it.setData(Qt.UserRole, i["id"])
            self.sched_list.addItem(it)
        if not items:
            it = QListWidgetItem("Nothing scheduled.")
            it.setFlags(Qt.NoItemFlags)
            self.sched_list.addItem(it)

    def _remove_schedule(self):
        from . import schedule
        it = self.sched_list.currentItem()
        if not (it and it.data(Qt.UserRole)):
            self._flash("Select one to remove")
            return
        if QMessageBox.question(self, "AGENT ZADDY", f"Remove this schedule?\n\n{it.text()}") != QMessageBox.Yes:
            return
        if it and it.data(Qt.UserRole):
            schedule.remove(it.data(Qt.UserRole))
            self._refresh_schedules()
            self._flash("Removed")

    # plugins ----------------------------------------------------------------------
    def _refresh_plugins(self):
        from . import plugins
        while self.plugin_lay.count():
            w = self.plugin_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        found = plugins.discover()
        if not found:
            empty = label("No plugins yet. Put a .py file in the plugins folder, or click Add example.", "muted")
            empty.setWordWrap(True)
            empty.setContentsMargins(0, 14, 0, 14)
            self.plugin_lay.addWidget(empty)
            return
        for pg in found:
            t = Toggle(pg.enabled, f"Use the {pg.name} plugin")
            t.toggled.connect(lambda on, pid=pg.id, tg=t: self._toggle_plugin(pid, on, tg))
            where = pg.path if pg.id.startswith("pkg:") else Path(pg.path).name
            row = setting_row(pg.name, f"{pg.description or 'No description.'}  ({where})", t)
            self.plugin_lay.addWidget(row)
            self.plugin_lay.addWidget(rule())

    def _toggle_plugin(self, pid: str, on: bool, toggle):
        if on and not config.load().get("plugins_ok"):
            from PySide6.QtWidgets import QMessageBox
            r = QMessageBox.question(self, "Turn on a plugin?",
                                     "A plugin is a program: it runs on this computer with your permissions and "
                                     "can read your files. Only turn on plugins you wrote or trust.\n\nTurn it on?")
            if r != QMessageBox.Yes:
                toggle.blockSignals(True)
                toggle.setChecked(False)
                toggle.blockSignals(False)
                return
            self.set(plugins_ok=True)
        self.set(plugins={pid: on})

    def _open_plugins(self):
        from PySide6.QtGui import QDesktopServices
        from . import plugins
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(plugins.folder())))

    def _add_example_plugin(self):
        from . import plugins
        plugins.write_example()
        self._refresh_plugins()

    def showEvent(self, e):
        self._refresh_plugins()
        self._refresh_schedules()
        self._memory_hint()
        super().showEvent(e)

    # updates --------------------------------------------------------------------
    def check_updates(self, quiet: bool = False):
        import threading
        from . import update
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Checking…")

        def go():
            try:
                self._update_ready.emit(update.check(), "quiet" if quiet else "")
            except Exception as e:
                self._update_ready.emit(None, ("quiet:" if quiet else "") + str(e)[:200])
        threading.Thread(target=go, daemon=True).start()

    def _on_update(self, info, err):
        from . import update
        self.update_btn.setEnabled(True)
        hint = self.update_title.findChildren(QLabel, "hint")
        if info is None:
            self.update_btn.setText("Check now")
            if not err.startswith("quiet") and hint:
                hint[0].setText(f"Couldn't check: {err}")
            return
        config.update(updates={"last_check": time.time()})
        self.update_info = info
        if info["newer"]:
            self.update_btn.setText(f"Install {info['latest']}")
            self.update_btn.setObjectName("primary")
            self.update_btn.style().unpolish(self.update_btn)
            self.update_btn.style().polish(self.update_btn)
            if hint:
                hint[0].setText(f"Version {info['latest']} is available." +
                                ("" if update.frozen() else " Installs with git pull."))
            win = self.window()
            if hasattr(win, "show_update_badge"):
                win.show_update_badge(info["latest"])
        else:
            self.update_btn.setText("Check now")
            if hint and err != "quiet":
                hint[0].setText(f"You have the latest version ({info['current']}).")

    def _update_clicked(self):
        info = self.update_info
        if not info or not info.get("newer"):
            self.check_updates()
            return
        from . import update
        if not update.frozen():
            try:
                msg = update.update_source()
            except Exception as e:
                QMessageBox.warning(self, "AGENT ZADDY", f"Couldn't update: {e}")
                return
            QMessageBox.information(self, "AGENT ZADDY", f"Updated ({msg}). Restart AGENT ZADDY to use it.")
            return
        if update.managed_install():            # AppImage / .deb: get the new installer from the release page
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(info.get("url") or f"https://github.com/{update.REPO}/releases/latest"))
            return
        import threading
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Downloading…")

        def go():
            try:
                exe = update.download_and_stage(info, progress=self._update_progress.emit)
                self._update_ready.emit({"staged": str(exe)}, "")
            except Exception as e:
                self._update_ready.emit(None, f"update failed: {e}")
        threading.Thread(target=go, daemon=True).start()

    def _on_progress(self, f):
        self.update_btn.setText(f"Downloading… {int(f * 100)}%")

    def _on_update_any(self, info, err):
        if info and "staged" in info:
            from pathlib import Path as _P
            from . import update
            self.update_btn.setText("Restarting…")
            update.restart_into(_P(info["staged"]))
            QApplication.instance().quit()
            return
        if info is None and err.startswith("update failed"):
            self.update_btn.setEnabled(True)
            self.update_btn.setText("Try again")
            QMessageBox.warning(self, "AGENT ZADDY", err)
            return
        self._on_update(info, err)

    @staticmethod
    def _provider_of(model_id: str) -> str:
        from .model import split_model
        return split_model(model_id)[0]

    def _prov(self) -> str:
        return self.provider.currentData()

    def _full_id(self, name: str) -> str:
        prov = self._prov()
        return name if prov == "openrouter" else f"{prov}:{name}"

    def _provider_changed(self, *_, keep_model: bool = False):
        from .model import PROVIDERS, provider_url
        prov = self._prov()
        label_, base, key_env, local = PROVIDERS.get(prov, ("Claude Code", "", None, False))
        needs_key = prov != "claude-code" and key_env is not None
        self.key_box.setVisible(needs_key)
        if needs_key:
            self.key_title.setText("API key" if prov == "local" else f"{label_} key")
            self.key.clear()
            self.key.setPlaceholderText("saved" if config.api_key(prov) else
                                        ("optional" if local else "paste your key"))
        self.url_box.setVisible(local)
        if local:
            self.url.setPlaceholderText(base)
            self.url.setText((self.cfg.get("servers") or {}).get(prov, ""))
        self.refresh.setVisible(prov != "claude-code")
        self._load_models(keep_model=keep_model)

    def _presets(self, prov: str) -> list[tuple[str, str]]:
        if prov == "claude-code":
            return CLAUDE_CODE_MODELS
        if prov == "ollama":
            return [("qwen2.5vl:7b", "Qwen 2.5 VL · 7B")]
        if prov == "anthropic":
            return ANTHROPIC_MODELS
        if prov == "openrouter":
            return [(m, f"{n} ({note})") for m, n, note in OPENROUTER_PRESETS]
        return []

    def _load_models(self, force: bool = False, keep_model: bool = False):
        prov = self._prov()
        self._keep = keep_model
        self._fill_models(prov, self._model_cache.get(prov, []))
        if prov == "claude-code" or (prov in self._model_cache and not force):
            return
        self.model.setPlaceholderText("Looking for models…")
        config.export_keys()

        def work():
            from .model import list_models
            names = list_models(prov)
            if prov == "openrouter":            # only models that can see the screen
                names = _openrouter_vision() or [n for n in names if n.endswith(":free")]
            if prov == "gemini":
                names = [n.removeprefix("models/") for n in names]
            self._models_ready.emit(prov, names)
        import threading
        threading.Thread(target=work, daemon=True).start()

    def _fill_models(self, prov: str, names: list):
        if prov != self._prov():
            return
        if names:
            self._model_cache[prov] = names
        cur = self.cfg.get("model") or ""
        self.model.blockSignals(True)
        self.model.clear()
        seen = set()
        for mid, text in self._presets(prov):
            self.model.addItem(text, self._full_id(mid))
            seen.add(mid)
        if self.model.count() and names:
            self.model.insertSeparator(self.model.count())
        for n in names:
            if n not in seen:
                self.model.addItem(n, self._full_id(n))
        if self._provider_of(cur) == prov and self.model.findData(cur) < 0 and cur:
            self.model.addItem(cur.split(":", 1)[1] if prov != "openrouter" else cur, cur)
        self.model.insertSeparator(self.model.count())
        self.model.addItem("Other…", "__other__")
        i = self.model.findData(cur)
        self.model.setCurrentIndex(i if i >= 0 else 0)
        self.model.blockSignals(False)
        if not self.model.count() or self.model.currentData() == "__other__":
            self.model.setPlaceholderText("No models found")
        from .model import PROVIDERS
        local = PROVIDERS.get(prov, ("", "", None, False))[3]
        if local and prov not in self._model_cache:
            self.model.setToolTip("No server answered. Start it, check the address, then click Refresh.")
        else:
            self.model.setToolTip("")
        if not self._keep and self._provider_of(cur) != prov and self.model.currentData() not in (None, "__other__"):
            self.set(model=self.model.currentData())   # switching provider picks its first model
        self._keep = False

    def _model_picked(self, i: int):
        mid = self.model.itemData(i)
        if mid == "__other__":
            text, ok = QInputDialog.getText(self, "Model id", "Type the model id exactly as the provider names it:")
            text = text.strip()
            if ok and text:
                full = self._full_id(text)
                self.model.blockSignals(True)
                self.model.insertItem(0, text, full)
                self.model.setCurrentIndex(0)
                self.model.blockSignals(False)
                self.set(model=full)
            else:
                self.model.setCurrentIndex(max(0, self.model.findData(self.cfg.get("model"))))
            return
        if mid:
            self.set(model=mid)

    def _save_url(self):
        servers = dict(self.cfg.get("servers") or {})
        url = self.url.text().strip().rstrip("/")
        if url:
            servers[self._prov()] = url
        else:
            servers.pop(self._prov(), None)
        self.cfg = config.load()
        self.cfg["servers"] = servers
        try:
            config.save(self.cfg)
        except OSError as e:
            self._flash(f"Couldn't save: {e}")
            return
        self._flash("Saved")
        self._load_models(force=True, keep_model=True)

    def _save_key(self):
        prov = self._prov()
        config.set_api_key(prov, self.key.text().strip())
        self.key.clear()
        has = bool(config.api_key(prov))
        self.key.setPlaceholderText("saved" if has else "paste your key")
        self._flash("Key saved" if has else "Key removed")
        if has:
            self._load_models(force=True, keep_model=True)

    def set(self, **changes):
        try:
            self.cfg = config.update(**changes)
        except OSError as e:
            self._flash(f"Couldn't save: {e}")
            return
        self._flash("Saved")

    def _flash(self, text):
        self._anims = []
        for lbl, fade in ((self.saved, self._fade), (self.saved_adv, self._fade_adv)):   # both pages
            lbl.setText(text)
            fade.setOpacity(1.0)
            if reduce_motion():                  # no fade: show, then clear
                QTimer.singleShot(1400, lambda f=fade: f.setOpacity(0.0))
                continue
            a = QPropertyAnimation(fade, b"opacity", self)
            a.setDuration(1400)
            a.setKeyValueAt(0.0, 1.0)
            a.setKeyValueAt(0.7, 1.0)
            a.setKeyValueAt(1.0, 0.0)
            a.start()
            self._anims.append(a)

    # voices and wake word ------------------------------------------------------------
    def _voice_rows(self, add):
        from . import tts
        vc = QComboBox()
        vc.setAccessibleName("Voice")
        for key, text in tts.VOICES:
            vc.addItem(text, key)
        vc.setCurrentIndex(max(0, vc.findData(self.cfg.get("tts_voice") or tts.DEFAULT)))
        vc.currentIndexChanged.connect(lambda i: self.set(tts_voice=vc.itemData(i)))
        add(setting_row("Voice", "How it sounds when it talks back. Piper voices are about 60 MB each and Kokoro "
                                 "about 120 MB in all, downloaded once the first time you use them; until then it "
                                 "uses the system voice. All of them run on this computer.", vc))
        ww = Toggle(bool(self.cfg.get("wake_word")), "Wake word")
        ww.toggled.connect(lambda on: self.set(wake_word=on))
        add(setting_row("Wake word: \u201cHey Zaddy\u201d",
                        "Only respond when you start with \u201cHey Zaddy\u201d (\u201cHey Zaddy, open my email\u201d), "
                        "or say \u201cHey Zaddy\u201d and then your request. Everything else you say is ignored. "
                        "Detected on this computer.", ww))

    # keyboard shortcuts --------------------------------------------------------------
    def _hotkey_rows(self, add):
        from . import hotkeys
        saved = dict(self.cfg.get("hotkeys") or {})
        rows, edits = {}, {}

        def refresh():
            bad = hotkeys.clashes(self.cfg.get("hotkeys") or {})
            for a, (_, hint, _) in hotkeys.ACTIONS.items():
                rows[a].set_hint(f"{hint}  \u2014  Won't work: {bad[a]}" if a in bad else hint)

        def changed(action, combo):
            self.set(hotkeys={action: combo})
            refresh()

        for action, (title, hint, default) in hotkeys.ACTIONS.items():
            ed = ShortcutEdit(saved.get(action, default))
            ed.changed.connect(lambda c, a=action: changed(a, c))
            edits[action] = ed
            rows[action] = setting_row(title, hint, ed)
            add(rows[action])

        def reset():
            self.set(hotkeys=dict(hotkeys.DEFAULTS))
            for a, ed in edits.items():
                ed.combo = hotkeys.DEFAULTS[a]
                ed._show()
            refresh()
        rb = QPushButton("Reset")
        rb.setObjectName("secondary")
        rb.clicked.connect(reset)
        note = ("They work in any app while AGENT ZADDY is running. Click one, then press the new keys; "
                "Backspace turns it off.")
        if sys.platform == "darwin":
            note += " macOS needs the Accessibility permission (the same one it uses to control the Mac)."
        elif os.environ.get("WAYLAND_DISPLAY"):
            note += " On Wayland they only work while an X11 app has focus; X11 sessions are fine."
        add(setting_row("Reset shortcuts", note, rb))
        refresh()

    # MCP -----------------------------------------------------------------------------
    def _mcp_rows(self, add):
        b = QPushButton("Edit")
        b.setObjectName("secondary")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self._edit_mcp)
        self.mcp_row = SettingRow("MCP servers", "", b)
        add(self.mcp_row)
        self._mcp_hint()
        from . import update
        cmd = (f'claude mcp add agent-zaddy -- "{sys.executable}" cli mcp' if update.frozen()
               else "claude mcp add agent-zaddy -- agent-zaddy mcp")
        cp = QPushButton("Copy command")
        cp.setObjectName("secondary")
        cp.setCursor(Qt.PointingHandCursor)
        cp.clicked.connect(lambda: (QApplication.clipboard().setText(cmd), self._flash("Copied")))
        add(setting_row("Use AGENT ZADDY from other agents",
                        f"Claude Code, Cursor or Claude Desktop can ask AGENT ZADDY to do things on your screen. "
                        f"For Claude Code run: {cmd}", cp))

    def _mcp_hint(self):
        servers = self.cfg.get("mcp_servers") or {}
        on = [n for n, v in servers.items() if isinstance(v, dict) and not v.get("disabled")]
        self.mcp_row.set_hint(
            ("Connected at the start of each task: " + ", ".join(on) + ". ") if on else
            "Give AGENT ZADDY tools from MCP servers (GitHub, a database, your notes…). Paste the same "
            "\"mcpServers\" JSON that Claude Desktop or Cursor use. A server is a program on this computer: only "
            "add ones you trust.")

    def _edit_mcp(self):
        import json as _json
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPlainTextEdit
        d = QDialog(self)
        d.setWindowTitle("MCP servers")
        d.resize(620, 460)
        v = QVBoxLayout(d)
        v.addWidget(label('One entry per server: a command to start it, its arguments, and any environment '
                          'variables. Add "disabled": true to switch one off.', "muted"))
        ed = QPlainTextEdit()
        ed.setAccessibleName("MCP servers JSON")
        cur = self.cfg.get("mcp_servers") or {}
        example = {"filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem",
                                                             str(Path.home() / "Documents")]}}
        ed.setPlainText(_json.dumps({"mcpServers": cur or example}, indent=2))
        v.addWidget(ed, 1)
        err = label("", "muted")
        v.addWidget(err)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        v.addWidget(bb)
        bb.rejected.connect(d.reject)

        def save():
            try:
                data = _json.loads(ed.toPlainText() or "{}")
                servers = data.get("mcpServers", data) if isinstance(data, dict) else None
                if not isinstance(servers, dict) or not all(isinstance(x, dict) and x.get("command")
                                                            for x in servers.values()):
                    raise ValueError('each server needs a "command"')
            except ValueError as e:
                err.setText(f"Not saved: {e}")
                return
            cfg = config.load()
            cfg["mcp_servers"] = servers                # replace, so deleted servers really go
            config.save(cfg)
            self.cfg = cfg
            self._mcp_hint()
            self._flash("Saved")
            d.accept()
        bb.accepted.connect(save)
        d.exec()

    def _on_advanced_shown(self):
        self._refresh_plugins()


# ------------------------------------------------------------------------------------- window
SAMPLE_TASK = "Open Notepad and type exactly once: Hello from AGENT ZADDY."


class WelcomePage(QWidget):
    """First-run onboarding: what AGENT ZADDY does, how you stay in control, a model, a first task."""

    STEPS = 3

    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(56, 48, 56, 36)
        lay.setSpacing(0)
        self.dots = label("", "hint")
        self.dots.setAccessibleName("Step")
        lay.addWidget(self.dots)
        lay.addSpacing(14)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        # 1 · what it is ---------------------------------------------------------
        a = self._step("Welcome to AGENT ZADDY",
                       "Tell it what you want done, by typing or talking. It watches your screen and uses "
                       "the mouse and keyboard to do it, a few actions at a time.")
        self._points(a, [
            ("Watch it work", "A small pill at the top of the screen shows what it's doing."),
            ("Runs on your computer", "Screens go only to the model you choose. Speech is transcribed locally."),
            ("Works anywhere on the desktop", "Any app or website, not only a browser."),
        ])
        # 2 · staying in control -----------------------------------------------------
        b = self._step("You're always in control",
                       "AGENT ZADDY shares your mouse and keyboard, so it gives way to you.")
        self._points(b, [
            ("Move the mouse to pause", "It waits while you use the computer and carries on when you stop."),
            ("Esc Esc stops it", "Press Esc twice, anywhere, or click Stop on the pill."),
            ("You decide", "Choose Approve or Deny on the pill. No answer cancels the action."),
        ])
        # 3 · model and a first task ------------------------------------------------------
        c = self._step("Try a first task", "")
        self.model_line = label("", "muted")
        self.model_line.setWordWrap(True)
        c.addWidget(self.model_line)
        c.addSpacing(18)
        card = QFrame()
        card.setObjectName("sample")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(6)
        cl.addWidget(label("SAMPLE TASK", "h2"))
        task = label(f"\u201c{SAMPLE_TASK.split(' (')[0]}\u201d")
        task.setStyleSheet("font-size: 12pt; font-weight: 600;")
        task.setWordWrap(True)
        cl.addWidget(task)
        cl.addWidget(label("Watch for the sentence in a new document. Leave it unsaved.", "hint"))
        cl.itemAt(2).widget().setWordWrap(True)
        c.addWidget(card)
        c.addStretch(1)

        nav = QHBoxLayout()
        self.skip = QPushButton("Skip")
        self.skip.setObjectName("link")
        self.skip.setCursor(Qt.PointingHandCursor)
        self.skip.clicked.connect(self.finish)
        self.back = QPushButton("Back")
        self.back.setObjectName("secondary")
        self.back.setCursor(Qt.PointingHandCursor)
        self.back.clicked.connect(lambda: self.show_step(self.stack.currentIndex() - 1))
        self.next = QPushButton("Next")
        self.next.setObjectName("primary")
        self.next.setCursor(Qt.PointingHandCursor)
        self.next.setDefault(True)
        self.next.clicked.connect(self._next)
        nav.addWidget(self.skip)
        nav.addStretch(1)
        nav.addWidget(self.back)
        nav.addSpacing(8)
        nav.addWidget(self.next)
        lay.addLayout(nav)
        self.show_step(0)

    def _step(self, title: str, intro: str) -> QVBoxLayout:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addWidget(label(title, "h1"))
        if intro:
            t = label(intro, "muted")
            t.setWordWrap(True)
            v.addWidget(t)
        v.addSpacing(18)
        self.stack.addWidget(w)
        return v

    @staticmethod
    def _points(v: QVBoxLayout, items):
        for head, text in items:
            row = QVBoxLayout()
            row.setSpacing(2)
            h = label(head)
            h.setStyleSheet("font-weight: 600;")
            t = label(text, "hint")
            t.setWordWrap(True)
            row.addWidget(h)
            row.addWidget(t)
            v.addLayout(row)
            v.addSpacing(14)
        v.addStretch(1)

    def show_step(self, i: int):
        i = max(0, min(self.STEPS - 1, i))
        self.stack.setCurrentIndex(i)
        self.dots.setText(f"STEP {i + 1} OF {self.STEPS}")
        self.back.setVisible(i > 0)
        last = i == self.STEPS - 1
        self.next.setText("Try it" if last else "Next")
        self.skip.setText("Not now" if last else "Skip")
        if last:
            text, self.ready = self._model_status()
            self.model_line.setText(text)
            self.next.setText("Try it" if self.ready else "Add a key")
        self.next.setFocus()

    @staticmethod
    def _model_status() -> tuple[str, bool]:
        """(what to tell the user, ready to run)."""
        import shutil
        model = config.load().get("model") or ""
        if model.startswith("claude-code"):
            ok = shutil.which("claude") is not None
            return (f"Model: {model}. " + ("Claude Code is installed, so you're ready." if ok else
                    "Install Claude Code first, or pick another model in Settings.")), ok
        from .model import PROVIDERS, split_model
        prov = split_model(model or "x")[0] if model else "openrouter"
        label_, _, env, local = PROVIDERS.get(prov, ("", "", None, False))
        if prov == "ollama":
            return f"Start Ollama and run ollama pull {model.split(':', 1)[1]} before trying this task.", True
        if local or config.api_key(prov) or (env and os.environ.get(env)):
            return f"Model: {model or 'the default'}. You're ready.", True
        art = "an" if label_[:1].lower() in "aeiou" else "a"
        return (f"Model: {model or 'the default (OpenRouter)'}. It needs {art} {label_} API key first: "
                f"add one in Settings, then press Start.", False)

    def _next(self):
        i = self.stack.currentIndex()
        if i < self.STEPS - 1:
            self.show_step(i + 1)
            return
        self.finish(sample=True)

    def finish(self, sample: bool = False):
        config.update(app={"onboarded": True})
        self.win.end_onboarding()
        if sample:
            self.win.run.prompt.setPlainText(SAMPLE_TASK)
            if getattr(self, "ready", True):
                self.win.run.start()
            else:
                self.win.go(2)                # Settings, to add a key; the task waits on Run


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AGENT ZADDY")
        self.setWindowIcon(app_icon())
        self.resize(980, 660)
        self.setMinimumSize(760, 520)
        root = QWidget()
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(222)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 22, 16, 18)
        sl.setSpacing(4)
        mark = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(22, 22))
        mark.addWidget(icon)
        mark.addSpacing(6)
        mark.addWidget(label("AGENT ZADDY", "wordmark"), 1)
        sl.addLayout(mark)
        sl.addSpacing(22)

        self.pages = QStackedWidget()
        self.run = RunPage(self)
        self.history = HistoryPage()
        self.settings = SettingsPage()
        self.nav = QButtonGroup(self)
        for i, (name, page, key) in enumerate([("Run", self.run, "Ctrl+1"), ("History", self.history, "Ctrl+2"),
                                                ("Settings", self.settings, "Ctrl+3"),
                                                ("Advanced", self.settings.advanced_page, "Ctrl+4")]):
            self.pages.addWidget(page)
            b = QPushButton(name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(key)
            b.clicked.connect(lambda _=False, i=i: self.go(i))
            QShortcut(QKeySequence(key), self, activated=lambda i=i: self.go(i))
            self.nav.addButton(b, i)
            sl.addWidget(b)
        sl.addStretch(1)
        self.update_badge = QPushButton("")
        self.update_badge.setObjectName("link")
        self.update_badge.setCursor(Qt.PointingHandCursor)
        self.update_badge.setVisible(False)
        self.update_badge.clicked.connect(lambda: self.go(2))
        sl.addWidget(self.update_badge)
        sl.addWidget(label("Esc Esc stops AGENT ZADDY anywhere.", "hint"))
        self.welcome = WelcomePage(self)
        self.welcome.ready = True
        self.pages.addWidget(self.welcome)
        self.side = side
        h.addWidget(side)
        h.addWidget(self.pages, 1)
        for combo in self.findChildren(QComboBox):   # a plain list view, so the item styles apply
            view = QListView(combo)
            view.setMouseTracking(True)
            combo.setView(view)
        self._restore()
        QTimer.singleShot(4000, self._auto_check_updates)

    def _restore(self):
        """Come back the way you left it: window size and place, page, unsent request."""
        st = config.load().get("app") or {}
        geo = st.get("geometry")
        if geo:
            from PySide6.QtCore import QByteArray
            self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))
        if st.get("draft"):
            self.run.prompt.setPlainText(st["draft"])
        page = st.get("page") or 0
        self.go(page if page in (0, 1, 2, 3) else 0)
        if not st.get("onboarded"):
            self.start_onboarding()

    def show_update_badge(self, version: str):
        self.update_badge.setText(f"Update available: {version}")
        self.update_badge.setVisible(True)

    def _auto_check_updates(self):
        up = config.load().get("updates") or {}
        if up.get("auto_check", True) and time.time() - float(up.get("last_check") or 0) > 20 * 3600:
            self.settings.check_updates(quiet=True)

    def start_onboarding(self):
        self.side.setVisible(False)
        self.welcome.show_step(0)
        self.pages.setCurrentWidget(self.welcome)

    def end_onboarding(self):
        self.side.setVisible(True)
        self.go(0)

    def _remember(self):
        try:
            config.update(app={"geometry": bytes(self.saveGeometry().toBase64()).decode("ascii"),
                               "page": min(self.pages.currentIndex(), 3),
                               "draft": self.run.prompt.toPlainText()})
        except OSError:
            pass

    def go(self, i):
        self.nav.button(i).setChecked(True)
        self.pages.setCurrentIndex(i)
        if self.pages.currentWidget() is self.history:
            self.history.refresh()
            self.history.list.setFocus()
        if i == 0:
            self.run.prompt.setFocus()

    def closeEvent(self, e):
        self._remember()
        self.run.shutdown()
        super().closeEvent(e)


def main():
    from . import update
    update.cleanup()                            # a finished update's leftovers
    app = QApplication(sys.argv[:1])
    app.setApplicationName("AGENT ZADDY")
    app.setDesktopFileName("agent-zaddy")         # matches ultradive.desktop (panel pinning, icons)
    app.setWindowIcon(app_icon())
    app.setStyle("Fusion")
    apply_theme()                               # the app's own light or dark palette, never a half-applied desktop one
    f = font(10)
    app.setFont(f)
    app.setStyleSheet(qss())
    try:                                        # "Match system" follows the desktop switching light/dark
        app.styleHints().colorSchemeChanged.connect(
            lambda *_: apply_theme() if config.load().get("theme", "system") == "system" else None)
    except AttributeError:
        pass
    w = Main()
    app.aboutToQuit.connect(w._remember)       # also on logout / Ctrl+Q, not only the close button
    w.show()
    if "--screenshot" in sys.argv:            # docs: render each page to a PNG and quit
        out = Path(sys.argv[sys.argv.index("--screenshot") + 1])
        out.mkdir(parents=True, exist_ok=True)

        def shoot(i=0):
            names = ["run", "history", "settings", "advanced"]
            if i >= len(names):
                app.quit()
                return
            w.go(i)
            QTimer.singleShot(300, lambda: (w.grab().save(str(out / f"app-{names[i]}.png")),
                                            shoot(i + 1)))
        QTimer.singleShot(500, shoot)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
