"""Talking back: speak the agent's replies when you spoke to it.

Uses Piper (a local neural voice, `pip install piper-tts`) when it's installed. The voice model
(~60 MB) is downloaded once into ~/.openskydive/voices. Until then, or without Piper, it uses the
system voice: `say` on macOS, SAPI on Windows, spd-say / espeak-ng on Linux.

While it speaks, `speaking()` is true (the microphone ignores itself) and `on_level` gets the
loudness every ~60 ms, so the pill's face can move its mouth in time with the words.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

VOICE = "en_US-lessac-medium"
MAX_CHARS = 400
FRAME_S = 0.06

_speaking_until = 0.0


def speaking() -> bool:
    """True while talking and for a moment after (so the mic doesn't hear the tail of it)."""
    return time.monotonic() < _speaking_until


def _mark(seconds: float):
    global _speaking_until
    _speaking_until = max(_speaking_until, time.monotonic() + seconds + 0.4)


def speakable(text: str) -> str:
    """Markdown and links → a short sentence or two that sounds right out loud."""
    t = re.sub(r"```.*?```", " ", str(text), flags=re.S)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)            # [label](url) → label
    t = re.sub(r"https?://\S+", "the link", t)
    t = re.sub(r"[*_`#>|]+", "", t)
    t = re.sub(r"^\s*[-•]\s*", "", t, flags=re.M)
    t = " ".join(t.split())
    if len(t) > MAX_CHARS:                                     # stop at a sentence end
        cut = max(t.rfind(". ", 0, MAX_CHARS), t.rfind("! ", 0, MAX_CHARS), t.rfind("? ", 0, MAX_CHARS))
        t = t[:cut + 1] if cut > 80 else t[:MAX_CHARS].rsplit(" ", 1)[0] + "…"
    return t


class Speaker:
    """speak(text) queues a line; one plays at a time; stop() cuts it off."""

    def __init__(self, home: Path, on_level=None, voice: str = VOICE):
        self.home, self.on_level, self.voice_name = Path(home), on_level, voice
        self._piper = None
        self._piper_failed = False
        self._q: list[str] = []
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._proc = None
        self._downloading = False
        self.idle = threading.Event()
        self.idle.set()
        # OPENSKYDIVE_TTS_RECORD=dir: write each line to dir/<unix time>.wav instead of playing it
        # (for demo videos and tests; the mouth still moves in real time).
        self.record = os.environ.get("OPENSKYDIVE_TTS_RECORD") or None
        threading.Thread(target=self._loop, daemon=True, name="tts").start()

    def wait(self, timeout: float = 30.0) -> bool:
        """Block until everything queued has been said (or timeout)."""
        return self.idle.wait(timeout)

    # -- public ----------------------------------------------------------------
    def speak(self, text: str):
        t = speakable(text)
        if not t:
            return
        with self._cv:
            self._q.append(t)
            self.idle.clear()
            self._cv.notify()

    def stop(self):
        with self._cv:
            self._q.clear()
        self._stop.set()
        self.idle.set()
        p = self._proc
        if p and p.poll() is None:
            p.terminate()

    def engine(self) -> str:
        if self._load_piper():
            return "piper"
        return _system_cmd("x")[0] if _system_cmd("x") else "none"

    # -- internals ---------------------------------------------------------------
    def _loop(self):
        while True:
            with self._cv:
                while not self._q:
                    self._cv.wait()
                text = self._q.pop(0)
            self._stop.clear()
            try:
                if self.record and not self._load_piper():   # recording: never out loud, wait for Piper
                    t0 = time.monotonic()
                    while self._downloading and time.monotonic() - t0 < 120:
                        time.sleep(0.2)
                if self._load_piper():
                    self._say_piper(text)
                elif not self.record:
                    self._say_system(text)
            except Exception as e:                    # never let speech take the agent down
                print(f"openskydive · couldn't speak: {e}", file=sys.stderr)
            finally:
                if self.on_level:
                    self.on_level(None)               # mouth closed
                with self._cv:
                    if not self._q:
                        self.idle.set()

    def _voices(self) -> Path:
        d = self.home / "voices"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _load_piper(self):
        if self._piper is not None or self._piper_failed:
            return self._piper
        try:
            from piper_tts import PiperVoice
        except Exception:
            try:
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    from piper import PiperVoice  # older name
            except Exception:
                self._piper_failed = True
                return None
        model = self._voices() / f"{self.voice_name}.onnx"
        if not model.exists() or not model.with_suffix(".onnx.json").exists():
            if not self._downloading:             # fetch it in the background; system voice meanwhile
                self._downloading = True
                threading.Thread(target=self._download, daemon=True, name="tts-download").start()
            return None
        try:
            self._piper = PiperVoice.load(str(model))
        except Exception as e:
            print(f"openskydive · the Piper voice didn't load ({e}); using the system voice", file=sys.stderr)
            self._piper_failed = True
        return self._piper

    def _download(self):
        try:
            try:
                from piper_tts.download_voices import download_voice
            except Exception:
                from piper.download_voices import download_voice
            download_voice(self.voice_name, self._voices())
        except Exception as e:
            print(f"openskydive · couldn't download the voice ({e}); using the system voice", file=sys.stderr)
            self._piper_failed = True
        finally:
            self._downloading = False

    def _say_piper(self, text: str):
        import numpy as np
        chunks = list(self._piper.synthesize(text))
        if not chunks or self._stop.is_set():
            return
        rate = chunks[0].sample_rate
        audio = np.concatenate([c.audio_int16_array for c in chunks]).astype(np.int16)
        frame = int(rate * FRAME_S)
        levels = [float(np.sqrt(np.mean(audio[i:i + frame].astype(np.float32) ** 2)))
                  for i in range(0, len(audio), frame)]
        peak = max(levels) or 1.0
        levels = [min(1.0, lv / (peak * 0.6)) for lv in levels]
        _mark(len(audio) / rate)
        if self.record:
            import wave
            Path(self.record).mkdir(parents=True, exist_ok=True)
            with wave.open(str(Path(self.record) / f"{time.time():.3f}.wav"), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
                w.writeframes(audio.tobytes())
            sd = None
        else:
            import sounddevice as sd
            sd.play(audio, rate)
        t0 = time.monotonic()
        for i, lv in enumerate(levels):           # drive the mouth in step with the audio
            if self._stop.is_set():
                if sd:
                    sd.stop()
                return
            if self.on_level:
                self.on_level(lv)
            _mark(max(0.0, len(audio) / rate - (time.monotonic() - t0)))
            delay = t0 + (i + 1) * FRAME_S - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        if sd:
            sd.wait()

    def _say_system(self, text: str):
        cmd = _system_cmd(text)
        if not cmd:
            return
        est = max(1.0, len(text.split()) / 2.7)   # ~160 words a minute: a mouth that moves for as long
        _mark(est)
        self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0, i = time.monotonic(), 0
        while self._proc.poll() is None:
            if self._stop.is_set():
                self._proc.terminate()
                return
            if self.on_level:                     # no real levels from a system voice: a steady babble
                self.on_level(0.35 + 0.5 * abs(((i * 7) % 11) / 10 - 0.5))
            _mark(0.5)
            i += 1
            time.sleep(FRAME_S * 2)
            if time.monotonic() - t0 > est * 3 + 10:
                self._proc.terminate()
                break


def _system_cmd(text: str) -> list[str] | None:
    if sys.platform == "darwin" and shutil.which("say"):
        return ["say", text]
    if sys.platform == "win32":
        safe = text.replace("'", "''")
        return ["powershell", "-NoProfile", "-Command",
                "Add-Type -AssemblyName System.Speech; "
                f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')"]
    if shutil.which("spd-say"):
        return ["spd-say", "--wait", text]
    for e in ("espeak-ng", "espeak"):
        if shutil.which(e):
            return [e, text]
    return None


if __name__ == "__main__":                       # `python -m openskydive.tts --check`: which voice engines load
    try:
        try:
            from piper_tts import PiperVoice  # noqa: F401
        except Exception:
            from piper import PiperVoice  # noqa: F401
        print("piper: ok")
    except Exception as e:
        print(f"piper: missing ({e})")
    print("system voice:", (_system_cmd("x") or ["none"])[0])
