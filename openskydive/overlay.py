"""OpenSkydive's on-screen UI (the "HUD"), modelled on Skydive's floating control.

  ╭──────────────────────────────────────────────────────────────╮
  │ ◉  ▂▅▇▅▂  "open the browser and search for…"            ■ Stop│
  │           Clicking 'Search' …                                 │
  ╰──────────────────────────────────────────────────────────────╯
  * a pill at the bottom centre: state orb (listening / thinking / acting /
    paused / confirm / done), live mic waveform, your live caption, what the
    agent is doing, and a Stop button;
  * rings that ripple out around every click target (click-through);
  * confirmations turn the pill red with a countdown bar ("Esc to cancel").

It runs as a subprocess (`python -m openskydive.overlay`) fed JSON commands on stdin,
so Tk never blocks the agent; it writes "stop" on stdout when Stop is clicked.
Windows never take keyboard focus: X11 override-redirect + Shape extension
(rounded, click-through rings); Windows WS_EX_NOACTIVATE + colour-key
transparency; macOS 'help'/'noActivates' window style.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import threading
import time

# ---------------------------------------------------------------------------
# agent-side handle
# ---------------------------------------------------------------------------


class Overlay:
    """Fire-and-forget commands to the HUD process. Every method is a no-op when disabled."""

    def __init__(self, enabled: bool = True, display: str | None = None, on_stop=None, on_answer=None,
                 on_resume=None):
        self.proc = None
        self.on_stop = on_stop
        self.on_answer = on_answer  # called with the text when the user answers a question on the pill
        self.on_resume = on_resume  # called when the user clicks Resume on a stopped pill
        self.stream = None          # a ScreenStream told to ignore the HUD (see attach)
        self.geom = None
        self.option_rects: list = []  # screen rects of the answer options on the pill
        self.marks = True           # click rings / target boxes (off when the agent's screen isn't this one)
        if not enabled:
            return
        env = {**os.environ, "DISPLAY": display} if display else None
        # Prefer the Qt HUD (anti-aliased, translucent, never takes focus); Tk is the fallback.
        import importlib.util
        want = os.environ.get("OPENSKYDIVE_HUD", "auto")           # auto | qt | tk
        use_qt = want == "qt" or (want == "auto" and importlib.util.find_spec("PySide6") is not None)
        module = "openskydive.overlay_qt" if use_qt else "openskydive.overlay"
        self.kind = "qt" if module.endswith("_qt") else "tk"
        try:
            self.proc = subprocess.Popen([sys.executable, "-m", module], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, text=True, encoding="utf-8", env=env,
                                         stderr=(open(os.environ["OPENSKYDIVE_HUD_LOG"], "a") if os.environ.get("OPENSKYDIVE_HUD_LOG") else subprocess.DEVNULL))
            threading.Thread(target=self._read_events, daemon=True).start()
        except Exception:
            self.proc = None

    @property
    def enabled(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def attach(self, stream):
        """Keep the HUD and click rings out of `stream`'s change detection."""
        self.stream = stream
        if self.geom:
            stream.ignore("hud", self.geom)

    def _read_events(self):
        for line in self.proc.stdout:
            line = line.strip()
            if line == "stop" and self.on_stop:
                self.on_stop()
            elif line == "resume" and self.on_resume:
                self.on_resume()
            elif line.startswith("answer ") and self.on_answer:
                try:
                    self.on_answer(json.loads(line[7:]))
                except json.JSONDecodeError:
                    pass
            elif line.startswith("opts "):
                try:
                    self.option_rects = json.loads(line[5:])
                except json.JSONDecodeError:
                    pass
            elif line.startswith("geom "):
                try:
                    x, y, w, h = map(int, line.split()[1:5])
                except ValueError:
                    continue
                self.geom = (x - 4, y - 4, w + 8, h + 8)
                if self.stream:
                    self.stream.ignore("hud", self.geom)

    def _send(self, **cmd):
        if self.enabled:
            try:
                self.proc.stdin.write(json.dumps(cmd) + "\n")
                self.proc.stdin.flush()
            except Exception:
                pass

    # HUD
    def state(self, state: str, text: str | None = None):
        """state: ready | listening | thinking | acting | waiting | paused | confirm | done | stopped"""
        self._send(op="state", state=state, text=text)

    def progress(self, value: float | None, text: str | None = None):
        """A progress bar on the pill: 0..1, -1 for busy (no known end), None to hide it."""
        self._send(op="progress", value=value, text=text)

    def mouth(self, v: float | None):
        """The face's mouth while talking: loudness 0..1, None when quiet."""
        self._send(op="mouth", v=None if v is None else round(float(v), 2))

    def prompt(self, text: str = "What should I do?"):
        """Open the pill's text box for a request (the Type a request shortcut)."""
        self._send(op="type", text=text)

    def toggle(self):
        """Hide the pill, or bring it back (the Show or hide the pill shortcut)."""
        self._send(op="toggle")

    def mood(self, text: str):
        self._send(op="mood", text=text)

    def stopped(self, resumable: bool):
        self._send(op="state", state="stopped", text="Stopped · ▶ resumes" if resumable else "Stopped",
                   resumable=resumable)

    def you(self, text: str, partial: bool = False):
        self._send(op="you", text=text, partial=partial)

    def level(self, v: float):
        self._send(op="level", v=round(max(0.0, min(1.0, v)), 3))

    def ring(self, x, y, color="#7c9cff"):
        if not self.marks:
            return
        if self.enabled and self.stream:
            self.stream.ignore(f"ring{x},{y}", (x - 50, y - 50, 100, 100), ttl=0.75)
        self._send(op="ring", x=x, y=y, color=color)

    def ask(self, text: str, options=()):
        self._send(op="ask", text=text, options=list(options))

    def confirm(self, text: str, seconds: float):
        self._send(op="confirm", text=text, seconds=seconds)

    # compatibility with the earlier API
    def box(self, x, y, w=36, h=36, color="#7c9cff", ttl=0.9):
        self.ring(x, y, "#ffcc4d" if color.lower() in ("#ffcc00", "#ffcc4d") else "#7c9cff")

    def caption(self, text, ttl=4.0):
        self._send(op="agent", text=text)

    def banner(self, text, ttl=3.0, color="#b00020"):
        self.confirm(text, ttl)

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()
                self.proc.terminate()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# HUD process
# ---------------------------------------------------------------------------

STATES = {   # orb colour, label
    "ready": ("#8a93a6", "Ready"),
    "listening": ("#4da3ff", "Listening"),
    "waiting": ("#9ca3af", "Waiting"),
    "thinking": ("#a78bfa", "Thinking"),
    "acting": ("#34d399", "Working"),
    "paused": ("#fbbf24", "Paused: you're in control"),
    "confirm": ("#f87171", "Confirm"),
    "done": ("#34d399", "Done"),
    "stopped": ("#f87171", "Stopped"),
    "ask": ("#60a5fa", "Question: answer in the terminal"),
}
BG = "#15171f"
KEY = "#010203"          # colour-key for transparent corners (Windows/macOS)
W, H, R = 640, 84, 26    # pill size and corner radius


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _mix(a, b, t):
    a, b = _hex(a), _hex(b)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class _Shaper:
    """Platform tricks so overlay windows are shaped, click-through and never focused."""

    def __init__(self, root):
        self.root = root
        self.ws = root.tk.call("tk", "windowingsystem")   # x11 | win32 | aqua
        self.xd = None
        if self.ws == "x11":
            try:
                from Xlib import display
                from Xlib.ext import shape  # noqa: F401
                self.xd = display.Display()
                if not self.xd.has_extension("SHAPE"):
                    self.xd = None
            except Exception:
                self.xd = None

    def prepare(self, win, transparent_bg: bool):
        """Call before the window is mapped."""
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        if self.ws == "win32" and transparent_bg:
            win.attributes("-transparentcolor", KEY)
        if self.ws == "aqua":
            try:
                win.tk.call("::tk::unsupported::MacWindowStyle", "style", win._w, "help", "noActivates")
                if transparent_bg:
                    win.attributes("-transparent", True)
                    win.config(bg="systemTransparent")
            except Exception:
                pass

    def after_map(self, win, mask_fn=None, click_through=False):
        """mask_fn(x, y) -> bool (inside) builds an X11 shape; WS_EX flags on Windows."""
        win.update_idletasks()
        if self.ws == "win32":
            try:
                import ctypes
                hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
                GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT, WS_EX_LAYERED = \
                    -20, 0x08000000, 0x80, 0x20, 0x80000
                style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                style |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED
                if click_through:
                    style |= WS_EX_TRANSPARENT
                ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
            except Exception:
                pass
        if self.xd is None or mask_fn is None:
            return
        try:
            from Xlib import X
            from Xlib.ext import shape
            wid = int(win.wm_frame(), 16)
            xwin = self.xd.create_resource_object("window", wid)
            w, h = win.winfo_width(), win.winfo_height()
            pm = xwin.create_pixmap(w, h, 1)
            gc = pm.create_gc(foreground=0, background=0)
            pm.fill_rectangle(gc, 0, 0, w, h)
            gc.change(foreground=1)
            for y in range(h):                       # run-length rows of the mask
                x = 0
                while x < w:
                    if mask_fn(x, y):
                        x0 = x
                        while x < w and mask_fn(x, y):
                            x += 1
                        pm.fill_rectangle(gc, x0, y, x - x0, 1)
                    x += 1
            xwin.shape_mask(shape.SO.Set, shape.SK.Bounding, 0, 0, pm)
            if click_through:
                xwin.shape_rectangles(shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0, [])
            self.xd.sync()
            pm.free()
        except Exception:
            pass


def _rounded(w, h, r):
    def inside(x, y):
        cx = min(max(x, r), w - 1 - r)
        cy = min(max(y, r), h - 1 - r)
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r
    return inside


def _serve():  # pragma: no cover - GUI
    import tkinter as tk
    import tkinter.font as tkfont

    root = tk.Tk()
    root.withdraw()
    shaper = _Shaper(root)
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    fam = next((f for f in ("Inter", "SF Pro Text", "Segoe UI", "Cantarell", "Ubuntu", "Noto Sans", "DejaVu Sans",
                            "Helvetica") if f in tkfont.families()), "TkDefaultFont")

    # ---------------- pill ----------------
    pill = tk.Toplevel(root)
    shaper.prepare(pill, transparent_bg=True)
    pill.configure(bg=KEY if shaper.ws != "x11" else BG)
    try:
        pill.attributes("-alpha", 0.95)
    except tk.TclError:
        pass
    px, py = (sw - W) // 2, sh - H - 36
    pill.geometry(f"{W}x{H}+{px}+{py}")
    sys.stdout.write(f"geom {px} {py} {W} {H}\n"); sys.stdout.flush()
    cv = tk.Canvas(pill, width=W, height=H, bg=KEY if shaper.ws != "x11" else BG, highlightthickness=0, bd=0)
    cv.pack()

    def rrect(x0, y0, x1, y1, r, **kw):
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
               x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return cv.create_polygon(pts, smooth=True, splinesteps=24, **kw)

    rrect(0, 0, W - 1, H - 1, R, fill=BG, outline="")
    edge = rrect(1, 1, W - 2, H - 2, R - 1, fill="", outline="#2a2e3b", width=1)
    glow = cv.create_oval(16, H / 2 - 22, 60, H / 2 + 22, fill="", outline="")
    orb = cv.create_oval(26, H / 2 - 12, 50, H / 2 + 12, fill=STATES["ready"][0], outline="")
    bars = [cv.create_rectangle(0, 0, 0, 0, fill="#4da3ff", outline="") for _ in range(5)]
    f_main = tkfont.Font(family=fam, size=13, weight="bold")
    f_sub = tkfont.Font(family=fam, size=10)
    f_btn = tkfont.Font(family=fam, size=10, weight="bold")
    text_x = 118
    main = cv.create_text(text_x, H / 2 - 11, anchor="w", text="OpenSkydive", fill="#f2f4f8", font=f_main)
    sub = cv.create_text(text_x, H / 2 + 13, anchor="w", text="Type or speak a request", fill="#9aa3b5", font=f_sub)
    btn_bg = rrect(W - 92, H / 2 - 16, W - 18, H / 2 + 16, 14, fill="#262a36", outline="")
    btn = cv.create_text(W - 55, H / 2, text="■  Stop", fill="#e6e9f0", font=f_btn)
    bar_bg = cv.create_rectangle(R, H - 5, R, H - 3, fill="#f87171", outline="", state="hidden")
    max_text = W - text_x - 110

    def fit(font, s):
        s = " ".join(str(s).split())
        if font.measure(s) <= max_text:
            return s
        while s and font.measure("…" + s) > max_text:
            s = s[1:]                     # keep the end: the newest words matter most
        return "…" + s

    def on_click(ev):
        if W - 92 <= ev.x <= W - 18:
            sys.stdout.write("stop\n"); sys.stdout.flush()
            set_state("stopped", "Stopping…")

    def on_hover(ev):
        cv.itemconfig(btn_bg, fill="#3a3f50" if W - 92 <= ev.x <= W - 18 else "#262a36")

    cv.bind("<Button-1>", on_click)
    cv.bind("<Motion>", on_hover)
    pill.deiconify()
    shaper.after_map(pill, _rounded(W, H, R))

    S = {"state": "ready", "level": 0.0, "level_t": 0.0, "confirm_end": 0.0, "confirm_len": 1.0,
         "you": "", "you_t": 0.0, "agent": "", "t0": time.monotonic()}

    def set_state(state, text=None):
        S["state"] = state if state in STATES else "ready"
        if text is not None:
            S["agent"] = text
        if state != "confirm":
            cv.itemconfig(bar_bg, state="hidden")
            cv.itemconfig(edge, outline="#2a2e3b")
        redraw_text()

    def redraw_text():
        color, label = STATES[S["state"]]
        you_recent = S["you"] and time.monotonic() - S["you_t"] < 6
        if S["state"] == "confirm":
            cv.itemconfig(main, text=fit(f_main, S["agent"]), fill="#ffe4e4")
            cv.itemconfig(sub, text="Esc to cancel", fill="#fca5a5")
        elif you_recent:
            cv.itemconfig(main, text=fit(f_main, f"“{S['you']}”"), fill="#f2f4f8")
            cv.itemconfig(sub, text=fit(f_sub, S["agent"] or label), fill="#9aa3b5")
        else:
            cv.itemconfig(main, text=fit(f_main, S["agent"] or label), fill="#f2f4f8")
            cv.itemconfig(sub, text=label if S["agent"] else "Type or speak a request", fill="#9aa3b5")

    # ---------------- target marks ----------------
    # Tk can't make a window click-through before it is mapped, so a ring drawn over the
    # target could catch the click or keystrokes for a moment. Instead the Tk HUD frames the
    # target with four thin bars that never cover its centre.
    def ring(x, y, color):
        half, th = 22, 3
        bars = [(x - half, y - half, 2 * half, th), (x - half, y + half - th, 2 * half, th),
                (x - half, y - half, th, 2 * half), (x + half - th, y - half, th, 2 * half)]
        wins = []
        for bx, by, bw, bh in bars:
            w = tk.Toplevel(root)
            shaper.prepare(w, transparent_bg=False)
            w.configure(bg=color)
            w.geometry(f"{int(bw)}x{int(bh)}+{int(bx)}+{int(by)}")
            w.deiconify()
            shaper.after_map(w, None, click_through=True)
            wins.append(w)
        root.after(700, lambda: [w.destroy() for w in wins])

    # ---------------- animation ----------------
    def tick():
        now = time.monotonic()
        t = now - S["t0"]
        color, _ = STATES[S["state"]]
        st = S["state"]
        speed = {"listening": 1.2, "thinking": 2.2, "acting": 3.0, "confirm": 4.0}.get(st, 0.6)
        pulse = 0.5 + 0.5 * math.sin(t * speed * math.pi)
        if st == "thinking":     # shimmer between violet and blue
            color = _mix("#a78bfa", "#60a5fa", pulse)
        r = 11 + (2.5 * pulse if st in ("listening", "thinking", "acting", "confirm") else 0)
        cv.coords(orb, 38 - r, H / 2 - r, 38 + r, H / 2 + r)
        cv.itemconfig(orb, fill=color)
        gr = r + 6 + 4 * pulse
        cv.coords(glow, 38 - gr, H / 2 - gr, 38 + gr, H / 2 + gr)
        cv.itemconfig(glow, outline=_mix(BG, color, 0.35 * pulse) if st != "ready" else BG, width=3)
        # waveform: live level while listening, idle ripple otherwise
        lvl = S["level"] if now - S["level_t"] < 0.5 else 0.0
        for i, b in enumerate(bars):
            phase = math.sin(t * 7 + i * 1.3)
            hgt = 4 + (26 * lvl * (0.55 + 0.45 * phase) if st == "listening" or lvl > 0.02 else 2 * (1 + phase))
            x = 70 + i * 8
            cv.coords(b, x, H / 2 - hgt / 2, x + 4, H / 2 + hgt / 2)
            cv.itemconfig(b, fill=_mix("#3b4252", "#4da3ff", min(1, 0.35 + lvl * 1.5)))
        if st == "confirm":
            left = max(0.0, S["confirm_end"] - now)
            frac = left / max(0.01, S["confirm_len"])
            cv.coords(bar_bg, R, H - 6, R + (W - 2 * R) * frac, H - 3)
            cv.itemconfig(edge, outline=_mix("#2a2e3b", "#f87171", pulse))
            if left <= 0:
                set_state("acting")
        if S["you"] and now - S["you_t"] > 6 and S.get("_you_shown"):
            S["_you_shown"] = False
            redraw_text()
        pill.lift()
        root.after(33, tick)

    def do(cmd):
        op = cmd.get("op")
        if op == "state":
            set_state(cmd.get("state", "ready"), cmd.get("text"))
        elif op == "progress":                # the Tk pill has no bar: show the progress text
            if cmd.get("text"):
                set_state("acting", cmd["text"])
        elif op == "you":
            pass                              # the pill doesn't echo what you said
        elif op == "agent":
            S["agent"] = cmd.get("text", "")
            redraw_text()
        elif op == "level":
            S["level"], S["level_t"] = float(cmd.get("v", 0)), time.monotonic()
        elif op == "ring":
            ring(cmd["x"], cmd["y"], cmd.get("color", "#7c9cff"))
        elif op == "ask":
            set_state("ask", cmd.get("text", ""))
        elif op == "confirm":
            S["confirm_len"] = float(cmd.get("seconds", 3))
            S["confirm_end"] = time.monotonic() + S["confirm_len"]
            S["agent"] = cmd.get("text", "")
            cv.itemconfig(bar_bg, state="normal")
            S["state"] = "confirm"
            redraw_text()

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
    tick()
    root.mainloop()


if __name__ == "__main__":
    _serve()
