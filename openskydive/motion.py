"""Smooth mouse movement: the path the pointer glides along (no display needed)."""
from __future__ import annotations

import math


def smooth_path(start, end, hz: int = 120):
    """Points for a human-looking glide: ease-in-out timing along a gentle arc.
    0.18 s for short hops up to 0.5 s across the screen."""
    (sx, sy), (tx, ty) = start, end
    dx, dy = tx - sx, ty - sy
    dist = math.hypot(dx, dy)
    dur = min(0.5, 0.18 + dist / 2400)
    n = max(2, int(dur * hz))
    bend = min(60.0, dist * 0.12)                      # sideways bulge, perpendicular to the line
    nx, ny = (-dy / dist, dx / dist) if dist else (0.0, 0.0)
    pts = []
    for i in range(1, n + 1):
        u = i / n
        e = 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2     # ease in-out (cubic)
        arc = math.sin(math.pi * e) * bend
        pts.append((round(sx + dx * e + nx * arc), round(sy + dy * e + ny * arc)))
    pts[-1] = (round(tx), round(ty))
    return pts
