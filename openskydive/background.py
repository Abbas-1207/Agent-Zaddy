"""Background mode (beta, Linux): OpenSkydive works on its own invisible screen.

A private X server (Xvfb) gives the agent a screen, mouse and keyboard of its own, so you
keep using yours. It browses with its own persistent browser profile (~/.openskydive/background/),
which you can sign in to once with sign_in_browser(): that opens the same profile on your
screen. The pill stays on your screen, and the app shows a live preview of the background
screen (preview_path(), refreshed about once a second).

Limits: Linux with X11 only; needs Xvfb (package `xvfb`) and Chrome, Chromium or Firefox.
Esc Esc can't reach the background screen: use Stop on the pill or in the app.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config

SIZE = (1280, 800)
BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser",
            "microsoft-edge", "firefox")


def _die_with_parent():
    """Linux: the X server and browser get SIGTERM if OpenSkydive dies, even if it's killed outright."""
    try:
        import ctypes
        import signal
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)   # PR_SET_PDEATHSIG
    except Exception:
        pass


def browser() -> str | None:
    for b in BROWSERS:
        if shutil.which(b):
            return b
    return None


def available() -> tuple[bool, str]:
    """(usable, why not)."""
    if not sys.platform.startswith("linux"):
        return False, "Linux only for now"
    if not shutil.which("Xvfb"):
        return False, "needs Xvfb: sudo apt install xvfb"
    if not browser():
        return False, "needs Chrome, Chromium or Firefox"
    return True, ""


def profile_dir(name: str | None = None) -> Path:
    name = name or browser() or "browser"
    kind = "firefox" if "firefox" in name else "chromium"
    return config.home() / "background" / kind


def preview_path() -> Path:
    return config.home() / "background" / "preview.jpg"


def _browser_cmd(name: str, url: str, size=SIZE) -> list[str]:
    prof = profile_dir(name)
    prof.mkdir(parents=True, exist_ok=True)
    if "firefox" in name:
        return [name, "--profile", str(prof), "--width", str(size[0]), "--height", str(size[1]), url]
    return [name, f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check",
            "--window-position=0,0", f"--window-size={size[0]},{size[1]}", url]


def browser_in_use() -> bool:
    """Is the background browser profile open somewhere (e.g. a background task is running)?"""
    lock = profile_dir() / "SingletonLock"           # Chromium: a symlink "host-pid"
    try:
        pid = int(os.readlink(lock).rsplit("-", 1)[1])
        os.kill(pid, 0)
        return True
    except (OSError, ValueError, IndexError):
        pass
    return (profile_dir() / "lock").is_symlink()     # Firefox


def sign_in_browser(url: str = "https://github.com/login"):
    """Open the background profile on the user's own screen, to sign in to sites once."""
    name = browser()
    if not name:
        raise RuntimeError("no supported browser found")
    return subprocess.Popen(_browser_cmd(name, url, (1100, 800)), stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


class Screen:
    """A private X screen with a browser on it."""

    def __init__(self, size=SIZE):
        ok, why = available()
        if not ok:
            raise RuntimeError(f"background mode: {why}")
        self.size = size
        n = next(n for n in range(90, 400)
                 if not Path(f"/tmp/.X11-unix/X{n}").exists() and not Path(f"/tmp/.X{n}-lock").exists())
        self.display = f":{n}"
        self.x = subprocess.Popen(["Xvfb", self.display, "-screen", "0", f"{size[0]}x{size[1]}x24",
                                   "-nolisten", "tcp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  preexec_fn=_die_with_parent)
        sock = Path(f"/tmp/.X11-unix/X{n}")
        end = time.monotonic() + 5
        while not sock.exists():
            if self.x.poll() is not None or time.monotonic() > end:
                raise RuntimeError("background mode: Xvfb did not start")
            time.sleep(0.05)
        self.browser_name = browser()
        import atexit
        atexit.register(self.close)
        self.browser: subprocess.Popen | None = None
        self._stop = threading.Event()

    def open_url(self, url: str):
        """Open a page in the background browser (starting it if needed)."""
        env = {**os.environ, "DISPLAY": self.display}
        env.pop("WAYLAND_DISPLAY", None)
        # With the browser already running on this profile, the same command opens a tab in it.
        p = subprocess.Popen(_browser_cmd(self.browser_name, url, self.size), env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=_die_with_parent)
        if self.browser is None or self.browser.poll() is not None:
            self.browser = p

    def start_preview(self, stream, every: float = 1.0):
        """Keep a small JPEG of the background screen for the app's live preview."""
        out = preview_path()
        out.parent.mkdir(parents=True, exist_ok=True)

        def run():
            last = None
            while not self._stop.wait(every):
                try:
                    f = stream.latest()
                except Exception:
                    continue
                if f is last:
                    continue
                last = f
                img = f.img.copy()
                img.thumbnail((640, 400))
                tmp = out.with_suffix(".tmp")
                img.save(tmp, "JPEG", quality=70)
                os.replace(tmp, out)
        threading.Thread(target=run, daemon=True, name="preview").start()

    def close(self):
        self._stop.set()
        for p in (self.browser, self.x):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(3)
                except subprocess.TimeoutExpired:
                    p.kill()
        try:
            preview_path().unlink()
        except OSError:
            pass
