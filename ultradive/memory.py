"""Memory (beta): short facts the agent learns about you, kept between sessions.

The agent saves a fact with {"a":"remember","text":"..."} when it learns something that will
help with later requests (your name, the apps and sites you use, how you like things done).
Facts live in a plain Markdown list, ~/.agent-zaddy/memory.md, on this computer only. You can
read, edit or clear it in the app (Settings → Beta) or in any text editor. They're added
to the model's instructions at the start of each session.

Anything that looks like a secret (passwords, codes, keys, card numbers) is refused.
"""
from __future__ import annotations

import re

from . import config

MAX_FACTS = 100
MAX_LEN = 200
HEADER = ("# What AGENT ZADDY knows about you\n\n"
          "One fact per line. Edit or delete lines freely; AGENT ZADDY reads this at the start of each session.\n\n")

_SECRET = re.compile(
    r"pass(word|wd|code|phrase)|\bpin\b|\botp\b|one[- ]time code|2fa|security (code|answer)|\bcvv\b|\bcvc\b"
    r"|api[ _-]?key|secret|token|private key|seed phrase|recovery (code|phrase)|social security|\bssn\b"
    r"|\b(?:\d[ -]?){13,19}\b"                          # card-like numbers
    r"|\b(sk|pk|rk|ghp|gho|xox[abp])[-_][A-Za-z0-9_-]{8,}",  # key-like strings
    re.I)


def path():
    return config.home() / "memory.md"


def load() -> list[str]:
    try:
        text = path().read_text(encoding="utf-8")
    except OSError:
        return []
    return [ln[2:].strip() for ln in text.splitlines() if ln.startswith("- ") and ln[2:].strip()]


def save(facts: list[str]):
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(HEADER + "".join(f"- {f}\n" for f in facts[-MAX_FACTS:]), encoding="utf-8")
    try:
        p.chmod(0o600)
    except OSError:
        pass


def add(fact: str) -> tuple[bool, str]:
    """Remember a fact. Returns (saved, reason if not)."""
    fact = " ".join(str(fact or "").split())[:MAX_LEN].strip()
    if len(fact) < 3:
        return False, "empty"
    if _SECRET.search(fact):
        return False, "looks like a secret: never stored"
    facts = load()
    low = fact.lower().rstrip(".")
    if any(f.lower().rstrip(".") == low for f in facts):
        return False, "already known"
    facts.append(fact)
    save(facts)
    return True, ""


def clear():
    try:
        path().unlink()
    except OSError:
        pass


def prompt_block() -> str:
    """The memory section of the system prompt."""
    facts = load()
    known = ("What you already know about the user, from earlier sessions (it may be out of date; what the user "
             "says now wins):\n" + "\n".join(f"- {f}" for f in facts)) if facts else \
        "You don't know anything about the user yet."
    return (f"\n{known}\n"
            "Memory: when you learn a lasting fact about the user that will help with future requests (their name, "
            "the apps, sites and accounts they use, preferences such as language, units or how they like things done), "
            "emit {\"a\":\"remember\",\"text\":\"short fact\"} once, alongside your other actions. Only facts about the "
            "user from what they say or clearly choose, not things merely seen on screen. Never remember passwords, "
            "codes, keys, card or ID numbers, or other people's private information.")
