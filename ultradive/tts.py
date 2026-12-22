"""Talking back: speak the agent's replies when you spoke to it.

Neural voices that run on this computer: Piper (`piper-tts`, ~60 MB per voice) or Kokoro (`kokoro-onnx`,
~115 MB for all its voices), downloaded once into ~/.agent-zaddy/voices. Until then, or without them,
it uses the system voice: `say` on macOS, SAPI on Windows, spd-say / espeak-ng on Linux.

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

VOICE = "en_US-ryan-medium"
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


# The voices in Settings → Voice. "piper:<voice>" and "kokoro:<voice>" are neural voices that run on
# this computer (downloaded once); "system" is the operating system's own voice.
VOICES = [
    ("piper:en_US-lessac-medium", "Lessac: US, calm (Piper)"),
    ("piper:en_US-amy-medium", "Amy: US, bright (Piper)"),
    ("piper:en_US-ryan-medium", "Ryan: US, deep (Piper)"),
    ("piper:en_GB-alan-medium", "Alan: British (Piper)"),
    ("piper:en_GB-jenny_dioco-medium", "Jenny: British (Piper)"),
    ("kokoro:af_heart", "Heart: US, warm (Kokoro)"),
    ("kokoro:af_bella", "Bella: US (Kokoro)"),
    ("kokoro:am_michael", "Michael: US (Kokoro)"),
    ("kokoro:bf_emma", "Emma: British (Kokoro)"),
    ("kokoro:bm_george", "George: British (Kokoro)"),
    ("system", "The system voice"),
]
DEFAULT = "piper:" + VOICE
KOKORO_FILES = {
    "kokoro-v1.0.int8.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
                             "kokoro-v1.0.int8.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
                       "voices-v1.0.bin",
}


class Speaker:
    """speak(text) queues a line; one plays at a time; stop() cuts it off."""

    def __init__(self, home: Path, on_level=None, voice: str = DEFAULT):
        self.home, self.on_level = Path(home), on_level
        voice = voice or DEFAULT
        if ":" not in voice and voice != "system":
            voice = "piper:" + voice                  # an old setting: just a Piper voice name
        self.kind, _, self.voice_name = voice.partition(":")
        self._synth = None                            # text -> (int16 numpy array, sample rate)
        self._failed = self.kind == "system"
        self._q: list[str] = []
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._proc = None
        self._output = None
        self._downloading = False
        self.idle = threading.Event()
        self.idle.set()
        # ULTRADIVE_TTS_RECORD=dir: write each line to dir/<unix time>.wav instead of playing it
        # (for demo videos and tests; the mouth still moves in real time).
        self.record = os.environ.get("ULTRADIVE_TTS_RECORD") or None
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
        global _speaking_until
        with self._cv:
            self._q.clear()
            self._stop.set()
            self.idle.set()
            _speaking_until = 0.0
            if self._output:
                self._output.stop()
                self._output = None
            if self._proc and self._proc.poll() is None:
                self._proc.terminate()

    def engine(self) -> str:
        if self._load():
            return self.kind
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
                if self.record and not self._load():  # recording: never out loud, wait for the voice
                    t0 = time.monotonic()
                    while self._downloading and time.monotonic() - t0 < 300:
                        time.sleep(0.2)
                if self._load():
                    self._say_neural(text)
                elif not self.record:
                    self._say_system(text)
            except Exception as e:                    # never let speech take the agent down
                print(f"AGENT ZADDY · couldn't speak: {e}", file=sys.stderr)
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

    def _fetch_later(self, fn):
        if not self._downloading:                     # in the background; the system voice meanwhile
            self._downloading = True

            def run():
                try:
                    fn()
                except Exception as e:
                    print(f"AGENT ZADDY · couldn't download the voice ({e}); using the system voice",
                          file=sys.stderr)
                    self._failed = True
                finally:
                    self._downloading = False
            threading.Thread(target=run, daemon=True, name="tts-download").start()

    def _load(self):
        if self._synth is not None or self._failed:
            return self._synth
        try:
            if self.kind == "kokoro":
                self._synth = self._load_kokoro()
            else:
                self._synth = self._load_piper()
        except ImportError:
            self._failed = True
        except Exception as e:
            print(f"AGENT ZADDY · the {self.kind} voice didn't load ({e}); using the system voice", file=sys.stderr)
            self._failed = True
        return self._synth

    def _load_piper(self):
        try:
            from piper_tts import PiperVoice
        except ImportError:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                from piper import PiperVoice  # older name
        model = self._voices() / f"{self.voice_name}.onnx"
        if not model.exists() or not model.with_suffix(".onnx.json").exists():
            def get():
                try:
                    from piper_tts.download_voices import download_voice
                except ImportError:
                    from piper.download_voices import download_voice
                download_voice(self.voice_name, self._voices())
            self._fetch_later(get)
            return None
        import numpy as np
        voice = PiperVoice.load(str(model))

        def synth(text):
            chunks = list(voice.synthesize(text))
            if not chunks:
                return np.zeros(0, np.int16), 22050
            return np.concatenate([c.audio_int16_array for c in chunks]).astype(np.int16), chunks[0].sample_rate
        return synth

    def _load_kokoro(self):
        from kokoro_onnx import Kokoro
        d = self._voices() / "kokoro"
        d.mkdir(exist_ok=True)
        if not all((d / f).exists() for f in KOKORO_FILES):
            def get():
                import httpx
                for name, url in KOKORO_FILES.items():
                    if (d / name).exists():
                        continue
                    part = d / (name + ".part")
                    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, connect=15)) as r:
                        r.raise_for_status()
                        with open(part, "wb") as fh:
                            for chunk in r.iter_bytes(1 << 16):
                                fh.write(chunk)
                    part.replace(d / name)
            self._fetch_later(get)
            return None
        import numpy as np
        k = Kokoro(str(d / "kokoro-v1.0.int8.onnx"), str(d / "voices-v1.0.bin"))
        lang = "en-gb" if self.voice_name.startswith("b") else "en-us"

        def synth(text):
            samples, rate = k.create(text, voice=self.voice_name, speed=1.0, lang=lang)
            return (np.clip(samples, -1, 1) * 32767).astype(np.int16), rate
        return synth

    def _say_neural(self, text: str):
        import numpy as np
        audio, rate = self._synth(text)
        if not len(audio) or self._stop.is_set():
            return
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
            with self._cv:
                if self._stop.is_set():
                    return
                self._output = sd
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
                self._stop.wait(delay)
        if sd:
            sd.wait()
            with self._cv:
                self._output = None

    def _say_system(self, text: str):
        cmd = _system_cmd(text)
        if not cmd:
            return
        est = max(1.0, len(text.split()) / 2.7)   # ~160 words a minute: a mouth that moves for as long
        _mark(est)
        with self._cv:
            if self._stop.is_set():
                return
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


if __name__ == "__main__":                       # `python -m ultradive.tts --check`: which voice engines load
    try:
        try:
            from piper_tts import PiperVoice  # noqa: F401
        except Exception:
            from piper import PiperVoice  # noqa: F401
        print("piper: ok")
    except Exception as e:
        print(f"piper: missing ({e})")
    try:
        from kokoro_onnx.tokenizer import Tokenizer
        assert Tokenizer().phonemize("hello", "en-us").strip()     # the bundled espeak-ng really loads
        print("kokoro: ok")
    except Exception as e:
        print(f"kokoro: missing ({e})")
    try:
        import cv2  # noqa: F401
        print("camera: ok")
    except Exception as e:
        print(f"camera: missing ({e})")
    print("system voice:", (_system_cmd("x") or ["none"])[0])
