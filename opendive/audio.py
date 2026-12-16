"""Always-on microphone with energy-based voice activity detection.

Skydive feeds speech straight into the model as audio tokens and "will often
start working on the first step of a task while you're still describing the
full request". We reproduce both: utterances are cut at short pauses
(`pause_s`), so the first clause goes to the model while you keep talking,
and the raw WAV goes to an audio-capable open model (Nemotron Omni) with no
separate speech-to-text step.
"""
from __future__ import annotations

import io
import queue
import shutil
import subprocess
import threading
import time
import wave

import numpy as np

RATE = 16000
CHUNK = 480  # 30 ms


def pcm_to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


class Mic:
    def __init__(self, out: queue.Queue, pause_s: float = 0.6, min_speech_s: float = 0.35,
                 max_utt_s: float = 12.0, device: str | None = None, muted=lambda: False):
        try:
            import sounddevice  # noqa: F401  (cross-platform, PortAudio)
            self.backend = "sounddevice"
        except Exception:
            if not shutil.which("arecord"):
                raise RuntimeError("no microphone backend: pip install sounddevice (or install alsa-utils on Linux)")
            self.backend = "arecord"
        self.out = out
        self.pause_s, self.min_speech_s, self.max_utt_s = pause_s, min_speech_s, max_utt_s
        self.device = device
        self.muted = muted
        self._stop = threading.Event()
        self.level = 0.0

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="mic").start()
        return self

    def stop(self):
        self._stop.set()

    def _chunks(self):
        """Yield 30 ms blocks of 16 kHz mono int16 PCM."""
        if self.backend == "sounddevice":
            import sounddevice as sd
            with sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK,
                                   device=self.device) as stream:
                while not self._stop.is_set():
                    data, _overflow = stream.read(CHUNK)
                    yield bytes(data)
            return
        cmd = ["arecord", "-q", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]
        if self.device:
            cmd += ["-D", self.device]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            while not self._stop.is_set():
                data = p.stdout.read(CHUNK * 2)
                if not data:
                    return
                yield data
        finally:
            p.terminate()

    def _run(self):
        noise = 300.0
        speech: list[bytes] = []
        pre: list[bytes] = []
        voiced = silent = 0
        in_speech = False
        for data in self._chunks():
            rms = float(np.sqrt(np.mean(np.frombuffer(data, np.int16).astype(np.float32) ** 2)) + 1e-6)
            self.level = rms
            thresh = max(500.0, noise * 3.0)
            loud = rms > thresh and not self.muted()
            if not in_speech:
                noise = 0.95 * noise + 0.05 * rms if not loud else noise
                pre = (pre + [data])[-10:]          # 300 ms pre-roll
                if loud:
                    voiced += 1
                    if voiced >= 3:
                        in_speech, speech, silent = True, pre[:], 0
                else:
                    voiced = 0
                continue
            speech.append(data)
            silent = 0 if loud else silent + 1
            dur = len(speech) * CHUNK / RATE
            if silent * CHUNK / RATE >= self.pause_s or dur >= self.max_utt_s:
                if dur - silent * CHUNK / RATE >= self.min_speech_s:
                    self.out.put(("audio", pcm_to_wav(b"".join(speech)), time.monotonic()))
                in_speech, voiced, pre = False, 0, []
