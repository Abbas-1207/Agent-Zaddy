"""User settings shared by the UltraDive app, the CLI and the HUD.

Stored as JSON in ~/.ultradive/config.json (or $ULTRADIVE_HOME/config.json). Command-line flags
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
    "voice_pause": "normal",     # short | normal | long: how long a pause ends what you said
    "talk_back": False,          # speak replies aloud when you spoke to it
    "smooth_mouse": False,       # glide the pointer instead of jumping
    "tts_voice": "piper:en_US-lessac-medium",   # see tts.VOICES
    "wake_word": False,          # only respond after "Hey Sky"
    "camera": False,             # Beta: the agent can look through the webcam
    "camera_device": "",         # "" = the first camera; a number or a video file also work
    "confirm_seconds": 3.0,
    "guard_model": None,         # None = the CLI's default reviewer; '' = off
    "transcripts": True,
    "theme": "system",
    "plugins": {},           # system | light | dark
    "overlay": True,
    "hotkeys": {},               # action -> "Ctrl+Alt+Space"; missing = the default, "" = off (hotkeys.py)
    "servers": {},               # provider -> base URL override (local servers)
    "beta": {"background": False, "background_pill": False, "memory": False, "wait_for_idle": True,
             "windows": False},
    "app": {                     # the desktop app's window, restored when it reopens
        "geometry": None,
        "page": 0,
        "draft": "",             # an unsent request in the Run box
    },
    "hud": {
        "reduce_motion": False,
        "face": False,           # a little face instead of the state glyph
        "face_style": "classic", # see faces.STYLES
        "follow_cursor": False,  # the pill stays next to the mouse pointer
        "remember_position": True,
        "position": None,        # [x, y] of the pill's top-left, saved when you drag it
    },
}

# config key -> CLI argument (dest)
_CLI = {"model": "model", "speed": "speed", "mode": "mode", "voice": "voice", "transcribe": "transcribe",
        "whisper_model": "whisper_model", "language": "language", "confirm_seconds": "confirm_seconds",
        "guard_model": "guard_model", "overlay": "overlay"}


_migrated = False


def home() -> Path:
    """~/.ultradive. UltraDive was called OpenSkydive, and before that OpenDive: the newest of their
    folders (~/.openskydive, else ~/.opendive) is copied over once."""
    env = os.environ.get("ULTRADIVE_HOME") or os.environ.get("OPENSKYDIVE_HOME") or os.environ.get("OPENDIVE_HOME")
    if env:
        return Path(env)
    new = Path.home() / ".ultradive"
    global _migrated
    if not _migrated:
        _migrated = True
        for name in (".openskydive", ".opendive"):
            old = Path.home() / name
            if old.is_dir() and not new.exists():
                import shutil
                try:
                    shutil.copytree(old, new, symlinks=True,
                                    ignore=shutil.ignore_patterns("Singleton*", "*.lock", "lock"))
                except Exception:
                    pass                  # a partial copy is still better than nothing; the old one stays intact
                break
    return new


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


def _read_secrets() -> dict:
    try:
        return json.loads(_secrets().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def api_key(provider: str) -> str:
    """The saved key for a provider (openrouter, openai, anthropic, gemini, …), or ''."""
    return _read_secrets().get(f"{provider}_api_key", "")


def set_api_key(provider: str, key: str) -> None:
    """Save (or with '' remove) a provider's key, in a file only this user can read."""
    data = _read_secrets()
    if key:
        data[f"{provider}_api_key"] = key
    else:
        data.pop(f"{provider}_api_key", None)
    p = _secrets()
    p.parent.mkdir(parents=True, exist_ok=True)
    if not data:
        p.unlink(missing_ok=True)
        return
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def export_keys() -> None:
    """Put saved keys into the environment (a key already in the environment wins)."""
    from .model import PROVIDERS
    for prov, (_, _, env, _) in PROVIDERS.items():
        k = api_key(prov)
        if env and k and not os.environ.get(env):
            os.environ[env] = k


def openrouter_key() -> str:
    return api_key("openrouter")


def set_openrouter_key(key: str) -> None:
    set_api_key("openrouter", key)
