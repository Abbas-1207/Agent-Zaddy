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
import sys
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


def load_wav_16k(path: str) -> bytes:
    """Read a WAV file as 16 kHz mono int16 PCM (downmix + linear resample if needed)."""
    with wave.open(path, "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError("only 16-bit WAV is supported")
    a = np.frombuffer(raw, np.int16).astype(np.float32)
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != RATE:
        n = int(len(a) * RATE / sr)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)
    return a.astype(np.int16).tobytes()


class Mic:
    """Voice activity detection over a live microphone (or a WAV played in real time).

    on_partial(pcm) is called every `partial_every` seconds while you're speaking (live
    captions); on_final(pcm, t_end) when an utterance ends at a pause. Without callbacks
    the finished utterance is put on `out` as ("audio", wav, t)."""

    on_start = staticmethod(lambda: None)   # defaults, also for Mics made without __init__ (tests)
    on_drop = staticmethod(lambda: None)

    def __init__(self, out: queue.Queue | None = None, pause_s: float = 1.2, min_speech_s: float = 0.35,
                 max_utt_s: float = 30.0, device: str | None = None, muted=lambda: False, on_start=None,
                 on_drop=None,
                 on_partial=None, on_final=None, partial_every: float = 0.7):
        self.on_partial, self.on_final, self.partial_every = on_partial, on_final, partial_every
        self.on_start = on_start or (lambda: None)    # you started talking
        self.on_drop = on_drop or (lambda: None)      # it was too short to be speech
        self.finished = threading.Event()
        if device and str(device).startswith("file:"):
            self.backend = "file"
            self.out, self.pause_s, self.min_speech_s, self.max_utt_s = out, pause_s, min_speech_s, max_utt_s
            self.device, self.muted, self._stop, self.level = device[5:], muted, threading.Event(), 0.0
            return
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
        if self.backend == "file":
            pcm = load_wav_16k(self.device) + bytes(2 * int(RATE * 1.5))   # + trailing silence
            t0 = time.monotonic()
            print(f"AGENT ZADDY · playing {self.device} from {time.time():.3f}", file=sys.stderr, flush=True)
            for i, off in enumerate(range(0, len(pcm) - CHUNK * 2 + 1, CHUNK * 2)):
                if self._stop.is_set():
                    return
                time.sleep(max(0.0, t0 + i * CHUNK / RATE - time.monotonic()))   # real-time pace
                yield pcm[off:off + CHUNK * 2]
            return
        if self.backend == "sounddevice":
            import sounddevice as sd
            # ALSA sometimes fails a read ("Unanticipated host error", e.g. a device suspended,
            # switched or briefly grabbed by another app). Reopen it instead of losing the mic.
            fails = 0
            while not self._stop.is_set():
                try:
                    with sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK,
                                           device=self.device) as stream:
                        while not self._stop.is_set():
                            data, _overflow = stream.read(CHUNK)
                            fails = 0
                            yield bytes(data)
                except sd.PortAudioError as e:
                    fails += 1
                    if fails == 1:
                        print(f"[microphone error: {e}; reopening]", file=sys.stderr, flush=True)
                    self._stop.wait(min(5.0, 0.2 * 2 ** min(fails, 5)))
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
        next_partial = 0.0
        for data in self._chunks():
            rms = float(np.sqrt(np.mean(np.frombuffer(data, np.int16).astype(np.float32) ** 2)) + 1e-6)
            self.level = rms
            thresh = max(500.0, noise * 3.0)
            # Hysteresis: starting speech needs a clear signal, but once you're talking, quieter
            # sound (trailing syllables, a soft word) still counts, so the end isn't cut off.
            if in_speech:
                thresh = max(300.0, noise * 1.8, thresh * 0.5)
            loud = rms > thresh and not self.muted()
            if not in_speech:
                noise = 0.95 * noise + 0.05 * rms if not loud else noise
                pre = (pre + [data])[-10:]          # 300 ms pre-roll
                if loud:
                    voiced += 1
                    if voiced >= 3:
                        in_speech, speech, silent = True, pre[:], 0
                        next_partial = self.partial_every
                        self.on_start()
                else:
                    voiced = 0
                continue
            speech.append(data)
            silent = 0 if loud else silent + 1
            dur = len(speech) * CHUNK / RATE
            if self.on_partial and dur >= next_partial and silent == 0:
                next_partial = dur + self.partial_every
                self.on_partial(b"".join(speech))
            if silent * CHUNK / RATE >= self.pause_s or dur >= self.max_utt_s:
                if dur - silent * CHUNK / RATE >= self.min_speech_s:
                    pcm = b"".join(speech[:len(speech) - max(0, silent - 10)])   # keep 300 ms tail
                    if self.on_final:
                        self.on_final(pcm, time.monotonic())
                    else:
                        self.out.put(("audio", pcm_to_wav(pcm), time.monotonic()))
                else:
                    self.on_drop()
                in_speech, voiced, pre = False, 0, []
        self.finished.set()
