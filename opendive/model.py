"""Streaming OpenRouter client + incremental action parser.

The key latency trick: the model emits one JSON action per line, and each line
is executed the moment it is complete, while the rest of the response is
still streaming. The agent starts moving after the first ~20 tokens instead
of waiting for the whole answer.
"""
from __future__ import annotations

import json
import os
import time
from typing import Iterator

import httpx

OPENROUTER = "https://openrouter.ai/api/v1"


class ModelError(RuntimeError):
    pass


class Client:
    def __init__(self, model: str, api_key: str | None = None, reasoning: str | None = "none",
                 timeout: float = 90.0, max_tokens: int = 800, fallbacks: list[str] | None = None):
        self.model = model
        self.fallbacks = [f for f in (fallbacks or []) if f and f != model]
        self.served_by: dict[str, int] = {}   # which model actually answered (fallback routing)
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY")
        if not self.api_key:
            raise ModelError("set OPENROUTER_API_KEY (free key at https://openrouter.ai/keys)")
        self.reasoning = reasoning
        self.max_tokens = max_tokens
        self.http = httpx.Client(timeout=httpx.Timeout(timeout, connect=10))
        self.ttft: list[float] = []   # time-to-first-token stats

    def _body(self, messages, stream: bool, max_tokens: int | None = None):
        body = {"model": self.model, "messages": messages, "stream": stream,
                **({"models": [self.model, *self.fallbacks]} if self.fallbacks else {}),
                "temperature": 0.2, "max_tokens": max_tokens or self.max_tokens}
        if self.reasoning == "none":
            body["reasoning"] = {"enabled": False, "exclude": True}
        elif self.reasoning:
            body["reasoning"] = {"effort": self.reasoning, "exclude": True}
        return body

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}",
                "X-Title": "opendive", "HTTP-Referer": "https://github.com/ReallyFloppyPenguin/OpenDive"}

    def stream_text(self, messages, should_abort=lambda: False) -> Iterator[str]:
        t0 = time.monotonic()
        first = True
        for attempt in range(4):
            with self.http.stream("POST", f"{OPENROUTER}/chat/completions",
                                  headers=self._headers(), json=self._body(messages, True)) as r:
                if r.status_code == 429 or r.status_code >= 500:
                    wait = min(20, 2 ** attempt * 2)
                    r.read()
                    if attempt == 3:
                        raise ModelError(f"HTTP {r.status_code}: {r.text[:300]}")
                    time.sleep(wait)
                    continue
                if r.status_code != 200:
                    r.read()
                    raise ModelError(f"HTTP {r.status_code}: {r.text[:500]}")
                for line in r.iter_lines():
                    if should_abort():
                        return
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if "error" in chunk:
                        raise ModelError(str(chunk["error"])[:500])
                    delta = (chunk.get("choices") or [{}])[0].get("delta", {}).get("content")
                    if delta:
                        if first:
                            m = chunk.get("model", self.model)
                            self.served_by[m] = self.served_by.get(m, 0) + 1
                            self.ttft.append(time.monotonic() - t0)
                            first = False
                        yield delta
                return

    def complete(self, messages, max_tokens: int = 300) -> str:
        r = self.http.post(f"{OPENROUTER}/chat/completions", headers=self._headers(),
                           json=self._body(messages, False, max_tokens))
        if r.status_code != 200:
            raise ModelError(f"HTTP {r.status_code}: {r.text[:500]}")
        return (r.json()["choices"][0]["message"].get("content") or "").strip()


def iter_actions(deltas: Iterator[str]) -> Iterator[dict]:
    """Yield JSON objects as soon as each line of the stream is complete.

    Tolerates code fences, prose lines, and several objects on one line.
    """
    buf = ""
    dec = json.JSONDecoder()

    def drain(text: str):
        i = 0
        while True:
            j = text.find("{", i)
            if j < 0:
                return
            try:
                obj, end = dec.raw_decode(text, j)
            except json.JSONDecodeError:
                i = j + 1
                continue
            if isinstance(obj, dict):
                yield obj
            i = end

    for d in deltas:
        buf += d
        while "\n" in buf:
            line, buf = buf.split("\n", 1)
            yield from drain(line)
    yield from drain(buf)


def model_modalities(model: str) -> set[str]:
    try:
        data = httpx.get(f"{OPENROUTER}/models", timeout=15).json()["data"]
        for m in data:
            if m["id"] == model:
                return set(m.get("architecture", {}).get("input_modalities", []))
    except Exception:
        pass
    return {"text", "image"}


class ClaudeCodeClient:
    """Backend that drives the local Claude Code CLI (`claude -p`) instead of OpenRouter.

    One persistent `claude -p --input-format stream-json` process per conversation:
    the CLI keeps the history itself, so each turn only sends the newest user
    message (frames as image blocks) and streams text deltas back. Warm turns
    start streaming in about half a second. Tools, MCP servers and settings
    hooks are all disabled: the model only writes JSON actions.
    """

    def __init__(self, model: str = "haiku", cwd: str | None = None, **_):
        import shutil
        import tempfile
        self.exe = shutil.which("claude")       # full path: claude.exe / claude.cmd on Windows
        if not self.exe:
            raise ModelError("claude CLI not found on PATH")
        self.model = f"claude-code:{model}"
        self.cli_model = model
        self.cwd = cwd or tempfile.mkdtemp(prefix="opendive-cc-")
        self.proc = None
        self._system = None
        self._events = None
        self._busy = False          # a turn whose result we have not consumed yet
        self.ttft: list[float] = []
        self.served_by: dict[str, int] = {}

    # -- process management ------------------------------------------------
    def _start(self, system: str):
        import queue
        import subprocess
        import threading
        self.close()
        cmd = [self.exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
               "--include-partial-messages", "--verbose", "--model", self.cli_model, "--tools", "",
               "--strict-mcp-config", "--no-session-persistence", "--setting-sources", "",
               "--system-prompt", system]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                     cwd=self.cwd, bufsize=1)
        self._system = system
        self._events = queue.Queue()
        self._busy = False
        q, out = self._events, self.proc.stdout

        def pump():
            for line in out:
                try:
                    q.put(json.loads(line))
                except json.JSONDecodeError:
                    pass
            q.put(None)
        threading.Thread(target=pump, daemon=True).start()

    def close(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.close()
                self.proc.wait(5)
            except Exception:
                self.proc.kill()
        self.proc = None

    def _next(self, timeout=120):
        import queue
        try:
            ev = self._events.get(timeout=timeout)
        except queue.Empty:
            raise ModelError("claude CLI timed out")
        if ev is None:
            raise ModelError("claude CLI exited")
        return ev

    def _drain(self):
        """Finish a turn we abandoned, so the next turn starts clean."""
        while self._busy:
            ev = self._next()
            if ev.get("type") == "result":
                self._busy = False

    @staticmethod
    def _to_blocks(content):
        if isinstance(content, str):
            return content
        blocks = []
        for part in content:
            if part["type"] == "text":
                blocks.append({"type": "text", "text": part["text"]})
            elif part["type"] == "image_url":
                url = part["image_url"]["url"]
                media, data = url[5:].split(";base64,", 1)
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": media, "data": data}})
            elif part["type"] == "input_audio":
                blocks.append({"type": "text", "text": "[user audio omitted: this backend cannot hear]"})
        return blocks

    # -- client interface ------------------------------------------------------
    def stream_text(self, messages, should_abort=lambda: False):
        system = messages[0]["content"] if messages and messages[0]["role"] == "system" else ""
        fresh = len(messages) <= 2          # no history: a new conversation
        if fresh or self.proc is None or self.proc.poll() is not None or system != self._system:
            self._start(system)
        else:
            self._drain()
        t0 = time.monotonic()
        msg = {"type": "user", "message": {"role": "user", "content": self._to_blocks(messages[-1]["content"])}}
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        self._busy = True
        first = True
        import queue as _q
        deadline = time.monotonic() + 120
        while True:
            if should_abort():
                return                      # remainder is drained on the next call
            try:
                ev = self._events.get(timeout=0.05)   # short polls, so Stop works mid-thought
            except _q.Empty:
                if time.monotonic() > deadline:
                    raise ModelError("claude CLI timed out")
                continue
            if ev is None:
                raise ModelError("claude CLI exited")
            deadline = time.monotonic() + 120
            kind = ev.get("type")
            if kind == "result":
                self._busy = False
                if ev.get("is_error"):
                    raise ModelError(f"claude CLI error: {str(ev.get('result'))[:300]}")
                return
            if kind == "stream_event":
                e = ev.get("event", {})
                if e.get("type") == "content_block_delta" and e.get("delta", {}).get("type") == "text_delta":
                    if first:
                        self.ttft.append(time.monotonic() - t0)
                        self.served_by[self.model] = self.served_by.get(self.model, 0) + 1
                        first = False
                    yield e["delta"]["text"]

    def complete(self, messages, max_tokens: int = 300) -> str:
        import subprocess
        system = messages[0]["content"] if messages[0]["role"] == "system" else ""
        user = messages[-1]["content"]
        text = user if isinstance(user, str) else " ".join(p.get("text", "") for p in user if p["type"] == "text")
        cmd = [self.exe, "-p", "--model", self.cli_model, "--tools", "", "--strict-mcp-config",
               "--no-session-persistence", "--setting-sources", ""]
        if system:
            cmd += ["--system-prompt", system]
        r = subprocess.run(cmd, input=text, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120, cwd=self.cwd)
        if r.returncode != 0:
            raise ModelError(f"claude CLI failed: {r.stderr[:300]}")
        return r.stdout.strip()


def make_client(model: str, **kw):
    """`claude-code:haiku` / `claude-code:sonnet` → local Claude Code CLI; anything else → OpenRouter."""
    if model.startswith("claude-code"):
        return ClaudeCodeClient(model.split(":", 1)[1] if ":" in model else "haiku")
    return Client(model, **kw)


def native_coords(model: str) -> str:
    """Pointing convention each model family was trained on.

    Claude's computer-use training uses screen pixels; Gemma, Gemini, Qwen and
    Nemotron VLMs answer in a 0-1000 normalized grid. Fighting the native
    convention costs accuracy (measured: Haiku mixed conventions when asked for 0-1000).
    """
    m = model.lower()
    return "pixel" if ("claude" in m or "anthropic" in m) else "norm1000"
