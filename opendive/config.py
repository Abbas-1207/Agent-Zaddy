"""User settings shared by the OpenDive app, the CLI and the HUD.

Stored as JSON in ~/.opendive/config.json (or $OPENDIVE_HOME/config.json). Command-line flags
always win over saved settings. The OpenRouter key, if you save one, goes in a separate
file readable only by you (secrets.json, mode 600), never in config.json.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULTS: dict = {
    "model": "",                 # '' = the CLI's built-in default
    "speed": "default",          # default | fastest
    "mode": "dive",              # dive | classic
    "voice": False,
    "transcribe": "auto",        # auto | local | remote | off
    "whisper_model": "base",
    "language": "",
    "confirm_seconds": 3.0,
    "guard_model": None,         # None = the CLI's default reviewer; '' = off
    "transcripts": True,
    "overlay": True,
    "hud": {
        "reduce_motion": False,
        "remember_position": True,
        "position": None,        # [x, y] of the pill's top-left, saved when you drag it
    },
}

# config key -> CLI argument (dest)
_CLI = {"model": "model", "speed": "speed", "mode": "mode", "voice": "voice", "transcribe": "transcribe",
        "whisper_model": "whisper_model", "language": "language", "confirm_seconds": "confirm_seconds",
        "guard_model": "guard_model", "overlay": "overlay"}


def home() -> Path:
    return Path(os.environ.get("OPENDIVE_HOME") or Path.home() / ".opendive")


def path() -> Path:
    return home() / "config.json"


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def load() -> dict:
    try:
        saved = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return _merge(DEFAULTS, saved if isinstance(saved, dict) else {})


def save(cfg: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    tmp.replace(p)


def update(**changes) -> dict:
    cfg = load()
    for k, v in changes.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k] = _merge(cfg[k], v)
        else:
            cfg[k] = v
    save(cfg)
    return cfg


def cli_defaults() -> dict:
    """Saved settings as argparse defaults (flags given on the command line still win)."""
    cfg = load()
    out = {}
    for key, dest in _CLI.items():
        v = cfg.get(key)
        if v is None or v == "" and key in ("model", "language"):
            continue
        out[dest] = v
    if not cfg.get("transcripts", True):
        out["no_transcript"] = True
    return out


# -- the OpenRouter key -----------------------------------------------------------------
def _secrets() -> Path:
    return home() / "secrets.json"


def openrouter_key() -> str:
    try:
        return json.loads(_secrets().read_text(encoding="utf-8")).get("openrouter_api_key", "")
    except (OSError, ValueError):
        return ""


def set_openrouter_key(key: str) -> None:
    p = _secrets()
    p.parent.mkdir(parents=True, exist_ok=True)
    if not key:
        p.unlink(missing_ok=True)
        return
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"openrouter_api_key": key}, f)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
