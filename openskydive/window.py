"""Windows (Beta): the agent shows things in a window of its own, written in Python.

{"a":"window","id":"chart","title":"Prices this week","python":"win.markdown('# Hi')"} opens a window
with the app's frame, background and title header, and runs the code in it. The code gets:

    win.markdown(text)          Markdown, with clickable links
    win.text(text)              plain text
    win.table(rows, headers=…)  a table
    win.image(src)              a file path, PIL image, or matplotlib figure
    win.html(html)              Qt rich text
    win.add(widget)             any PySide6 widget; win.layout is the QVBoxLayout they go in
    win.resize(w, h)
    Qt, QtWidgets, QtGui, QtCore are imported for you.

Each window is its own process. A window with the same id replaces the old one. The window prints
"ready", or the traceback if the code failed, so the agent can fix it. Settings → Beta → Windows.
Code that can change files, run programs or use the network goes through the usual safety check and
countdown first (guard.py).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

RISKY = re.compile(r"(?:\b(?:os\.(?:remove|unlink|rmdir|removedirs|system|popen|rename|replace|exec\w*|spawn\w*|kill)"
                   r"|shutil\.|subprocess|socket|urllib|requests|httpx|aiohttp|ftplib|smtplib|ctypes|keyring|pynput"
                   r"|webbrowser|importlib|__import__|eval\s*\(|exec\s*\(|open\([^)]*['\"][wax+])"
                   r"|\.(?:unlink|rmdir|write_text|write_bytes|touch|mkdir)\()", re.I)


def risky(code: str) -> str:
    """Why this code needs a confirmation first, or ""."""
    m = RISKY.search(code or "")
    return f"the window's code uses {m.group(0).strip('( ')!r} (can change files, run programs or use the network)" \
        if m else ""


# ---------------------------------------------------------------------- launcher (agent side)
class Windows:
    """Open, replace and close the agent's windows."""

    def __init__(self, display: str | None = None):
        self.display = display
        self.procs: dict[str, subprocess.Popen] = {}

    def show(self, wid: str, title: str, code: str, timeout: float = 15.0) -> str:
        wid = re.sub(r"[^\w-]", "_", wid or "main")[:40]
        old = self.procs.pop(wid, None)
        if old and old.poll() is None:
            old.terminate()
        fd, path = tempfile.mkstemp(prefix=f"openskydive-window-{wid}-", suffix=".py")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(code or "")
        env = dict(os.environ)
        if self.display:
            env["DISPLAY"] = self.display
        p = subprocess.Popen([sys.executable, "-m", "openskydive.window", "--title", title or "OpenSkydive",
                              "--code", path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", env=env)
        self.procs[wid] = p
        out, t0 = [], time.monotonic()
        while time.monotonic() - t0 < timeout:          # wait for "ready" or the error
            line = p.stdout.readline()
            if not line:
                break
            if line.startswith("ready"):
                return f"window {wid!r} is open"
            out.append(line)
            if line.startswith("error"):
                for extra in p.stdout:                  # the traceback follows; the process exits
                    out.append(extra)
                break
        try:
            os.unlink(path)
        except OSError:
            pass
        text = "".join(out).strip()
        return f"window {wid!r} failed:\n{text[-1500:]}" if text else f"window {wid!r}: no answer"

    def close_all(self):
        for p in self.procs.values():
            if p.poll() is None:
                p.terminate()


# ---------------------------------------------------------------------- the window (its own process)
def _run(title: str, code_path: str):
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    from PySide6 import QtCore, QtGui, QtWidgets
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QVBoxLayout, QWidget

    app = QApplication(sys.argv[:1])
    app.setApplicationName("OpenSkydive")
    from . import app as theapp
    from . import ui_style
    theapp.apply_theme()                                # the app's palette, fonts and stylesheet

    class Win(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle(f"{title} · OpenSkydive")
            self.setWindowIcon(theapp.app_icon())
            self.setObjectName("page")
            self.resize(720, 520)
            outer = QVBoxLayout(self)
            outer.setContentsMargins(0, 0, 0, 0)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
            outer.addWidget(scroll)
            body = QWidget()
            body.setObjectName("page")
            scroll.setWidget(body)
            self.layout_ = QVBoxLayout(body)
            self.layout_.setContentsMargins(40, 36, 40, 40)
            self.layout_.setSpacing(12)
            self.layout_.addWidget(theapp.label(title, "h1"))
            self.layout_.addWidget(theapp.label("Made by OpenSkydive", "muted"))
            self.layout_.addSpacing(8)
            self._stretch = None

        # the API the agent's code uses
        @property
        def layout(self):
            return self.layout_

        def add(self, w):
            self.layout_.addWidget(w)
            return w

        def text(self, s):
            lbl = QLabel(str(s))
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            return self.add(lbl)

        def markdown(self, s):
            lbl = QLabel()
            lbl.setTextFormat(Qt.RichText)        # markdown → HTML, so links get the link colour
            doc = QtGui.QTextDocument()
            doc.setDefaultFont(lbl.font())       # the app's font, not the document default
            doc.setMarkdown(str(s))
            link = self.palette().color(QtGui.QPalette.Link).name()
            lbl.setText(doc.toHtml().replace("<a href=", f'<a style="color:{link};text-decoration:underline" href='))
            lbl.setWordWrap(True)
            lbl.setOpenExternalLinks(True)
            lbl.setTextInteractionFlags(Qt.TextBrowserInteraction)
            return self.add(lbl)

        def html(self, s):
            lbl = QLabel()
            lbl.setTextFormat(Qt.RichText)
            lbl.setText(str(s))
            lbl.setWordWrap(True)
            lbl.setOpenExternalLinks(True)
            return self.add(lbl)

        def table(self, rows, headers=None):
            rows = [list(r) for r in rows]
            t = QtWidgets.QTableWidget(len(rows), max([len(r) for r in rows] + [len(headers or [])]))
            if headers:
                t.setHorizontalHeaderLabels([str(h) for h in headers])
            for i, r in enumerate(rows):
                for j, v in enumerate(r):
                    t.setItem(i, j, QtWidgets.QTableWidgetItem(str(v)))
            t.resizeColumnsToContents()
            t.horizontalHeader().setStretchLastSection(True)
            t.verticalHeader().setVisible(False)
            t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            t.resizeRowsToContents()
            h = t.horizontalHeader().height() + sum(t.rowHeight(i) for i in range(len(rows))) + 2 * t.frameWidth()
            t.setFixedHeight(min(440, h))         # fit the rows: no empty band under a short table
            t.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            return self.add(t)

        def image(self, src, max_width: int = 640):
            pm = QtGui.QPixmap()
            if hasattr(src, "savefig"):                 # a matplotlib figure
                import io
                buf = io.BytesIO()
                src.savefig(buf, format="png", dpi=110, bbox_inches="tight")
                pm.loadFromData(buf.getvalue())
            elif hasattr(src, "save") and not isinstance(src, (str, Path)):   # a PIL image
                import io
                buf = io.BytesIO()
                src.save(buf, "PNG")
                pm.loadFromData(buf.getvalue())
            else:
                pm.load(str(src))
            if pm.width() > max_width:
                pm = pm.scaledToWidth(max_width, Qt.SmoothTransformation)
            lbl = QLabel()
            lbl.setPixmap(pm)
            return self.add(lbl)

    win = Win()
    ns = {"win": win, "Qt": Qt, "QtWidgets": QtWidgets, "QtGui": QtGui, "QtCore": QtCore,
          "ui_style": ui_style, "__name__": "__window__"}
    code = Path(code_path).read_text(encoding="utf-8")
    try:
        exec(compile(code, "<window code>", "exec"), ns)
    except Exception as e:
        print("error: the window's code failed", flush=True)
        traceback.print_exception(type(e), e, e.__traceback__.tb_next, limit=4, file=sys.stdout)   # its frames only
        sys.stdout.flush()
        sys.exit(1)
    win.layout_.addStretch(1)
    win.show()
    win.raise_()
    print("ready", flush=True)
    app.exec()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", default="OpenSkydive")
    ap.add_argument("--code", required=True)
    a = ap.parse_args()
    _run(a.title, a.code)
