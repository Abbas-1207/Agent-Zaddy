"""Check-ins and schedules: time-based triggers for the agent.

Two kinds, both set by the agent itself when you ask for them:

  later     {"a":"later","in":600,"text":"see if the build passed"}
            Pause the current task, free the screen, and come back to it after `in` seconds
            (a fresh look, with the note). Like a person saying "I'll check again in 10 minutes".
  schedule  {"a":"schedule","text":"check my calendar for today","at":"09:00","every":"day"}
            {"a":"schedule","text":"check the inbox for a reply from Sam","in":1800,"every":3600}
            A request that runs at a time, once or repeating. Saved in ~/.ultradive/schedule.json,
            so it survives restarts; it fires while an UltraDive session is open (the app, or
            `ultradive -i`). You can list and remove them in the app (Settings → Beta).
"""
from __future__ import annotations

import datetime as dt
import json
import time
import uuid

from . import config

EVERY_WORDS = {"minute": 60, "hour": 3600, "day": 86400, "daily": 86400, "week": 604800, "weekly": 604800,
               "hourly": 3600}
MIN_EVERY = 60          # never more often than once a minute


def path():
    return config.home() / "schedule.json"


def load() -> list[dict]:
    try:
        items = json.loads(path().read_text(encoding="utf-8"))
        return [i for i in items if isinstance(i, dict) and i.get("text") and i.get("next")]
    except (OSError, ValueError):
        return []


def save(items: list[dict]):
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1), encoding="utf-8")
    tmp.replace(p)


def _seconds(v) -> float | None:
    if v in (None, "", 0, False):
        return None
    if isinstance(v, str) and v.strip().lower() in EVERY_WORDS:
        return float(EVERY_WORDS[v.strip().lower()])
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def first_time(at: str | None, in_s, now: float | None = None) -> float:
    """Epoch seconds of the first run: `at` "HH:MM" (today, or tomorrow if past) or `in` seconds."""
    now = now or time.time()
    if at:
        h, m = (int(x) for x in str(at).strip().split(":")[:2])
        d = dt.datetime.fromtimestamp(now).replace(hour=h, minute=m, second=0, microsecond=0)
        if d.timestamp() <= now:
            d += dt.timedelta(days=1)
        return d.timestamp()
    return now + max(0.0, _seconds(in_s) or 0.0)


def add(text: str, at: str | None = None, in_s=None, every=None) -> dict:
    every_s = _seconds(every)
    if every_s is not None:
        every_s = max(MIN_EVERY, every_s)
    item = {"id": uuid.uuid4().hex[:8], "text": " ".join(str(text).split())[:300],
            "next": first_time(at, in_s if (in_s or at) else (every_s or 0)), "every": every_s,
            "created": time.time()}
    items = load()
    items.append(item)
    save(items)
    return item


def remove(item_id: str):
    save([i for i in load() if i.get("id") != item_id])


def due(now: float | None = None, *, limit: int | None = None) -> list[dict]:
    """Pop the items that are due: one-offs are removed, repeating ones move to their next time."""
    now = now or time.time()
    items, fired, keep = load(), [], []
    for i in items:
        if i["next"] <= now and (limit is None or len(fired) < limit):
            fired.append(i)
            if i.get("every"):
                n = i["next"]
                while n <= now:                  # skip runs missed while UltraDive was closed
                    n += i["every"]
                keep.append({**i, "next": n})
        else:
            keep.append(i)
    if fired:
        save(keep)
    return fired


def describe(i: dict) -> str:
    when = dt.datetime.fromtimestamp(i["next"]).strftime("%a %H:%M")
    every = i.get("every")
    rep = ""
    if every:
        rep = next((f", every {w}" for w, s in (("week", 604800), ("day", 86400), ("hour", 3600)) if every == s),
                   f", every {every / 60:g} min")
    return f"{i['text']}  ·  next {when}{rep}"


def clock(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch).strftime("%H:%M")


def user_busy(enabled: bool, background: bool, last_activity: float, idle_needed: float = 30.0,
              now: float | None = None, since: float | None = None) -> bool:
    """Should a timed run wait? Yes while the user has used the mouse or keyboard in the last
    `idle_needed` s, unless that's switched off or UltraDive works on its own (background) screen.
    With `since` (a monotonic time), only activity after it counts: someone who asked for a check-in and
    hasn't touched anything since is watching, not busy."""
    if not enabled or background:
        return False
    if since is not None and last_activity <= since:
        return False
    return (now if now is not None else time.monotonic()) - last_activity < idle_needed
