"""Per-OS glue: which keyboard backend to use, how to describe the desktop to the
model, which shortcuts are native, and environment checks.

                Linux (X11)          Windows               macOS
capture         mss (XGetImage)      mss (GDI/BitBlt)      mss (CoreGraphics; Retina-aware)
mouse           pynput (XTest)       pynput (SendInput)    pynput (Quartz CGEvent)
keyboard        XTest (this module)  pynput (SendInput,    pynput (CGEvent with
                                     KEYEVENTF_UNICODE)    Unicode strings)
user override   pynput listeners     pynput listeners      pynput listeners (needs Input Monitoring)
voice           sounddevice / arecord sounddevice          sounddevice
"""
from __future__ import annotations

import os
import platform as _platform
import sys

SYSTEM = {"linux": "linux", "win32": "windows", "darwin": "macos"}.get(sys.platform, sys.platform)


def desktop_description() -> str:
    if SYSTEM == "windows":
        rel = _platform.release()
        return f"Windows {rel}"
    if SYSTEM == "macos":
        return f"macOS {_platform.mac_ver()[0] or ''}".strip()
    de = os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or "Linux"
    return f"{de} on X11"


def shortcut_hint() -> str:
    if SYSTEM == "macos":
        return ("This is macOS: use cmd (not ctrl) for shortcuts, e.g. cmd+l address bar, cmd+a select all, "
                "cmd+space Spotlight to open apps.")
    if SYSTEM == "windows":
        return "This is Windows: ctrl for shortcuts, the win key opens Start (type an app name, then enter)."
    return "This is Linux: ctrl for shortcuts; super opens the app menu on most desktops."


def mod_key() -> str:
    """The primary shortcut modifier: cmd on macOS, ctrl elsewhere."""
    return "cmd" if SYSTEM == "macos" else "ctrl"


def overlay_default() -> bool:
    # The Qt HUD never takes focus on any OS. The Tk fallback can take keyboard focus on
    # Windows/macOS (the agent's typing would land in it), so without Qt it's Linux-only.
    import importlib.util
    return SYSTEM == "linux" or importlib.util.find_spec("PySide6") is not None


def check_environment() -> list[str]:
    """Human-readable warnings about things that will stop OpenSkydive from working."""
    warn = []
    if SYSTEM == "linux":
        if os.environ.get("XDG_SESSION_TYPE") == "wayland" and not os.environ.get("DISPLAY"):
            warn.append("Wayland session without XWayland DISPLAY: capture and input need X11. "
                        "Log in with an X11 session (or run apps under XWayland).")
        elif os.environ.get("XDG_SESSION_TYPE") == "wayland":
            warn.append("Wayland session: only XWayland windows can be seen and controlled. An X11 session works best.")
        if not os.environ.get("DISPLAY"):
            warn.append("DISPLAY is not set.")
    if SYSTEM == "macos":
        warn.append("macOS needs three permissions for your terminal (System Settings → Privacy & Security): "
                    "Screen Recording, Accessibility and Input Monitoring. Grant them once, then restart the terminal.")
    return warn


def make_keyboard():
    if SYSTEM == "linux":
        from .actions import XTestKeyboard
        return XTestKeyboard()
    return PynputKeyboard()


class PynputKeyboard:
    """Keyboard for Windows and macOS. pynput types characters there as Unicode key
    events (SendInput KEYEVENTF_UNICODE / CGEvent strings), so any character works
    regardless of keyboard layout; combos use virtual keys."""

    ALIASES = {
        "ctrl": "ctrl", "control": "ctrl", "alt": "alt", "option": "alt", "opt": "alt", "shift": "shift",
        "cmd": "cmd", "command": "cmd", "super": "cmd", "win": "cmd", "meta": "cmd",
        "enter": "enter", "return": "enter", "esc": "esc", "escape": "esc", "tab": "tab",
        "backspace": "backspace", "delete": "delete", "del": "delete", "space": "space",
        "up": "up", "down": "down", "left": "left", "right": "right", "home": "home", "end": "end",
        "pageup": "page_up", "page_up": "page_up", "pagedown": "page_down", "page_down": "page_down",
        "insert": "insert", "menu": "menu", "capslock": "caps_lock",
        **{f"f{i}": f"f{i}" for i in range(1, 21)},
    }

    def __init__(self):
        from pynput import keyboard
        self.kb = keyboard
        self.k = keyboard.Controller()

    def key_of(self, name: str):
        n = name.strip().lower()
        if n in self.ALIASES:
            key = getattr(self.kb.Key, self.ALIASES[n], None)
            if key is None:
                raise ValueError(f"key {name!r} not available on {SYSTEM}")
            return key
        if len(n) == 1:
            return self.kb.KeyCode.from_char(n)
        raise ValueError(f"unknown key {name!r}")

    def char(self, ch: str):
        self.k.type(ch)

    def combo(self, combo: str):
        keys = [self.key_of(p) for p in combo.replace(" ", "").split("+") if p]
        for k in keys:
            self.k.press(k)
        for k in reversed(keys):
            self.k.release(k)

    def close(self):
        pass
