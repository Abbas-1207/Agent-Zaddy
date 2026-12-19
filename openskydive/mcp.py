"""MCP (Model Context Protocol), both ways, over stdio.

As a client: OpenSkydive starts the MCP servers you list in Settings → MCP servers (the same
{"mcpServers": {...}} JSON that Claude Desktop and Cursor use) and the agent can call their tools
with {"a":"mcp","server":"github","tool":"search_issues","args":{...}}. Results go back to the model.

As a server: `openskydive mcp` lets other agents (Claude Code, Cursor, Claude Desktop…) drive
your computer through OpenSkydive:

    claude mcp add openskydive -- openskydive mcp

Tools: run_task(task) does a task on screen and returns the summary; screenshot() returns the screen.
"""
from __future__ import annotations

import base64
import json
import os
import queue
import subprocess
import sys
import threading
import time

PROTOCOL = "2025-06-18"
CLIENT_INFO = {"name": "openskydive", "version": "0"}
MAX_TOOLS = 60
MAX_RESULT = 4000


class MCPError(RuntimeError):
    pass


# ---------------------------------------------------------------------- client
class StdioServer:
    """One MCP server process, spoken to over stdin/stdout."""

    def __init__(self, name: str, command: str, args=None, env=None, cwd=None, timeout: float = 30.0):
        from . import __version__
        CLIENT_INFO["version"] = __version__
        self.name, self.timeout = name, timeout
        self.proc = subprocess.Popen([command, *(args or [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env={**os.environ, **(env or {})}, cwd=cwd,
                                     text=True, encoding="utf-8", bufsize=1)
        self._id = 0
        self._lock = threading.Lock()
        self._waiting: dict[int, queue.Queue] = {}
        threading.Thread(target=self._read, daemon=True, name=f"mcp-{name}").start()
        self.info = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                                "clientInfo": CLIENT_INFO})
        self.notify("notifications/initialized")
        self.tools = self._list_tools()

    def _read(self):
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if "id" in msg and ("result" in msg or "error" in msg):
                q = self._waiting.pop(msg["id"], None)
                if q:
                    q.put(msg)
            elif "id" in msg and "method" in msg:           # a request from the server: we support none
                self._send({"jsonrpc": "2.0", "id": msg["id"],
                            "error": {"code": -32601, "message": "not supported by this client"}})
        for q in list(self._waiting.values()):
            q.put({"error": {"message": "the server exited"}})

    def _send(self, msg: dict):
        with self._lock:
            self.proc.stdin.write(json.dumps(msg) + "\n")
            self.proc.stdin.flush()

    def request(self, method: str, params: dict | None = None, timeout: float | None = None):
        self._id += 1
        i, q = self._id, queue.Queue()
        self._waiting[i] = q
        self._send({"jsonrpc": "2.0", "id": i, "method": method, **({"params": params} if params else {})})
        try:
            msg = q.get(timeout=timeout or self.timeout)
        except queue.Empty:
            self._waiting.pop(i, None)
            raise MCPError(f"{self.name}: no answer to {method}")
        if "error" in msg:
            raise MCPError(f"{self.name}: {msg['error'].get('message', msg['error'])}")
        return msg.get("result") or {}

    def notify(self, method: str, params: dict | None = None):
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def _list_tools(self) -> list[dict]:
        tools, cursor = [], None
        while len(tools) < MAX_TOOLS:
            r = self.request("tools/list", {"cursor": cursor} if cursor else None)
            tools += r.get("tools", [])
            cursor = r.get("nextCursor")
            if not cursor:
                break
        return tools[:MAX_TOOLS]

    def call(self, tool: str, args: dict, timeout: float = 120.0) -> str:
        r = self.request("tools/call", {"name": tool, "arguments": args or {}}, timeout=timeout)
        parts = []
        for c in r.get("content", []):
            if c.get("type") == "text":
                parts.append(c.get("text", ""))
            elif c.get("type") == "resource":
                parts.append(str(c.get("resource", {}).get("text", "[resource]")))
            else:
                parts.append(f"[{c.get('type')}]")
        if not parts and r.get("structuredContent") is not None:
            parts.append(json.dumps(r["structuredContent"]))
        text = "\n".join(parts).strip() or "(no output)"
        if len(text) > MAX_RESULT:
            text = text[:MAX_RESULT] + "… (cut)"
        return ("ERROR: " if r.get("isError") else "") + text

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(3)
        except Exception:
            self.proc.kill()


def _signature(tool: dict) -> str:
    props = (tool.get("inputSchema") or {}).get("properties") or {}
    req = set((tool.get("inputSchema") or {}).get("required") or [])
    return ", ".join(f"{k}{'' if k in req else '?'}" for k in props)


class Hub:
    """All the configured servers, for the agent."""

    def __init__(self, servers: dict, log=print):
        self.servers: dict[str, StdioServer] = {}
        self.errors: dict[str, str] = {}
        for name, spec in (servers or {}).items():
            if not isinstance(spec, dict) or spec.get("disabled") or not spec.get("command"):
                continue
            try:
                self.servers[name] = StdioServer(name, spec["command"], spec.get("args"), spec.get("env"),
                                                 spec.get("cwd"))
            except Exception as e:
                self.errors[name] = str(e)
                log(f"openskydive · MCP server {name} didn't start: {e}")

    def __bool__(self):
        return bool(self.servers)

    def prompt_actions(self) -> str:
        if not self.servers:
            return ""
        lines = ['{"a":"mcp","server":"S","tool":"T","args":{...}}  call a tool on a connected MCP server:']
        for s in self.servers.values():
            for t in s.tools:
                desc = " ".join(str(t.get("description") or "").split())[:110]
                lines.append(f"    {s.name}.{t['name']}({_signature(t)})  {desc}")
        return "\n".join(lines) + "\n"

    def call(self, server: str, tool: str, args: dict) -> str:
        s = self.servers.get(server)
        if not s:
            return f"no MCP server called {server!r} (have: {', '.join(self.servers) or 'none'})"
        if not any(t["name"] == tool for t in s.tools):
            return f"{server} has no tool {tool!r}"
        try:
            return s.call(tool, args)
        except MCPError as e:
            return f"ERROR: {e}"

    def close(self):
        for s in self.servers.values():
            s.close()


# ---------------------------------------------------------------------- server
SERVER_TOOLS = [
    {"name": "run_task",
     "description": "Do a task on this computer's screen with OpenSkydive (it sees the screen and uses the mouse "
                    "and keyboard), then return its summary. The user watches it happen and can stop it.",
     "inputSchema": {"type": "object", "properties": {
         "task": {"type": "string", "description": "What to do, in plain words."},
         "timeout_s": {"type": "number", "description": "Give up after this many seconds (default 300)."}},
         "required": ["task"]}},
    {"name": "screenshot",
     "description": "A picture of the screen right now (JPEG).",
     "inputSchema": {"type": "object", "properties": {}}},
]


def _run_task(task: str, timeout: float) -> tuple[str, bool]:
    r = subprocess.run([sys.executable, "-m", "openskydive.cli", task, "--no-voice", "--no-talk-back"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       stdin=subprocess.DEVNULL)
    out = r.stdout
    done = [l for l in out.splitlines() if l.startswith(("✅", "❓", "■", "⛔"))]
    summary = "\n".join(done[-3:]) or out.strip()[-1500:] or r.stderr.strip()[-800:]
    return summary.lstrip("✅ ").strip(), r.returncode != 0


def _screenshot() -> str:
    import io
    import mss
    from PIL import Image
    with mss.mss() as m:
        shot = m.grab(m.monitors[1])
    img = Image.frombytes("RGB", shot.size, shot.rgb)
    img.thumbnail((1280, 1280))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


def serve(stdin=None, stdout=None):
    """Answer MCP requests on stdin/stdout until stdin closes."""
    from . import __version__
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout

    def reply(i, result=None, error=None):
        msg = {"jsonrpc": "2.0", "id": i}
        msg.update({"error": error} if error else {"result": result})
        stdout.write(json.dumps(msg) + "\n")
        stdout.flush()

    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply(None, error={"code": -32700, "message": "parse error"})
            continue
        method, i, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if i is None:                                    # a notification: nothing to answer
            continue
        if method == "initialize":
            reply(i, {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "openskydive", "version": __version__},
                      "instructions": "Use run_task to do things on the user's screen; the user can see and "
                                      "stop it. Use screenshot to look first."})
        elif method == "ping":
            reply(i, {})
        elif method == "tools/list":
            reply(i, {"tools": SERVER_TOOLS})
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            try:
                if name == "run_task":
                    text, failed = _run_task(str(args["task"]), float(args.get("timeout_s") or 300))
                    reply(i, {"content": [{"type": "text", "text": text}], "isError": failed})
                elif name == "screenshot":
                    reply(i, {"content": [{"type": "image", "data": _screenshot(), "mimeType": "image/jpeg"}]})
                else:
                    reply(i, error={"code": -32602, "message": f"unknown tool {name}"})
            except subprocess.TimeoutExpired:
                reply(i, {"content": [{"type": "text", "text": "timed out"}], "isError": True})
            except Exception as e:
                reply(i, {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True})
        else:
            reply(i, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    serve()
