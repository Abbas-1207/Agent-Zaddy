"""Settings apply the moment you change them, also in a session that's already running.

The agent process watches ~/.openskydive/config.json. When it changes, `LiveSettings.apply` updates the running
pieces (the mouse, the voice, the safety checks, the prompt, …). The pill watches the same file for its own
settings (overlay_qt.py). A few settings can't change inside a running process (`RESTART`): the app starts a new
session for those as soon as it's idle, and the terminal says they apply next time.
"""
from __future__ import annotations

import os
import sys
import threading
import time

from . import config

# Settings that need a new session: the model connection, the speech model, a different screen.
RESTART = {"model", "servers", "whisper_model", "transcribe", "overlay", "beta.background", "beta.background_pill"}
# Handled elsewhere (the pill, or the app itself), or not about a running session.
IGNORE_PREFIXES = ("hud.",)
IGNORE = {"theme", "voice", "app", "updates", "plugins_ok", "onboarded"}


def flatten(cfg: dict) -> dict:
    """Top-level keys, with "beta" and "hud" spread out as "beta.memory", "hud.face", …"""
    out = {}
    for k, v in (cfg or {}).items():
        if k in ("beta", "hud") and isinstance(v, dict):
            for k2, v2 in v.items():
                out[f"{k}.{k2}"] = v2
        else:
            out[k] = v
    return out


def changed_keys(old: dict, new: dict) -> set[str]:
    a, b = flatten(old), flatten(new)
    return {k for k in set(a) | set(b) if a.get(k) != b.get(k)}


def needs_restart(keys) -> set[str]:
    return set(keys) & RESTART


class LiveSettings:
    """Polls the settings file and applies what changed. `ctx` is the running session (see cli.py)."""

    def __init__(self, ctx, interval: float = 0.4, log=None):
        self.ctx = ctx
        self.interval = interval
        self.log = log or (lambda m: print(m, file=sys.stderr, flush=True))
        self._cfg = config.load()
        self._stamp = self._mtime()
        self._stop = threading.Event()

    @staticmethod
    def _mtime():
        try:
            return os.stat(config.path()).st_mtime_ns
        except OSError:
            return None

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="live-settings").start()
        return self

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(self.interval):
            st = self._mtime()
            if st == self._stamp:
                continue
            self._stamp = st
            time.sleep(0.05)                  # let the writer finish
            try:
                new = config.load()
            except Exception:
                continue
            keys = changed_keys(self._cfg, new)
            self._cfg = new
            if keys:
                try:
                    self.apply(keys, new)
                except Exception as e:        # a bad value must never take the session down
                    self.log(f"openskydive · couldn't apply settings: {e}")

    # -----------------------------------------------------------------------------------------
    def apply(self, keys: set[str], cfg: dict):
        c = self.ctx
        keys = {k for k in keys if k not in IGNORE and not k.startswith(IGNORE_PREFIXES)}
        if not keys:
            return
        beta = cfg.get("beta") or {}
        agent, st = c.agent, c.agent.cfg
        prompt = False

        if "hotkeys" in keys and getattr(c, "hotkeys", None):
            c.hotkeys.update(cfg.get("hotkeys") or {})
        if "smooth_mouse" in keys:
            c.ex.smooth = bool(cfg.get("smooth_mouse"))
        if "speed" in keys:
            sp = c.speeds.get(cfg.get("speed") or "default", c.speeds["default"])
            st.frames, st.jpeg_quality, st.settle_quiet = sp["frames"], sp["jpeg"], sp["quiet"]
            c.ex.cursor_speed = sp["cursor"]
        if "mode" in keys and cfg.get("mode") in ("dive", "classic"):
            st.mode = cfg["mode"]
            prompt = True
        if "confirm_seconds" in keys:
            try:
                st.confirm_seconds = float(cfg.get("confirm_seconds") or 0)
            except (TypeError, ValueError):
                pass
        if "guard_model" in keys:
            agent.reviewer = c.make_reviewer(cfg.get("guard_model"))
        if "transcripts" in keys:
            on = bool(cfg.get("transcripts", True))
            if on and not agent.tx.enabled:
                from .transcript import Transcript
                agent.tx = Transcript(None, model=c.model, enabled=True)
            elif not on:
                agent.tx.enabled = False

        # voice ---------------------------------------------------------------------------
        if keys & {"talk_back", "tts_voice"}:
            want = bool(cfg.get("talk_back")) and c.voice_on
            if agent.speaker and (not want or "tts_voice" in keys):
                agent.speaker.stop()
                agent.speaker = None
            if want and not agent.speaker:
                from . import tts
                agent.speaker = tts.Speaker(config.home(), on_level=getattr(c.ov, "mouth", None),
                                            voice=cfg.get("tts_voice") or tts.DEFAULT)
        if "wake_word" in keys and c.voice is not None:
            from .transcribe import WakeGate
            gate = WakeGate() if cfg.get("wake_word") else None
            c.wake["gate"] = gate
            c.voice.gate = gate
            print("🎙  say \u201cHey Sky\u201d to start a request" if gate else
                  "🎙  listening… (speak your request; Esc Esc stops a task)", flush=True)
        if "voice_pause" in keys and c.mic is not None:
            c.mic.pause_s = {"short": 0.8, "normal": 1.2, "long": 2.0}.get(str(cfg.get("voice_pause")), 1.2)
        if "language" in keys and c.transcriber is not None and hasattr(c.transcriber, "language"):
            c.transcriber.language = cfg.get("language") or None

        # Beta and extensions -------------------------------------------------------------
        if "beta.memory" in keys:
            st.memory = bool(beta.get("memory"))
            prompt = True
        if "beta.wait_for_idle" in keys:
            agent.defer_when_busy = bool(beta.get("wait_for_idle", True))
        if "beta.windows" in keys:
            st.windows = bool(beta.get("windows"))
            if st.windows and not agent.windows:
                from .window import Windows
                agent.windows = Windows(display=c.display)
            prompt = True
        if keys & {"camera", "camera_device"}:
            if agent.camera:
                agent.camera.close()
                agent.camera = None
            if cfg.get("camera"):
                from . import camera
                ok, why = camera.available()
                if ok:
                    agent.camera = camera.Camera(cfg.get("camera_device") or "")
                else:
                    self.log(f"openskydive · camera: {why}")
            st.camera = agent.camera is not None
            prompt = True
        if "plugins" in keys and c.plugins_on:
            from . import plugins as _plugins
            reg = _plugins.Registry([pl for pl in _plugins.load() if not pl.error])
            agent.plugins = reg or None
            self.log("openskydive · plugins: " + (", ".join(sorted(reg.actions)) or "none"))
            prompt = True
        if "mcp_servers" in keys and c.mcp_on:
            threading.Thread(target=self._swap_mcp, args=(cfg.get("mcp_servers") or {},), daemon=True).start()

        if prompt:
            agent.rebuild_prompt()
        later = needs_restart(keys)
        if later and not c.managed:          # the app restarts the session itself
            self.log("openskydive · applies when you next start openskydive: " + ", ".join(sorted(later)))

    def _swap_mcp(self, servers: dict):
        """MCP servers take a moment to start: connect the new set first, then swap and close the old one."""
        agent = self.ctx.agent
        hub = None
        if any(isinstance(v, dict) and not v.get("disabled") for v in servers.values()):
            from .mcp import Hub
            hub = Hub(servers, log=self.log)
        old, agent.mcp = agent.mcp, (hub or None)
        agent.rebuild_prompt()
        if hub:
            self.log("openskydive · MCP: " + ", ".join(f"{n} ({len(s.tools)} tools)" for n, s in hub.servers.items()))
        else:
            self.log("openskydive · MCP: none")
        if old:
            old.close()
