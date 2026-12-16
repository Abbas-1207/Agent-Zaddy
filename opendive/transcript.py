"""Session transcript.

Skydive saves no screen images, video or microphone audio, but keeps a transcript of
what was prompted or said. OpenDive writes the same kind of record locally, one
Markdown file per session:
  * what you typed or said (voice is transcribed),
  * what the agent told you and what it did (action and target labels, no pixels),
  * safety events (confirmations, cancellations, blocks), pauses and stops.
Default location: ~/.opendive/transcripts/<date>-<time>.md (--transcript PATH, or
--no-transcript to turn it off). Nothing is uploaded anywhere.
"""
from __future__ import annotations

import datetime as _dt
import os
import threading
from pathlib import Path


def default_dir() -> Path:
    return Path(os.environ.get("OPENDIVE_HOME", Path.home() / ".opendive")) / "transcripts"


class Transcript:
    def __init__(self, path: str | os.PathLike | None = None, model: str = "", enabled: bool = True):
        self.enabled = enabled
        self._lock = threading.Lock()
        self.path = None
        if not enabled:
            return
        now = _dt.datetime.now()
        self.path = Path(path) if path else default_dir() / f"{now:%Y%m%d-%H%M%S}.md"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(f"# OpenDive session {now:%Y-%m-%d %H:%M:%S}\n\n")
            if model:
                f.write(f"Model: `{model}`\n\n")

    def _write(self, who: str, text: str):
        if not self.enabled:
            return
        ts = _dt.datetime.now().strftime("%H:%M:%S")
        line = " ".join(str(text).split())
        with self._lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(f"- `{ts}` **{who}**: {line}\n")

    def user(self, text: str, source: str = "typed"):
        self._write(f"You ({source})", text)

    def agent(self, text: str):
        self._write("OpenDive", text)

    def action(self, text: str):
        self._write("action", text)

    def event(self, text: str):
        self._write("event", text)

    def read(self) -> str:
        return self.path.read_text(encoding="utf-8") if self.path and self.path.exists() else ""


class NullTranscript(Transcript):
    def __init__(self):
        super().__init__(enabled=False)
