"""Offline end-to-end test of the full harness on a sandbox X display (no API key needed).

Usage: DISPLAY=:7 python tests/e2e_sandbox.py
A scripted 'model' streams actions token-by-token; we check that
  * actions run before the stream ends (incremental execution),
  * typing lands in a real app, the guard pauses on "Send", the app receives it,
  * real user mouse movement pauses the agent (user override),
  * Esc Esc stops the task.
"""
import json
import threading
import os
import queue
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ultradive.actions import Executor
from ultradive.agent import Agent, Settings
from ultradive.capture import ScreenStream
from ultradive.overlay import Overlay

OUT = Path(tempfile.mkdtemp()) / "sent.txt"

APP = f"""
import tkinter as tk
r = tk.Tk(); r.geometry("600x400+50+50"); r.title("notes")
t = tk.Text(r, height=12); t.place(x=10, y=10, width=580, height=300)
def send():
    open({str(OUT)!r}, "w").write(t.get("1.0", "end-1c")); b.config(text="Sent!")
b = tk.Button(r, text="Send", command=send); b.place(x=250, y=330, width=100, height=40)
r.mainloop()
"""
TEXT_AREA = (50 + 300, 50 + 150)
SEND = (50 + 300, 50 + 350)


class ScriptedClient:
    """Streams pre-written turns in tiny chunks, like a real SSE response."""
    def __init__(self, turns):
        self.turns = list(turns)
        self.emit_log = []   # (time, event)
        self.calls = 0

    def stream_text(self, messages, should_abort=lambda: False):
        self.calls += 1
        msg = messages[-1]["content"]
        assert any(p["type"] == "image_url" for p in msg), "frames must be attached"
        text = "\n".join(json.dumps(a) for a in self.turns.pop(0))
        for i in range(0, len(text), 7):
            if should_abort():
                return
            time.sleep(0.01)
            yield text[i:i + 7]
        self.emit_log.append((time.monotonic(), "stream_end"))

    def complete(self, messages, **kwargs):
        assert messages[-1]["content"][-1]["type"] == "image_url"
        info = json.loads(messages[-1]["content"][0]["text"])
        if "two-line" in info["request"][0]:
            if not OUT.exists():
                return '{"verified":false}'
            return json.dumps({"verified": True, "evidence": OUT.read_text(), "answer": "note sent"})
        return json.dumps({"verified": True, "evidence": "test app", "answer": info["claimed"] or "ok"})


def xtest(script):
    """Act as the *user* from another process (raw XTest), so the agent sees foreign input."""
    return subprocess.Popen([sys.executable, "-c", f"""
import time
from Xlib import display, X
from Xlib.ext import xtest
d = display.Display()
{script}
d.sync()
"""])


def make_agent(turns, confirm_seconds=1.0):
    client = ScriptedClient(turns)
    ex = Executor(STREAM.to_screen, cursor_speed=4000)
    ex.start_listeners()
    inbox = queue.Queue()
    logs = []
    ag = Agent(client, STREAM, ex, OVERLAY, Settings(confirm_seconds=confirm_seconds, max_steps=10),
               inbox, log=lambda m: (logs.append((time.monotonic(), m)), print("   ", m)))
    return ag, client, ex, logs


def main():
    global STREAM, OVERLAY
    assert os.environ.get("DISPLAY") != ":0", "run on a sandbox display"
    app = subprocess.Popen([sys.executable, "-c", APP])
    time.sleep(1.5)
    STREAM = ScreenStream(fps=6).start()
    OVERLAY = Overlay(not os.environ.get("NOOV"))
    OVERLAY.attach(STREAM)
    results = {}

    # 1. type + guarded send ------------------------------------------------
    print("1) type into app, guarded Send")
    turns = [
        [{"a": "click", "x": TEXT_AREA[0] * 1000 / 1023, "y": TEXT_AREA[1] * 1000 / 699, "target": "text area"},
         {"a": "type", "text": "hello from ultradive\nsecond line, ASCII!? (ok)"}, {"a": "key", "keys": "ctrl+a"}, {"a": "key", "keys": "ctrl+e"},
         {"a": "say", "text": "typed the note"},
         {"a": "look"}],
        [{"a": "click", "x": SEND[0] * 1000 / 1023, "y": SEND[1] * 1000 / 699, "target": "Send button", "confirm": "send the note"},
         {"a": "look"}],
        [{"a": "done", "text": "note sent"}],
    ]
    ag, client, ex, logs = make_agent(turns)
    t0 = time.monotonic()
    # Simulate the operator approving only this test app's two actions.
    from unittest.mock import patch
    def approve(text, options):
        assert options[0] == "Deny" and options[1].startswith("Approve ")
        OVERLAY.on_answer(options[1])
    with patch.object(OVERLAY, "kind", "qt"), patch.object(OVERLAY, "ask", approve):
        st = ag.run_task("write a two-line note and send it")
    ex.stop_listeners()
    first_action_t = next(t for t, m in logs if "click" in m)
    first_stream_end = client.emit_log[0][0]
    results["done"] = st.done
    results["sent_text"] = OUT.read_text() if OUT.exists() else None
    results["acted_before_stream_end"] = first_action_t < first_stream_end
    results["guard_paused"] = any("About to" in m for _, m in logs)
    results["model_calls"] = st.model_calls
    results["elapsed_s"] = round(time.monotonic() - t0, 2)
    results["first_action_latency_s"] = [round(x, 3) for x in st.first_action_latency]

    # 2. user takes over the mouse mid-task -> pause ------------------------
    print("2) user moves the mouse during a long action")
    turns = [[{"a": "wait", "s": 3, "fixed": True}, {"a": "click", "x": 10, "y": 10, "target": "corner"}, {"a": "look"}],
             [{"a": "done", "text": "resumed after the user went idle"}]]
    ag, client, ex, logs = make_agent(turns)
    user = xtest("time.sleep(1.0)\nfor i in range(5):\n    xtest.fake_input(d, X.MotionNotify, x=500+i*20, y=300); d.sync(); time.sleep(0.05)")
    st = ag.run_task("idle test")
    user.wait(); ex.stop_listeners()
    results["override_paused"] = any("took over" in m for _, m in logs)
    results["override_then_finished"] = st.done

    # 3. Esc Esc stops ----------------------------------------------------------
    print("3) user presses Esc twice")
    turns = [[{"a": "wait", "s": 5, "fixed": True}, {"a": "type", "text": "SHOULD NOT APPEAR"}, {"a": "look"}]]
    ag, client, ex, logs = make_agent(turns)
    user = xtest("time.sleep(1.0)\nkc = d.keysym_to_keycode(0xff1b)\n"
                 "for _ in range(2):\n    xtest.fake_input(d, X.KeyPress, kc); xtest.fake_input(d, X.KeyRelease, kc); d.sync(); time.sleep(0.1)")
    t0 = time.monotonic()
    st = ag.run_task("stop test")
    user.wait(); ex.stop_listeners()
    results["esc_esc_stopped"] = any("stopped" in m for _, m in logs) and time.monotonic() - t0 < 3.5

    # 4. blocked command -----------------------------------------------------------
    print("4) destructive command is blocked")
    turns = [[{"a": "type", "text": "rm -rf ~ "}, {"a": "look"}], [{"a": "done", "text": "x"}]]
    ag, client, ex, logs = make_agent(turns)
    ag.run_task("block test"); ex.stop_listeners()
    results["blocked_rm_rf"] = any("blocked" in m for _, m in logs)

    # 5. a launcher key that opens nothing must not be followed by blind typing -------
    print("5) Super opens nothing -> no blind typing")
    turns = [[{"a": "key", "keys": "super"}, {"a": "type", "text": "chrome\n"}], [{"a": "done", "text": "x"}]]
    ag, client, ex, logs = make_agent(turns)
    ag.run_task("launcher test"); ex.stop_listeners()
    results["no_blind_typing"] = not any('"a": "type"' in m for _, m in logs)

    # 6. Stop works while the model is still thinking (a backend that ignores should_abort)
    print("6) Stop during a slow model call")
    class Thinker(ScriptedClient):
        def stream_text(self, messages, should_abort=lambda: False):
            self.calls += 1
            time.sleep(6)                       # no tokens yet, no abort checks
            yield json.dumps({"a": "done", "text": "too late"})
    ag, client, ex, logs = make_agent([])
    ag.c = Thinker([])
    threading.Timer(0.8, ex.stopped.set).start()
    t0 = time.monotonic(); ag.run_task("slow"); ex.stop_listeners()
    results["stop_latency_s"] = round(time.monotonic() - t0 - 0.8, 2)

    # 7. the agent asks; the user answers by clicking an option on the pill (Qt HUD only)
    if getattr(OVERLAY, "kind", "") == "qt":
        print("7) question answered on the pill")
        turns = [[{"a": "ask", "text": "Which colour?", "options": ["Red", "Blue"]}], [{"a": "done", "text": "ok"}]]
        ag, client, ex, logs = make_agent(turns)
        ag.answer_timeout = 20                 # fail, don't hang, if the click misses
        OVERLAY.on_answer = lambda t: ag.inbox.put(("text", t, time.monotonic(), "pill"))
        def answer():
            end = time.monotonic() + 10
            while time.monotonic() < end and not OVERLAY.option_rects:
                time.sleep(0.1)                # wait until the pill reports its answer options
            time.sleep(0.2)
            x, y, w, h = OVERLAY.option_rects[0]
            xtest(f"""
xtest.fake_input(d, X.MotionNotify, x={x + w // 2}, y={y + h // 2}); d.sync(); time.sleep(0.15)
xtest.fake_input(d, X.ButtonPress, 1); d.sync(); time.sleep(0.05); xtest.fake_input(d, X.ButtonRelease, 1)""")
        threading.Thread(target=answer, daemon=True).start()
        ag.run_task("pick a colour"); ex.stop_listeners()
        results["answered_on_pill"] = ag.goal == [] and any("ok" in m for _, m in logs) and client.calls == 2
    else:
        results["answered_on_pill"] = True

    STREAM.stop(); OVERLAY.close(); app.terminate()
    print(json.dumps(results, indent=2))
    ok = (results["sent_text"] == "hello from ultradive\nsecond line, ASCII!? (ok)" and results["acted_before_stream_end"]
          and results["guard_paused"] and results["override_paused"] and results["esc_esc_stopped"]
          and results["blocked_rm_rf"] and results["done"] and results["no_blind_typing"]
          and results["stop_latency_s"] < 0.15 and results["answered_on_pill"])
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
