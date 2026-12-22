"""Global keyboard shortcuts: control AGENT ZADDY from any app.

Shortcuts are stored in settings as readable text ("Ctrl+Alt+Space"); an empty string turns one off.
Parsing and checking need nothing but the standard library, so they can be tested anywhere; the
listener itself (pynput) is only imported when shortcuts are switched on.
"""
from __future__ import annotations

import os
import sys
import threading
import time

# action -> (label, what it does, default)
ACTIONS: dict[str, tuple[str, str, str]] = {
    "type":   ("Type a request", "Opens a box in the pill to type what to do.", "Ctrl+Alt+Space"),
    "talk":   ("Talk now", "Starts listening straight away, without saying \u201cHey Zaddy\u201d.", "Ctrl+Alt+V"),
    "stop":   ("Stop", "Stops the task that's running.", "Ctrl+Alt+X"),
    "resume": ("Resume", "Carries on with the task you stopped.", "Ctrl+Alt+R"),
    "pill":   ("Show or hide the pill", "Hides the pill, or brings it back.", "Ctrl+Alt+H"),
}
DEFAULTS = {a: d for a, (_, _, d) in ACTIONS.items()}

MODS = ("Ctrl", "Alt", "Shift", "Super")
_MOD_ALIASES = {"ctrl": "Ctrl", "control": "Ctrl", "ctl": "Ctrl", "alt": "Alt", "option": "Alt", "opt": "Alt",
                "shift": "Shift", "super": "Super", "meta": "Super", "win": "Super", "cmd": "Super",
                "command": "Super"}
# named keys: our spelling -> pynput's
NAMED = {"Space": "space", "Enter": "enter", "Tab": "tab", "Backspace": "backspace", "Delete": "delete",
         "Insert": "insert", "Home": "home", "End": "end", "PageUp": "page_up", "PageDown": "page_down",
         "Up": "up", "Down": "down", "Left": "left", "Right": "right", "Escape": "esc", "Pause": "pause",
         "PrintScreen": "print_screen", **{f"F{i}": f"f{i}" for i in range(1, 21)}}
_NAMED_ALIASES = {k.lower(): k for k in NAMED} | {"esc": "Escape", "return": "Enter", "del": "Delete",
                                                  "pgup": "PageUp", "pgdown": "PageDown", "ins": "Insert"}
_PYNPUT_MOD = {"Ctrl": "<ctrl>", "Alt": "<alt>", "Shift": "<shift>", "Super": "<cmd>"}


def normalize(combo: str | None) -> str:
    """"ctrl + alt + space" -> "Ctrl+Alt+Space". Raises ValueError if it can't be a shortcut."""
    combo = (combo or "").strip()
    if not combo:
        return ""
    parts = [p.strip() for p in combo.replace(" + ", "+").split("+")]
    if combo.endswith("++"):                  # "Ctrl+Alt++" means the plus key
        parts = parts[:-2] + ["+"]
    mods, key = set(), None
    for p in parts:
        if not p:
            raise ValueError(f"{combo!r} has an empty part")
        low = p.lower()
        if low in _MOD_ALIASES:
            mods.add(_MOD_ALIASES[low])
        elif key is not None:
            raise ValueError(f"{combo!r} has two keys ({key} and {p}); use one key with modifiers")
        elif low in _NAMED_ALIASES:
            key = _NAMED_ALIASES[low]
        elif len(p) == 1 and p.isprintable():
            key = p.upper()
        else:
            raise ValueError(f"{p!r} isn't a key name")
    if key is None:
        raise ValueError(f"{combo!r} needs a key as well as modifiers")
    if not mods and not (key.startswith("F") and key[1:].isdigit()):
        raise ValueError(f"{combo!r} needs Ctrl, Alt, Shift or Super, so it doesn't fire while you type")
    if mods == {"Shift"} and not (key.startswith("F") and key[1:].isdigit()):
        raise ValueError(f"{combo!r}: Shift alone would fire while you type capitals; add Ctrl or Alt")
    return "+".join([m for m in MODS if m in mods] + [key])


def display(combo: str) -> str:
    """How to show it on this OS: Super is Cmd on a Mac, Win on Windows; Alt is Option on a Mac."""
    if not combo:
        return "Off"
    if sys.platform == "darwin":
        combo = combo.replace("Super", "Cmd").replace("Alt", "Option")
    elif sys.platform == "win32":
        combo = combo.replace("Super", "Win")
    return combo.replace("+", " + ") if not combo.endswith("++") else combo


def to_pynput(combo: str) -> str:
    """"Ctrl+Alt+Space" -> "<ctrl>+<alt>+<space>" for pynput.keyboard.HotKey.parse."""
    norm = normalize(combo)
    plus = norm.endswith("++")
    *mods, key = (norm[:-2].split("+") + ["+"]) if plus else norm.split("+")
    k = f"<{NAMED[key]}>" if key in NAMED else key.lower()
    return "+".join([_PYNPUT_MOD[m] for m in mods] + [k])


def resolve(saved: dict | None) -> tuple[dict[str, str], list[str]]:
    """Settings -> {action: combo} with defaults filled in, plus any problems (bad or clashing keys).
    A bad or clashing shortcut is left out, never silently bound to the wrong action."""
    out, problems, seen = {}, [], {}
    saved = saved or {}
    for action in ACTIONS:
        raw = saved.get(action, DEFAULTS[action])
        try:
            combo = normalize(raw)
        except ValueError as e:
            problems.append(f"{ACTIONS[action][0]}: {e}")
            continue
        if not combo:
            continue
        if combo in seen:
            problems.append(f"{ACTIONS[action][0]}: {display(combo)} is already used for {ACTIONS[seen[combo]][0]}")
            continue
        seen[combo] = action
        out[action] = combo
    return out, problems


def clashes(saved: dict | None) -> dict[str, str]:
    """{action: why} for each shortcut that won't work, for the Settings page."""
    bad, seen = {}, {}
    saved = saved or {}
    for action in ACTIONS:
        try:
            combo = normalize(saved.get(action, DEFAULTS[action]))
        except ValueError as e:
            bad[action] = str(e)
            continue
        if combo and combo in seen:
            bad[action] = f"Also used for {ACTIONS[seen[combo]][0]}"
        elif combo:
            seen[combo] = action
    return bad


class Hotkeys:
    """Listens for the shortcuts system-wide and calls a handler for each.

    Keys the agent itself types (`is_injecting()` true) never trigger a shortcut. Works on Windows,
    macOS (with the Accessibility permission AGENT ZADDY already needs) and X11; on Wayland only while
    an X11 app has focus, as with any app that can't use the compositor's own shortcut settings."""

    def __init__(self, handlers: dict, is_injecting=lambda: False, log=print):
        self.handlers = handlers
        self.is_injecting = is_injecting
        self.log = log
        self.bound: dict[str, str] = {}
        self._listener = None
        self._lock = threading.Lock()
        self._last = {}

    def update(self, saved: dict | None) -> list[str]:
        """(Re)bind from settings; returns problems to show. Safe to call while running."""
        bound, problems = resolve(saved)
        with self._lock:
            if bound == self.bound and self._listener is not None:
                return problems
            self._stop()
            self.bound = bound
            if bound:
                try:
                    from pynput import keyboard
                    self._listener = keyboard.GlobalHotKeys(
                        {to_pynput(c): (lambda a=a: self._fire(a)) for a, c in bound.items()})
                    self._listener.daemon = True
                    self._listener.start()
                except Exception as e:             # no display, no permission…
                    self._listener = None
                    problems.append(f"shortcuts are unavailable here: {e}")
        for p in problems:
            self.log(f"AGENT ZADDY · shortcut {p}")
        return problems

    def _fire(self, action: str):
        if os.environ.get("ULTRADIVE_DEBUG_KEYS"):
            self.log(f"shortcut: {action}")
        if action != "stop" and self.is_injecting():
            return
        now = time.monotonic()
        if now - self._last.get(action, 0.0) < 0.35:   # key repeat while held
            return
        self._last[action] = now
        fn = self.handlers.get(action)
        if fn:
            threading.Thread(target=self._safe, args=(fn, action), daemon=True).start()

    def _safe(self, fn, action):
        try:
            fn()
        except Exception as e:
            self.log(f"AGENT ZADDY · shortcut {action} failed: {e}")

    def _stop(self):
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def stop(self):
        with self._lock:
            self._stop()
            self.bound = {}
