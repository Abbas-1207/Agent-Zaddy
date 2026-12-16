"""On-screen overlays: highlight boxes around targets, captions and confirmation banners.

Skydive draws circles and annotations on screen and replies with on-screen
text "for faster iteration than turn-by-turn voice". Tk has no per-pixel
transparency on X11, so a highlight is four thin borderless bars around the
target (the target stays clickable) and text is a small caption window.

Runs as a subprocess (`python -m opendive.overlay`) that reads JSON commands
on stdin, so Tk's main loop never blocks the agent.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading


class Overlay:
    """Agent-side handle. All methods are fire-and-forget; failures are silent."""

    def __init__(self, enabled: bool = True, display: str | None = None):
        self.proc = None
        if not enabled:
            return
        env = None
        if display:
            import os
            env = {**os.environ, "DISPLAY": display}
        try:
            self.proc = subprocess.Popen([sys.executable, "-m", "opendive.overlay"],
                                         stdin=subprocess.PIPE, text=True, encoding="utf-8", env=env,
                                         stderr=subprocess.DEVNULL)
        except Exception:
            self.proc = None

    def _send(self, **cmd):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(json.dumps(cmd) + "\n")
                self.proc.stdin.flush()
            except Exception:
                pass

    def box(self, x, y, w=36, h=36, color="#ff3b6b", ttl=0.9):
        self._send(op="box", x=x, y=y, w=w, h=h, color=color, ttl=ttl)

    def caption(self, text, ttl=4.0):
        self._send(op="caption", text=text, ttl=ttl)

    def banner(self, text, ttl=3.0, color="#b00020"):
        self._send(op="banner", text=text, ttl=ttl, color=color)

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()
                self.proc.terminate()
            except Exception:
                pass


def _serve():  # pragma: no cover - GUI
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    caption_win = {"w": None}

    def win(x, y, w, h, bg):
        t = tk.Toplevel(root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        try:
            t.attributes("-alpha", 0.92)
        except tk.TclError:
            pass
        t.configure(bg=bg)
        t.geometry(f"{max(1, int(w))}x{max(1, int(h))}+{int(x)}+{int(y)}")
        return t

    def do(cmd):
        op = cmd.get("op")
        ttl = int(1000 * float(cmd.get("ttl", 1)))
        if op == "box":
            x, y, w, h, c = cmd["x"], cmd["y"], cmd["w"], cmd["h"], cmd["color"]
            l, t_, b = x - w / 2, y - h / 2, 3
            bars = [win(l, t_, w, b, c), win(l, t_ + h - b, w, b, c),
                    win(l, t_, b, h, c), win(l + w - b, t_, b, h, c)]
            root.after(ttl, lambda: [bb.destroy() for bb in bars])
        elif op in ("caption", "banner"):
            if op == "caption" and caption_win["w"] is not None:
                try:
                    caption_win["w"].destroy()
                except tk.TclError:
                    pass
            bg = cmd.get("color", "#1d1f27") if op == "banner" else "#1d1f27"
            t = tk.Toplevel(root)
            t.overrideredirect(True)
            t.attributes("-topmost", True)
            lbl = tk.Label(t, text=cmd["text"][:300], fg="white", bg=bg, wraplength=min(900, sw - 80),
                           font=("Sans", 13 if op == "caption" else 15, "bold" if op == "banner" else "normal"),
                           padx=16, pady=10, justify="left")
            lbl.pack()
            t.update_idletasks()
            w, h = t.winfo_reqwidth(), t.winfo_reqheight()
            y = sh - h - 60 if op == "caption" else 40
            t.geometry(f"+{(sw - w) // 2}+{y}")
            if op == "caption":
                caption_win["w"] = t
            root.after(ttl, lambda: t.destroy() if t.winfo_exists() else None)

    def reader():
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8")
        for line in sys.stdin:
            try:
                cmd = json.loads(line)
            except json.JSONDecodeError:
                continue
            root.after(0, do, cmd)
        root.after(0, root.quit)

    threading.Thread(target=reader, daemon=True).start()
    root.mainloop()


if __name__ == "__main__":
    _serve()
