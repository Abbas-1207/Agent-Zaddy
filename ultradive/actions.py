"""Action executor (mouse via pynput on every OS; keyboard via XTest on Linux and
pynput on Windows/macOS, see platform.py) plus user-override detection.

Skydive rules reproduced here:
  * "Skydive will always prioritize user inputs over agent inputs": any real
    mouse movement or keypress by the user pauses the agent.
  * Pressing Escape twice stops the task.
  * Cursor speed is adjustable (`cursor_speed`, px/s; 0 = teleport).
"""
from __future__ import annotations

import threading
import time


from .motion import smooth_path  # noqa: F401  (pure maths, testable without a display)

KEY_ALIASES = {
    "ctrl": "Control_L", "control": "Control_L", "alt": "Alt_L", "shift": "Shift_L",
    "super": "Super_L", "win": "Super_L", "meta": "Super_L", "cmd": "Super_L",
    "enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape",
    "tab": "Tab", "backspace": "BackSpace", "delete": "Delete", "del": "Delete",
    "space": "space", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "home": "Home", "end": "End", "pageup": "Prior", "page_up": "Prior",
    "pagedown": "Next", "page_down": "Next", "insert": "Insert", "menu": "Menu",
    **{f"f{i}": f"F{i}" for i in range(1, 13)},
}


def char_keysym(ch: str) -> int:
    o = ord(ch)
    if 0x20 <= o <= 0x7E or 0xA0 <= o <= 0xFF:   # Latin-1 keysyms equal code points
        return o
    return 0x01000000 | o                         # Unicode keysym


class XTestKeyboard:
    """Real (XTest) key events. pynput sends plain characters as synthetic
    XSendEvents to the focus window, which many apps ignore and which get lost
    when focus is PointerRoot; XTest goes through the server like a real keyboard.
    Characters missing from the layout are typed by temporarily remapping a
    spare keycode."""

    def __init__(self):
        from Xlib import XK, X, display
        from Xlib.ext import xtest
        self.X, self.XK, self.xtest = X, XK, xtest
        self.d = display.Display()
        info = self.d.display.info
        # Keycodes < 9 aren't real keys under evdev; toolkits (Tk, …) ignore events on them.
        self.min_kc, self.max_kc = max(9, info.min_keycode), info.max_keycode
        self._borrowed: set[int] = set()
        self._load_map()
        import atexit
        atexit.register(self.close)
        self.shift_kc = self.d.keysym_to_keycode(XK.string_to_keysym("Shift_L"))

    def _load_map(self):
        n = self.max_kc - self.min_kc + 1
        self.mapping = self.d.get_keyboard_mapping(self.min_kc, n)
        self.map: dict[int, tuple[int, bool]] = {}
        self.spares: list[int] = []      # unmapped keycodes, used round-robin
        self._next_spare = 0
        for i, syms in enumerate(self.mapping):
            kc = self.min_kc + i
            if not any(syms):
                self.spares.append(kc)
            for level, ks in enumerate(syms[:2]):
                if ks and ks not in self.map:
                    self.map[ks] = (kc, level == 1)

    def _keycode(self, keysym: int) -> tuple[int, bool]:
        if keysym in self.map:
            return self.map[keysym]
        if not self.spares:
            raise ValueError(f"no spare keycode to type keysym {keysym:#x}")
        kc = self.spares[self._next_spare % len(self.spares)]
        self._next_spare += 1
        self.d.change_keyboard_mapping(kc, [(keysym, keysym)])
        self._borrowed.add(kc)
        self.d.sync()
        time.sleep(0.05)  # let clients process MappingNotify before the key arrives
        self.map = {k: v for k, v in self.map.items() if v[0] != kc}
        self.map[keysym] = (kc, False)
        return kc, False

    def close(self):
        """Unmap the keycodes we borrowed, leaving the keyboard mapping as we found it."""
        try:
            for kc in self._borrowed:
                self.d.change_keyboard_mapping(kc, [(0, 0)])
            self._borrowed.clear()
            self.d.sync()
        except Exception:
            pass

    def _fake(self, kc: int, down: bool):
        self.xtest.fake_input(self.d, self.X.KeyPress if down else self.X.KeyRelease, kc)

    def char(self, ch: str):
        kc, shift = self._keycode(char_keysym(ch))
        if shift:
            self._fake(self.shift_kc, True)
        self._fake(kc, True); self._fake(kc, False)
        if shift:
            self._fake(self.shift_kc, False)
        self.d.sync()

    def keysym_of(self, name: str) -> int:
        n = name.strip()
        if n.lower() in KEY_ALIASES:
            return self.XK.string_to_keysym(KEY_ALIASES[n.lower()])
        if len(n) == 1:
            return char_keysym(n.lower())
        ks = self.XK.string_to_keysym(n)
        if not ks:
            raise ValueError(f"unknown key {name!r}")
        return ks

    def combo(self, combo: str):
        parts = [p for p in combo.replace(" ", "").split("+") if p]
        kcs = [self._keycode(self.keysym_of(p))[0] for p in parts]
        for kc in kcs:
            self._fake(kc, True)
        for kc in reversed(kcs):
            self._fake(kc, False)
        self.d.sync()


class Stopped(Exception):
    pass


class StopSignal(threading.Event):
    """All stop sources interrupt playback immediately, even during model I/O."""
    on_stop = None

    def set(self):
        super().set()
        if self.on_stop:
            self.on_stop()


class Executor:
    def __init__(self, to_screen, cursor_speed: float = 6000.0, type_delay: float = 0.004):
        self.to_screen = to_screen
        self.cursor_speed = cursor_speed
        self.smooth = False          # glide like a person: eased, slightly curved, ~0.2-0.5 s per move
        self.type_delay = type_delay
        from pynput import mouse
        self.m = mouse.Controller()
        from .platform import make_keyboard
        self.kb = make_keyboard()
        self._injecting_until = 0.0
        self._keys_until = 0.0                # injected key presses can arrive late on a busy machine
        self._last_injected_pos = None
        from .injected import RecentPoints
        self._our_points = RecentPoints()     # every point our own moves passed through, for a moment
        self.paused = threading.Event()       # set while the user is driving
        self.stopped = StopSignal()      # set by double-Esc
        self.user_activity_t = 0.0
        self._esc_times: list[float] = []
        self.input_check = None
        self.typed_count = 0
        self._listeners = []

    # -- user override -------------------------------------------------
    def start_listeners(self):
        from pynput import keyboard, mouse
        anchor = [None, None, 0.0]                # where the pointer was when this bit of movement began

        def on_move(x, y):
            now = time.monotonic()
            if now < self._injecting_until:
                anchor[:] = [x, y, now]
                return
            if self._our_points.ours(x, y, now):   # one of our own moves, delivered late
                anchor[:] = [x, y, now]
                return
            # Only real movement counts: 8 px within a second. A drifting TrackPoint or a jittery
            # mouse moves a pixel now and then; that isn't someone using the computer.
            if anchor[0] is None or now - anchor[2] > 1.0:
                anchor[:] = [x, y, now]
                return
            if abs(x - anchor[0]) + abs(y - anchor[1]) < 8:
                return
            anchor[:] = [x, y, now]
            self.user_activity_t = now
            self.paused.set()

        def on_press(key):
            if key == keyboard.Key.esc:
                now = time.monotonic()
                self._esc_times = [t for t in self._esc_times if now - t < 0.6] + [now]
                if len(self._esc_times) >= 2:
                    self.stopped.set()
                return
            if time.monotonic() < max(self._injecting_until, self._keys_until):
                return
            self.user_activity_t = time.monotonic()
            self.paused.set()

        ml = mouse.Listener(on_move=on_move)
        kl = keyboard.Listener(on_press=on_press)
        ml.start(); kl.start()
        self._listeners = [ml, kl]

    def stop_listeners(self):
        for l in self._listeners:
            l.stop()
        if hasattr(self.kb, "close"):
            self.kb.close()

    def wait_user_idle(self, idle: float = 1.5):
        """Block while the user is driving; return once they've been idle `idle` s."""
        while self.paused.is_set():
            if self.stopped.is_set():
                raise Stopped()
            if time.monotonic() - self.user_activity_t > idle:
                self.paused.clear()
                return True
            time.sleep(0.05)
        return False

    def _check(self):
        if self.stopped.is_set():
            raise Stopped()
        if self.paused.is_set():
            raise InterruptedError("user took over")

    def _inject(self, dur: float = 0.12):
        self._check()
        self._injecting_until = time.monotonic() + dur

    # -- primitives ----------------------------------------------------
    def move(self, x, y):
        self._check()
        tx, ty = self.to_screen(x, y)
        sx, sy = self.m.position
        dist = ((tx - sx) ** 2 + (ty - sy) ** 2) ** 0.5
        if self.smooth and dist > 2:
            for p in smooth_path((sx, sy), (tx, ty)):
                self._check()
                self._inject()
                self.m.position = p
                self._last_injected_pos = p
                self._our_points.add(*p)
                time.sleep(1 / 120)
            return
        steps = 1 if self.cursor_speed <= 0 else max(1, int(dist / self.cursor_speed / 0.008))
        for i in range(1, steps + 1):
            self._check()
            self._inject()
            p = (round(sx + (tx - sx) * i / steps), round(sy + (ty - sy) * i / steps))
            self.m.position = p
            self._last_injected_pos = p
            self._our_points.add(*p)
            if steps > 1:
                time.sleep(0.008)

    def click(self, x, y, button="left", count=1):
        from pynput import mouse
        self.move(x, y)
        self._inject()
        if self.input_check:
            self.input_check()
        self._check()
        self.m.click(getattr(mouse.Button, button), count)

    def drag(self, x1, y1, x2, y2):
        from pynput import mouse
        self.move(x1, y1)
        if self.input_check:
            self.input_check()
        self._inject(); self.m.press(mouse.Button.left)
        try:
            self.move(x2, y2)
        finally:
            self.m.release(mouse.Button.left)

    def scroll(self, x, y, dy, dx=0):
        self.move(x, y)
        self._inject(); self.m.scroll(dx, dy)

    def type(self, text: str):
        self.typed_count = 0
        for ch in text:
            if self.input_check:
                self.input_check()
            self._check()
            self._inject(0.2)
            if ch == "\n":
                self.kb.combo("enter")
            elif ch == "\t":
                self.kb.combo("tab")
            else:
                self.kb.char(ch)
            self._keys_until = time.monotonic() + 0.6
            self.typed_count += 1
            if self.type_delay:
                self.stopped.wait(self.type_delay)

    def hotkey(self, combo: str):
        self._check()
        combo, _, times = combo.partition("*")
        n = max(1, min(int(times), 50)) if times.strip().isdigit() else 1
        for _ in range(n):
            self._check()
            if self.input_check:
                self.input_check()
            self._inject(0.3)
            self.kb.combo(combo)
            self._keys_until = time.monotonic() + 0.6

    # -- dispatcher ----------------------------------------------------
    def run(self, a: dict) -> str:
        kind = a.get("a") or a.get("action")
        if kind == "click":
            self.click(a["x"], a["y"], a.get("button", "left"))
        elif kind in ("double_click", "dblclick"):
            self.click(a["x"], a["y"], "left", 2)
        elif kind == "right_click":
            self.click(a["x"], a["y"], "right")
        elif kind == "move":
            self.move(a["x"], a["y"])
        elif kind == "drag":
            self.drag(a["x"], a["y"], a["x2"], a["y2"])
        elif kind == "scroll":
            self.scroll(a.get("x", 0), a.get("y", 0), int(a.get("dy", -3)), int(a.get("dx", 0)))
        elif kind == "type":
            self.type(str(a["text"]))
        elif kind in ("key", "hotkey"):
            self.hotkey(str(a.get("keys") or a.get("key")))
        elif kind == "wait":
            end = time.monotonic() + min(float(a.get("s", 1)), 10)
            while time.monotonic() < end:
                self._check(); self.stopped.wait(0.01)
        else:
            return f"skipped unknown action {kind!r}"
        return "ok"
