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

# provider prefix -> (label, base URL, API-key env var or None, local server?)
# Every one speaks the OpenAI chat-completions API with image_url parts.
PROVIDERS = {
    "openrouter": ("OpenRouter", OPENROUTER, "OPENROUTER_API_KEY", False),
    "openai": ("OpenAI", "https://api.openai.com/v1", "OPENAI_API_KEY", False),
    "anthropic": ("Anthropic API", "https://api.anthropic.com/v1", "ANTHROPIC_API_KEY", False),
    "gemini": ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", False),
    "groq": ("Groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", False),
    "mistral": ("Mistral", "https://api.mistral.ai/v1", "MISTRAL_API_KEY", False),
    "together": ("Together AI", "https://api.together.xyz/v1", "TOGETHER_API_KEY", False),
    "xai": ("xAI", "https://api.x.ai/v1", "XAI_API_KEY", False),
    "ollama": ("Ollama (local)", "http://localhost:11434/v1", None, True),
    "lmstudio": ("LM Studio (local)", "http://localhost:1234/v1", None, True),
    "local": ("Custom server (OpenAI-compatible)", "http://localhost:8000/v1", "LOCAL_API_KEY", True),
}


def split_model(model: str) -> tuple[str, str]:
    """'ollama:qwen2.5vl:7b' -> ('ollama', 'qwen2.5vl:7b'); a bare id is OpenRouter."""
    head, _, rest = model.partition(":")
    if rest and (head in PROVIDERS or head == "claude-code"):
        return head, rest
    return "openrouter", model


def provider_url(provider: str) -> str:
    """Base URL, overridable per provider (ULTRADIVE_<P>_URL or the app's saved server URL)."""
    env = os.environ.get(f"ULTRADIVE_{provider.upper()}_URL")
    if env:
        return env.rstrip("/")
    try:
        from . import config
        url = (config.load().get("servers") or {}).get(provider)
        if url:
            return url.rstrip("/")
    except Exception:
        pass
    return PROVIDERS[provider][1]


def list_models(provider: str, timeout: float = 4.0) -> list[str]:
    """Ask a server which models it has (GET /models). [] if it can't be reached."""
    _, _, key_env, _ = PROVIDERS[provider]
    key = os.environ.get(key_env) if key_env else None
    try:
        r = httpx.get(f"{provider_url(provider)}/models", timeout=timeout,
                      headers={"Authorization": f"Bearer {key}"} if key else {})
        return sorted(m["id"] for m in r.json().get("data", []))
    except Exception:
        return []


class ModelError(RuntimeError):
    pass


class Client:
    def __init__(self, model: str, api_key: str | None = None, reasoning: str | None = "none",
                 timeout: float = 90.0, max_tokens: int = 800, fallbacks: list[str] | None = None):
        self.provider, self.api_model = split_model(model)
        self.model = model
        if self.provider == "openrouter":
            if not all(m.endswith(":free") for m in [self.api_model, *(fallbacks or [])] if m):
                raise ModelError("Only free OpenRouter models are enabled. Use ollama:qwen2.5vl:7b for local inference.")
        elif self.provider != "ollama" or "cloud" in self.api_model.casefold():
            raise ModelError("Use a local Ollama model or an OpenRouter :free model.")
        self.base = provider_url(self.provider)
        if self.provider == "ollama" and httpx.URL(self.base).host not in {"localhost", "127.0.0.1", "::1"}:
            raise ModelError("Ollama must run on this PC. Use http://127.0.0.1:11434/v1.")
        self.openrouter = self.provider == "openrouter"
        self.fallbacks = [f for f in (fallbacks or []) if f and f != model] if self.openrouter else []
        self.served_by: dict[str, int] = {}   # which model actually answered (fallback routing)
        label, _, key_env, local = PROVIDERS[self.provider]
        self.api_key = api_key or (os.environ.get(key_env) if key_env else None)
        if not self.api_key and not local:
            raise ModelError(f"{label} needs an API key: set {key_env}, or save one in the app's Settings")
        if local:
            timeout = max(timeout, 300.0)     # local models can be slow to load and to answer
        self.reasoning = reasoning
        self.max_tokens = max_tokens
        self.http = httpx.Client(timeout=httpx.Timeout(timeout, connect=10), trust_env=not local)
        self.ttft: list[float] = []   # time-to-first-token stats

    def warm(self, system: str = ""):
        """Open the HTTPS connection in the background, so the first request skips the handshake."""
        import threading

        def go():
            try:
                self.http.head(self.base, timeout=5)
            except Exception:
                pass
        threading.Thread(target=go, daemon=True).start()

    def _body(self, messages, stream: bool, max_tokens: int | None = None):
        body = {"model": self.api_model, "messages": messages, "stream": stream,
                **({"models": [self.api_model, *self.fallbacks]} if self.fallbacks else {}),
                "temperature": 0.2, "max_tokens": max_tokens or self.max_tokens}
        if self.provider == "openai":         # newer OpenAI models: max_completion_tokens, default temperature
            body["max_completion_tokens"] = body.pop("max_tokens")
            body.pop("temperature")
        if not self.openrouter:
            return body
        if self.reasoning == "none":
            body["reasoning"] = {"enabled": False, "exclude": True}
        elif self.reasoning:
            body["reasoning"] = {"effort": self.reasoning, "exclude": True}
        return body

    def _headers(self):
        h = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        if self.openrouter:
            h.update({"X-Title": "AGENT ZADDY", "HTTP-Referer": "https://github.com/Abbas-1207/Agent-Zaddy"})
        return h

    def _ollama(self, messages, max_tokens, should_abort):
        """Ollama's native endpoint honours num_ctx even on a 4096-default server."""
        native = []
        for msg in messages:
            parts = msg["content"]
            if isinstance(parts, str):
                native.append(msg)
                continue
            content, images = [], []
            for part in parts:
                if part["type"] == "text":
                    content.append(part["text"])
                elif part["type"] == "image_url":
                    images.append(part["image_url"]["url"].split(",", 1)[1])
                else:
                    raise ModelError("Use local transcription for Ollama voice input.")
            native.append({"role": msg["role"], "content": "\n".join(content), "images": images})
        body = {"model": self.api_model, "messages": native, "stream": True,
                "options": {"num_ctx": 16384, "num_predict": max_tokens, "temperature": 0.2}}
        url = self.base.rstrip("/").removesuffix("/v1") + "/api/chat"
        started = time.monotonic()
        first = True
        try:
            with self.http.stream("POST", url, json=body) as r:
                if r.status_code != 200:
                    r.read()
                    raise ModelError(f"Ollama HTTP {r.status_code} (num_ctx=16384). "
                                     f"Check model installation and available RAM. {r.text[:300]}")
                for line in r.iter_lines():
                    if should_abort():
                        return
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise ModelError(f"Ollama (num_ctx=16384): {chunk['error']}")
                    delta = chunk.get("message", {}).get("content")
                    if delta:
                        if first:
                            self.ttft.append(time.monotonic() - started)
                            self.served_by[self.api_model] = self.served_by.get(self.api_model, 0) + 1
                            first = False
                        yield delta
                    if chunk.get("done"):
                        if chunk.get("done_reason") == "length":
                            raise ModelError("Ollama reached its limit. Shorten the task or increase num_ctx above 16384.")
                        return
                raise ModelError("Ollama disconnected before completion (num_ctx=16384). Check available RAM.")
        except (httpx.HTTPError, ValueError) as exc:
            raise ModelError(f"Check Ollama is running locally and has RAM for num_ctx=16384. {exc}") from exc

    def stream_text(self, messages, should_abort=lambda: False) -> Iterator[str]:
        if self.provider == "ollama":
            yield from self._ollama(messages, self.max_tokens, should_abort)
            return
        t0 = time.monotonic()
        first = True
        for attempt in range(4):
            with self.http.stream("POST", f"{self.base}/chat/completions",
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
                            m = chunk.get("model") or self.model
                            self.served_by[m] = self.served_by.get(m, 0) + 1
                            self.ttft.append(time.monotonic() - t0)
                            first = False
                        yield delta
                return

    def complete(self, messages, max_tokens: int = 300, *, should_abort=lambda: False) -> str:
        if self.provider == "ollama":
            return "".join(self._ollama(messages, max_tokens, should_abort)).strip()
        r = self.http.post(f"{self.base}/chat/completions", headers=self._headers(),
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
    if split_model(model)[0] != "openrouter":
        return {"text", "image"}               # other providers don't publish this; assume a vision model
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
        self.cwd = cwd or tempfile.mkdtemp(prefix="ultradive-cc-")
        self.proc = None
        self._system = None
        self._events = None
        self._busy = False          # a turn whose result we have not consumed yet
        self._turns = 0
        self.ttft: list[float] = []
        self.served_by: dict[str, int] = {}

    # -- process management ------------------------------------------------
    def _start(self, system: str):
        import queue
        import subprocess
        import threading
        self.close(wait=False)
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
        self._turns = 0             # turns sent to this process (0: booted ahead, still fresh)
        q, out = self._events, self.proc.stdout

        def pump():
            for line in out:
                try:
                    q.put(json.loads(line))
                except json.JSONDecodeError:
                    pass
            q.put(None)
        threading.Thread(target=pump, daemon=True).start()

    def warm(self, system: str):
        """Boot the CLI now (about a second) so the first request doesn't wait for it."""
        if self.proc is None or self.proc.poll() is not None or system != self._system or self._turns:
            self._start(system)

    def close(self, wait: bool = True):
        if self.proc and self.proc.poll() is None:
            proc = self.proc

            def reap():               # in the background: a new process needn't wait for the old one
                try:
                    proc.stdin.close()
                    proc.wait(5)
                except Exception:
                    proc.kill()
            if wait:
                reap()
            else:
                import threading
                threading.Thread(target=reap, daemon=True).start()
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
        if (fresh and self._turns) or self.proc is None or self.proc.poll() is not None \
                or system != self._system:
            self._start(system)
        else:
            self._drain()
        self._turns += 1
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
        raise ModelError("Use a local Ollama model or an OpenRouter :free model.")
    return Client(model, **kw)


def native_coords(model: str) -> str:
    """Pointing convention each model family was trained on.

    Claude's computer-use training uses screen pixels; Gemma, Gemini, Qwen and
    Nemotron VLMs answer in a 0-1000 normalized grid. Fighting the native
    convention costs accuracy (measured: Haiku mixed conventions when asked for 0-1000).
    """
    m = model.lower()
    return "pixel" if ("claude" in m or "anthropic" in m) else "norm1000"
