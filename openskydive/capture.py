"""Continuous screen stream.

Skydive replaces the screenshot -> act -> screenshot loop with a live video feed.
Hosted open models take discrete images, not a video socket, so this module
approximates a feed: a background thread grabs the screen at `fps`, keeps a
ring buffer of frames that actually changed, and lets the agent pull the
*sequence* of frames seen since its last look (with timestamps). The model
thereby sees motion and the passage of time (a page loading, a menu opening),
and capture never waits on the model or on actions.
"""
from __future__ import annotations

import base64
import io
import threading
import time
from collections import deque
from dataclasses import dataclass

import mss
import numpy as np
from PIL import Image


@dataclass
class Frame:
    t: float            # time.monotonic() when grabbed
    img: Image.Image    # downscaled RGB image (what the model sees)

    def jpeg_b64(self, quality: int = 70, scale: float = 1.0) -> str:
        buf = io.BytesIO()
        img = self.img if scale == 1.0 else self.img.resize(
            (max(1, round(self.img.width * scale)), max(1, round(self.img.height * scale))), Image.BILINEAR)
        img.save(buf, "JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode()


class ScreenStream:
    def __init__(self, fps: float = 4.0, max_side: int = 1280, keep: int = 120,
                 diff_threshold: float = 1.5, display: str | None = None):
        self.fps = fps
        self.max_side = max_side
        self.diff_threshold = diff_threshold
        self.display = display
        self.frames: deque[Frame] = deque(maxlen=keep)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._prev: bytes | None = None
        self._prev_small: np.ndarray | None = None
        self.last_significant_t = 0.0         # last change bigger than a caret/spinner
        self.significant_frac = 0.002         # fraction of (subsampled) pixels that must change
        self._want = threading.Event()        # someone needs a fresh frame right now
        self._hurry_until = 0.0               # grab fast while someone waits for the screen
        self.hurry_fps = 25.0
        self._ignore: dict = {}               # key -> ((x, y, w, h) screen rect, expiry or None)
        self._prev_cmp = None
        self.screen_w = self.screen_h = 0
        self.scale = 1.0          # model px * scale = screen px
        self.offset = (0, 0)
        self._thread = threading.Thread(target=self._run, daemon=True, name="capture")
        self._ready = threading.Event()

    # -- lifecycle -------------------------------------------------------
    def start(self) -> "ScreenStream":
        self._thread.start()
        if not self._ready.wait(5):
            raise RuntimeError("screen capture did not start (is DISPLAY set?)")
        return self

    def stop(self):
        self._stop.set()

    def ignore(self, key: str, rect, ttl: float | None = None):
        """Leave a screen rect out of change detection, e.g. OpenSkydive's own animated HUD,
        which would otherwise make every 'wait until the screen settles' run to its timeout.
        The model still sees it in the frames. rect=None removes it."""
        with self._lock:
            if rect is None:
                self._ignore.pop(key, None)
            else:
                self._ignore[key] = (tuple(rect), time.monotonic() + ttl if ttl else None)

    def _masked(self, raw):
        """The grab's pixels with ignored rects blanked (bytes for exact compare, array or None)."""
        now = time.monotonic()
        with self._lock:
            for k in [k for k, (_, exp) in self._ignore.items() if exp is not None and exp < now]:
                del self._ignore[k]
            rects = [r for r, _ in self._ignore.values()]
        if not rects:
            return raw.bgra, None
        a = np.frombuffer(raw.bgra, np.uint8).reshape(raw.height, raw.width, 4).copy()
        fx, fy = raw.width / max(1, self.screen_w), raw.height / max(1, self.screen_h)
        for x, y, w, h in rects:
            x0 = max(0, int((x - self.offset[0]) * fx)); y0 = max(0, int((y - self.offset[1]) * fy))
            x1 = min(raw.width, int((x - self.offset[0] + w) * fx) + 1); y1 = min(raw.height, int((y - self.offset[1] + h) * fy) + 1)
            if x1 > x0 and y1 > y0:
                a[y0:y1, x0:x1] = 0
        return a.tobytes(), a

    # -- capture thread --------------------------------------------------
    def _run(self):
        kw = {"display": self.display.encode()} if self.display else {}
        with mss.mss(**kw) as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            self.screen_w, self.screen_h = mon["width"], mon["height"]
            self.offset = (mon["left"], mon["top"])
            self.scale = max(1.0, max(self.screen_w, self.screen_h) / self.max_side)
            period = 1.0 / self.fps
            last_forced = 0.0
            while not self._stop.is_set():
                t0 = time.monotonic()
                forced = self._want.is_set()
                self._want.clear()
                raw = sct.grab(mon)
                bgra = raw.bgra
                # Exact comparison: a mean-diff on a thumbnail missed small changes
                # (typed characters, a list scrolling) and left the model on stale frames.
                cmp, arr = self._masked(raw)      # OpenSkydive's own HUD doesn't count as a change
                changed = cmp != self._prev_cmp
                if changed:
                    self._prev_cmp = cmp
                    # Settle detection ignores tiny changes (blinking caret, tab spinner,
                    # small animations) that would otherwise keep a page "busy" forever.
                    if arr is None:
                        arr = np.frombuffer(bgra, np.uint8).reshape(raw.height, raw.width, 4)
                    small = arr[::4, ::4, :3]
                    if self._prev_small is None or np.any(small != self._prev_small, axis=2).mean() > self.significant_frac:
                        self.last_significant_t = t0
                    self._prev_small = small.copy()
                if changed or forced or t0 - last_forced > 2.0:
                    img = Image.frombytes("RGB", raw.size, bgra, "raw", "BGRX")
                    # Resize to the model's size in *logical* units: on macOS Retina the grab is
                    # 2x the point coordinates the mouse uses, so always map from logical size.
                    target = (round(self.screen_w / self.scale), round(self.screen_h / self.scale))
                    if img.size != target:
                        img = img.resize(target, Image.BILINEAR)
                    with self._lock:
                        self.frames.append(Frame(t0, img))
                    self._prev = bgra
                    last_forced = t0
                self._ready.set()
                # While the agent waits for the screen to settle, grab fast: settle detection is
                # only as precise as the capture period (250 ms at 4 fps on every single look).
                p = 1.0 / self.hurry_fps if time.monotonic() < self._hurry_until else period
                self._want.wait(max(0.0, p - (time.monotonic() - t0)))

    # -- consumers -------------------------------------------------------
    def hurry(self, seconds: float):
        """Capture at hurry_fps for the next `seconds` (0 ends it): someone is waiting on the screen."""
        was = time.monotonic() < self._hurry_until
        self._hurry_until = time.monotonic() + seconds if seconds > 0 else 0.0
        if seconds > 0 and not was:
            self._want.set()                  # wake the capture thread out of its slow sleep

    def latest(self) -> Frame:
        with self._lock:
            return self.frames[-1]

    def fresh(self, timeout: float = 1.0) -> Frame:
        """Grab a frame now (not up to one capture period old) and return it."""
        t = time.monotonic()
        self._want.set()
        end = t + timeout
        while time.monotonic() < end:
            with self._lock:
                if self.frames and self.frames[-1].t >= t:
                    return self.frames[-1]
            time.sleep(0.005)
        return self.latest()

    def frames_since(self, t: float, max_frames: int = 3) -> list[Frame]:
        """Changed frames captured after `t`, evenly subsampled, latest always last."""
        with self._lock:
            new = [f for f in self.frames if f.t > t]
            if not new:
                new = [self.frames[-1]]
        if max_frames <= 1:
            return new[-1:]
        if len(new) <= max_frames:
            return new
        step = (len(new) - 1) / (max_frames - 1)
        return [new[round(i * step)] for i in range(max_frames)]

    def wait_for_change(self, after: float, timeout: float) -> bool:
        end = time.monotonic() + timeout
        self.hurry(timeout)
        try:
            while time.monotonic() < end:
                with self._lock:
                    if self.frames and self.frames[-1].t > after:
                        return True
                time.sleep(0.01)
            return False
        finally:
            self.hurry(0)

    def wait_significant(self, after: float, timeout: float, abort=lambda: False) -> bool:
        """Wait for a significant change to *start* after `after` (e.g. a page beginning
        to paint after Enter). Returns False if none came within `timeout`."""
        end = time.monotonic() + timeout
        self.hurry(timeout)
        try:
            while time.monotonic() < end and not abort():
                if self.last_significant_t > after:
                    return True
                time.sleep(0.01)
            return False
        finally:
            self.hurry(0)

    def wait_settled(self, quiet: float = 0.35, timeout: float = 3.0, abort=lambda: False):
        """Return once the screen has been unchanged for `quiet` seconds *counted from now*.

        Counting from the call (not from the last change) matters: right after a
        click the app may not have repainted yet, and "nothing changed recently"
        would otherwise return at once and hand the model a stale screen."""
        start = time.monotonic()
        end = start + timeout
        self.hurry(timeout)
        try:
            while time.monotonic() < end and not abort():
                last = max(self.last_significant_t, start)
                if time.monotonic() - last >= quiet:
                    return
                time.sleep(0.01)
        finally:
            self.hurry(0)

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        return (round(x * self.scale) + self.offset[0], round(y * self.scale) + self.offset[1])

    @property
    def model_size(self) -> tuple[int, int]:
        return (round(self.screen_w / self.scale), round(self.screen_h / self.scale))
