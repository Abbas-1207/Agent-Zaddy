"""Speech-to-text: live captions while you talk, and a final transcript per utterance.

Skydive shows what it heard and keeps a transcript of what was said. AGENT ZADDY does
the same with open-source speech recognition running locally:

  LocalWhisper   faster-whisper (CTranslate2 Whisper), CPU int8 by default. Audio never
                 leaves the machine; works with every policy backend, including ones
                 that can't hear (Claude via the CLI).
  RemoteASR      an audio-capable model on OpenRouter (e.g. Nemotron Omni), as a fallback.

VoicePipeline glues Mic → Transcriber: while you're still speaking it re-transcribes
the growing utterance every ~0.7 s (greedy decoding, latest-wins) for live captions;
when Mic cuts the utterance at a pause it transcribes it properly (beam search) and
hands the text to the agent, often while you're already saying the next clause.
"""
from __future__ import annotations

import base64
import queue
import re
import threading
import time

import numpy as np

from .audio import RATE, pcm_to_wav

# Whisper's well-known hallucinations on near-silence / noise.
_HALLUCINATIONS = {"", "you", "thank you.", "thank you", "thanks for watching!", "thanks for watching.",
                   ".", "bye.", "you.", "[music]", "(music)", "[blank_audio]"}


class LocalWhisper:
    name = "local"

    def __init__(self, model: str = "base", device: str = "auto", compute_type: str = "int8",
                 language: str | None = None, threads: int = 0, caption_model: str | None = "tiny"):
        """`model` makes the final transcript the agent acts on; `caption_model` (smaller,
        faster) makes the live captions shown while you're still talking."""
        from faster_whisper import WhisperModel
        self.model_name = model
        self.language = language
        self.hotwords = None                 # (a "Hey Zaddy" hotword made Whisper leave the phrase out: unused)
        self.m = WhisperModel(model, device=device, compute_type=compute_type, cpu_threads=threads)
        self.cm = self.m
        if caption_model and caption_model != model:
            self.cm = WhisperModel(caption_model, device=device, compute_type=compute_type, cpu_threads=threads)

    def transcribe(self, pcm: bytes, partial: bool = False) -> str:
        audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
        segments, info = (self.cm if partial else self.m).transcribe(
            audio, language=self.language, beam_size=1 if partial else 5, best_of=1,
            temperature=0.0, without_timestamps=True, condition_on_previous_text=False,
            vad_filter=False, hotwords=self.hotwords)
        text = " ".join(s.text.strip() for s in segments).strip()
        if not self.language and not partial and getattr(info, "language", None):
            self.detected_language = info.language
        return "" if text.lower() in _HALLUCINATIONS else text


class RemoteASR:
    name = "remote"

    def __init__(self, client):
        self.client = client
        self.model_name = client.model

    def transcribe(self, pcm: bytes, partial: bool = False) -> str:
        if partial:
            return ""            # one request per utterance is enough (and free tiers are rate-limited)
        msgs = [{"role": "user", "content": [
            {"type": "text", "text": "Transcribe this speech verbatim. Output only the transcript."},
            {"type": "input_audio", "input_audio": {"data": base64.b64encode(pcm_to_wav(pcm)).decode(),
                                                    "format": "wav"}}]}]
        return self.client.complete(msgs, max_tokens=200).strip()


def make_transcriber(kind: str = "auto", whisper_model: str = "base", language: str | None = None,
                     remote_client=None, log=print, caption_model: str | None = "tiny"):
    """kind: auto | local | remote | none."""
    if kind in ("auto", "local"):
        try:
            t0 = time.monotonic()
            t = LocalWhisper(whisper_model, language=language, caption_model=caption_model)
            log(f"🗣  transcription: local faster-whisper '{whisper_model}'"
                f"{f', live captions {caption_model!r}' if caption_model and caption_model != whisper_model else ''}"
                f" (loaded in {time.monotonic() - t0:.1f}s)")
            return t
        except ImportError:
            if kind == "local":
                raise RuntimeError("local transcription needs: pip install faster-whisper")
        except Exception as e:
            if kind == "local":
                raise
            log(f"[local transcription unavailable: {e}]")
    if kind in ("auto", "remote") and remote_client is not None:
        log(f"🗣  transcription: {remote_client.model} (remote)")
        return RemoteASR(remote_client)
    return None


class WakeGate:
    """Accept a direct command or arm one follow-up after a standalone greeting."""

    PHRASE = re.compile(r"^\W*(?:hey|hay|hi)[\s,.!-]+(?:zaddy|zadi|zaddie)\b[\s,.!?:;-]*", re.I)
    GREETING = "Yo, homie! I'm here. What's up?"
    ARMED_S = 8.0

    def __init__(self):
        self.armed_until = 0.0

    def armed(self) -> bool:
        return time.monotonic() < self.armed_until

    def heard(self, partial: str) -> bool:
        """While you're still talking: has the wake phrase (or an armed gate) let this through?"""
        return self.armed() or bool(self.PHRASE.match(partial or ""))

    def filter(self, text: str) -> str | None:
        """The request to send, or None to ignore what was said."""
        m = self.PHRASE.match(text or "")
        if m:
            rest = text[m.end():].strip()
            if rest and rest.strip(" .!?,") :
                self.armed_until = 0.0
                return rest[0].upper() + rest[1:]
            self.armed_until = time.monotonic() + self.ARMED_S      # "Hey Zaddy" … then the request
            return None
        if self.armed():
            self.armed_until = 0.0
            return text
        return None


class VoicePipeline:
    """Runs in its own thread: partial captions while speaking, final text into the agent inbox."""

    def __init__(self, transcriber, inbox: queue.Queue, on_partial=None, on_final=None,
                 partial_every: float = 0.7, log=print, gate: WakeGate | None = None, on_ignored=None, on_stop=None):
        self.t = transcriber
        self.inbox = inbox
        self.on_stop = on_stop
        self.cancelled_at = 0.0
        self.on_partial = on_partial or (lambda text: None)
        self.on_final = on_final or (lambda text, latency: None)
        self.partial_every = partial_every
        self.log = log
        self.gate = gate                     # "Hey Zaddy" wake word, or None to take everything
        self.on_ignored = on_ignored or (lambda text: None)
        self._jobs: queue.Queue = queue.Queue()
        self._latest_partial: bytes | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.latencies: list[float] = []     # end of speech → final transcript
        self._working = False
        self._next_partial_ok = 0.0

    @property
    def busy(self) -> bool:
        return self._working or any(isinstance(j, tuple) for j in list(self._jobs.queue))

    # Mic callbacks (called from the mic thread; must not block) ---------------
    def partial(self, pcm: bytes):
        # Adaptive captions: if the last caption took longer than the interval (busy CPU),
        # skip this one so a caption never delays the final transcript the agent waits for.
        now = time.monotonic()
        if self._working or now < self._next_partial_ok:
            return
        with self._lock:
            self._latest_partial = pcm          # latest-wins: never queue stale partials
        self._jobs.put("partial")

    def cancel_pending(self):
        self.cancelled_at = time.monotonic()
        if self.gate:
            self.gate.armed_until = 0.0

    def final(self, pcm: bytes, t_end: float):
        self._jobs.put(("final", pcm, t_end))

    # worker ------------------------------------------------------------------
    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True, name="voice")
        self._thread.start()
        return self

    def join(self, timeout: float | None = None):
        if getattr(self, "_thread", None):
            self._thread.join(timeout)

    def stop(self):
        self._stop.set()
        self._jobs.put(None)

    def _run(self):
        while not self._stop.is_set():
            job = self._jobs.get()
            if job is None:
                return
            if job == "partial":
                with self._lock:
                    pcm, self._latest_partial = self._latest_partial, None
                if not pcm or self.t.name == "remote":
                    continue
                # finals take priority over captions
                if any(isinstance(j, tuple) for j in list(self._jobs.queue)):
                    continue
                t0 = time.monotonic()
                self._working = True
                try:
                    text = self.t.transcribe(pcm, partial=True)
                except Exception:
                    continue
                finally:
                    self._working = False
                took = time.monotonic() - t0
                self._next_partial_ok = time.monotonic() + max(0.0, took * 1.5 - self.partial_every)
                if text and (not self.gate or self.gate.heard(text)):
                    self.on_partial(text)
                continue
            _, pcm, t_end = job
            with self._lock:
                self._latest_partial = None
            self._working = True
            try:
                text = self.t.transcribe(pcm, partial=False)
            except Exception as e:
                self.log(f"[transcription failed: {e}]")
                self._working = False
                continue
            if t_end <= self.cancelled_at:
                self._working = False
                continue
            latency = time.monotonic() - t_end
            self.latencies.append(latency)
            if self.on_stop and text.strip(" .!?").lower() == "stop":
                self.on_stop()
                self._working = False
                continue
            if text and self.gate:
                kept = self.gate.filter(text)
                if kept is None:
                    self.on_ignored(text)        # no wake word (or just "Hey Zaddy": now armed)
                    text = ""
                else:
                    text = kept
            elif not text:
                self.on_ignored("")
            if text and self.on_stop and text.strip(" .!?").lower() == "stop":
                self.on_stop()
            elif text:
                self.on_final(text, latency)
                self.inbox.put(("text", text, time.monotonic(), "voice"))
            self._working = False
