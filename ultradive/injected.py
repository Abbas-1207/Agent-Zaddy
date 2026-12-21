"""Telling our own synthetic input apart from the user's.

The input listeners see the pointer moves UltraDive makes as well as the user's. On a busy
machine the X server (or the OS hook) can deliver them late, after the pointer has already moved
on, so "is it where we last put it?" isn't enough: we remember every point we moved through for a
couple of seconds, and a move event that lands on one of them is ours."""
from __future__ import annotations

import time
from collections import deque


class RecentPoints:
    def __init__(self, keep_s: float = 2.0, near: int = 4, maxlen: int = 1024):
        self.keep_s, self.near = keep_s, near
        self._pts: deque[tuple[float, float, float]] = deque(maxlen=maxlen)

    def add(self, x: float, y: float, now: float | None = None):
        self._pts.append((x, y, time.monotonic() if now is None else now))

    def ours(self, x: float, y: float, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        for px, py, t in reversed(self._pts):
            if now - t > self.keep_s:
                break
            if abs(x - px) + abs(y - py) < self.near:
                return True
        return False
