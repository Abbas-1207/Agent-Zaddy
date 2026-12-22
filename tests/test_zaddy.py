"""No user desktop, credentials, or remote model are needed."""
import json
import queue
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import httpx
import pytest

from ultradive import checkpoint, focus, guard, model, tts
from ultradive.actions import Executor, StopSignal, Stopped
from ultradive.agent import Agent, Settings
from ultradive.focus import Focus, UnsafeInput

NOTE = Focus(10, 11, 12, "notepad", "Untitled", "RichEditD2DPT")
SHELL = Focus(20, 21, 22, "windowsterminal", "PowerShell")
TYPE = {"a": "type", "text": "Hi", "app": "notepad"}
PROOF = '{"verified":true,"evidence":"Hi in Notepad","answer":"Hi typed once"}'


@pytest.mark.parametrize("stream", [True, False])
def test_ollama_native_vision(monkeypatch, stream):
    def respond(req):
        assert req.url.path == "/api/chat"
        body = json.loads(req.content)
        assert body["options"]["num_ctx"] >= 16384
        assert body["messages"][0] == {"role": "user", "content": "read", "images": ["YWJj"]}
        assert "Authorization" not in req.headers
        return httpx.Response(200, text='{"message":{"content":"Hi"},"done":true}\n')

    monkeypatch.setenv("ULTRADIVE_OLLAMA_URL", "http://localhost:11434/v1")
    c = model.Client("ollama:qwen2.5vl:7b")
    c.http = httpx.Client(transport=httpx.MockTransport(respond))
    msgs = [{"role": "user", "content": [{"type": "text", "text": "read"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,YWJj"}}]}]
    assert ("".join(c.stream_text(msgs)) if stream else c.complete(msgs)) == "Hi"
    c.http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(400, text="context exceeded")))
    with pytest.raises(model.ModelError, match="num_ctx=16384"):
        c.complete(msgs)


@pytest.mark.parametrize("dest", [SHELL, Focus(1, 2, 3, "powershell", "Notepad"),
    Focus(1, 2, 3, "onenote", "Notepad"), Focus(1, 2, 3, "notepad", "Find", "Button")])
def test_focus_mismatch(dest):
    with pytest.raises(UnsafeInput):
        focus.check_target(dest, "Open Notepad and type Hi", TYPE)


def test_requested_terminal_and_launcher():
    focus.check_target(SHELL, "Type dir in PowerShell", {"a": "type", "text": "dir"})
    with pytest.raises(UnsafeInput):
        focus.check_target(SHELL, "Never type into PowerShell", {"a": "type", "text": "dir"})
    search = Focus(1, 2, 3, "searchhost", "Start")
    focus.check_target(search, "Open Notepad", dict(TYPE, text="notepad"))
    with pytest.raises(UnsafeInput):
        focus.check_target(search, "Open Notepad", TYPE)


def test_focus_lost_during_typing(monkeypatch):
    calls = iter([NOTE, SHELL])
    monkeypatch.setattr(focus, "foreground", lambda: next(calls))
    x = Executor.__new__(Executor)
    x.paused, x.stopped, x.type_delay, x.kb = threading.Event(), StopSignal(), 0, Mock()
    x.input_check = lambda: focus.unchanged(NOTE)
    with pytest.raises(UnsafeInput):
        x.type("Hi")
    x.kb.char.assert_called_once_with("H")


@pytest.mark.parametrize("action", [
    {"a": "click", "target": t} for t in ("Send", "Post", "Delete", "Buy", "Spend", "Close pinned tab", "Unpin")
] + [{"a": "key", "keys": k} for k in ("ctrl+w", "Control+Shift+W", "ctrl+f4", "alt+f4", "del", "return")] +
    [{"a": "click", "button": "middle"}, {"a": "type", "text": "hello\n"}])
def test_requires_consent(action):
    assert guard.assess(action)[0] == "confirm"


def test_explicit_consent_only():
    x = NS(stopped=StopSignal())
    ov = Mock(enabled=True, on_answer=None)
    assert not guard.confirm(x, ov, "Send", .01)
    ov.ask.side_effect = lambda _, opts: ov.on_answer("Approve")
    assert not guard.confirm(x, ov, "Send", .1)
    ov.ask.side_effect = lambda _, opts: ov.on_answer(opts[1])
    assert guard.confirm(x, ov, "Send", .1)
    x.stopped.set()
    assert not guard.confirm(x, ov, "Send", .1)
    client = Mock()
    client.complete.side_effect = RuntimeError()
    assert not guard.review(client, "", {}, "")[0]


def harness(monkeypatch, turns, answer="", max_steps=4):
    monkeypatch.setattr(focus, "foreground", lambda: NOTE)
    monkeypatch.setattr(focus, "editor_state", lambda _: None)
    x = Mock(user_activity_t=0, stopped=StopSignal(), paused=threading.Event(), typed_count=0)
    x.run.return_value = "ok"
    def frame():
        return NS(t=time.monotonic(), jpeg_b64=lambda *args: "eA==")
    screen = Mock(model_size=(640, 400))
    screen.fresh.side_effect = frame
    screen.frames_since.side_effect = lambda *args: [frame()]
    client = Mock()
    client.stream_text.side_effect = lambda *args, **kwargs: iter([json.dumps(turns.pop(0)) + "\n"])
    client.complete.return_value = answer
    agent = Agent(client, screen, x, Mock(enabled=False), Settings(max_steps=max_steps), queue.Queue())
    agent.schedules = False
    return agent


def test_action_verified_without_done_even_at_limit(monkeypatch):
    ag = harness(monkeypatch, [TYPE], PROOF, max_steps=1)
    result = ag.run_task("Type Hi into Notepad")
    assert result.done and result.summary == "Hi typed once"
    assert ag.s.fresh.call_count >= 2
    ag.x.run.assert_called_once()


@pytest.mark.parametrize("reply", ["", "ALLOW", '{"verified":true}', '{"verified":false}', "done"])
def test_done_needs_evidence(monkeypatch, reply):
    ag = harness(monkeypatch, [{"a": "done", "text": "perfect"}], reply)
    st = ag.run_task("Type Hi into Notepad")
    assert not st.done and "not verified" in st.summary


def test_loop_interrupted_before_second_write(monkeypatch):
    ag = harness(monkeypatch, [TYPE, {"a": "look"}, dict(TYPE, target="other")])
    st = ag.run_task("Type Hi into Notepad")
    assert not st.done and "Repeated type" in st.summary
    ag.x.run.assert_called_once()


def test_mislabelled_click_fails_closed(monkeypatch):
    ag = harness(monkeypatch, [{"a": "click", "target": "innocent", "x": 500, "y": 12}])
    assert not ag.run_task("Do a task").done
    ag.x.run.assert_not_called()


def test_stop_while_reviewing(monkeypatch):
    ag = harness(monkeypatch, [{"a": "key", "keys": "ctrl+w"}])
    ag.speaker = Mock()
    ag.reviewer = Mock()
    release = threading.Event()
    def review(*args, **kwargs):
        ag.x.stopped.set()
        release.wait(2)
        return "ALLOW"
    ag.reviewer.complete.side_effect = review
    t = time.monotonic()
    st = ag.run_task("Close a tab")
    release.set()
    assert not st.done and time.monotonic() - t < 1
    ag.speaker.stop.assert_called()
    ag.x.run.assert_not_called()


def test_stop_flushes_audio_and_kills_system_voice():
    voice = tts.Speaker.__new__(tts.Speaker)
    voice._cv, voice._stop, voice.idle = threading.Condition(), threading.Event(), threading.Event()
    voice._proc, voice._output, voice._q = Mock(), Mock(), ["queued"]
    voice._proc.poll.return_value = None
    output = voice._output
    voice.stop()
    output.stop.assert_called_once()
    voice._proc.terminate.assert_called_once()
    assert voice._stop.is_set() and not voice._q


def test_exact_suffix_or_hold(monkeypatch):
    ledger = checkpoint.Ledger()
    ledger.interrupted(TYPE, NOTE, ("abc", 1, 2), 1)
    monkeypatch.setattr(focus, "foreground", lambda: NOTE)
    monkeypatch.setattr(focus, "editor_state", lambda _: ("aHc", 2, 2))
    assert ledger.remainder() == dict(TYPE, text="i")
    monkeypatch.setattr(focus, "editor_state", lambda _: ("aHc", 0, 0))
    with pytest.raises(UnsafeInput):
        ledger.remainder()
    monkeypatch.setattr(focus, "foreground", lambda: SHELL)
    with pytest.raises(UnsafeInput):
        ledger.remainder()
    ledger.interrupted(TYPE, None, None, 1)
    with pytest.raises(UnsafeInput):
        ledger.remainder()


@pytest.mark.parametrize("after", ["Hi", "HiHi", ""])
def test_exact_notepad_readback_beats_model_claim(monkeypatch, after):
    ag = harness(monkeypatch, [TYPE], PROOF)
    monkeypatch.setattr(focus, "editor_state", lambda _: (after, 2, 2) if ag.x.run.called else ("", 0, 0))
    st = ag.run_task("Open Notepad and type exactly once: Hi")
    assert st.done == (after == "Hi")
    ag.c.complete.assert_not_called()


def test_resume_continues_partial_task_and_checks_result(monkeypatch):
    ag = harness(monkeypatch, [TYPE])
    contents = []
    monkeypatch.setattr(focus, "editor_state", lambda _: ("".join(contents), len(contents), len(contents)))

    def execute(a):
        if not contents:
            contents.append("H")
            ag.x.typed_count = 1
            ag.x.stopped.set()
            raise Stopped()
        contents.append(a["text"])
        return "ok"

    ag.x.run.side_effect = execute
    st = ag.run_task("Open Notepad and type exactly once: Hi")
    assert not st.done and contents == ["H"]
    ag.inbox.put(("text", "/resume", time.monotonic()))
    assert ag.run_task().done
    assert contents == ["H", "i"]
    assert ag.c.stream_text.call_count == 1


def test_no_paid_provider_or_paid_fallback(monkeypatch):
    for tag in ("claude-code:sonnet", "openai:gpt-4", "org/paid", "ollama:x-cloud"):
        with pytest.raises(model.ModelError):
            model.make_client(tag)
    with pytest.raises(model.ModelError):
        model.make_client("org/example:free", fallbacks=["org/billable"])
    monkeypatch.setenv("ULTRADIVE_OLLAMA_URL", "https://example.org/v1")
    with pytest.raises(model.ModelError):
        model.make_client("ollama:local")


def test_stop_discards_old_transcript_and_disarms_wake():
    from ultradive.transcribe import VoicePipeline, WakeGate
    inbox = queue.Queue()
    gate, stopped = WakeGate(), threading.Event()
    gate.filter("Hey Zaddy")
    t = Mock(name="local")
    t.transcribe.side_effect = ["Hey Zaddy send it", "Stop."]
    voice = VoicePipeline(t, inbox, gate=gate, on_stop=stopped.set)
    voice.cancel_pending()
    assert not gate.armed()
    voice.final(b"old", voice.cancelled_at - 1)
    voice.final(b"new", time.monotonic())
    voice.start()
    try:
        assert stopped.wait(2)
        assert inbox.empty()
    finally:
        voice.stop()
        voice.join(2)


def test_launch_waits_for_focus_and_never_types_in_shell(monkeypatch, tmp_path):
    import subprocess
    from pathlib import Path
    fake = tmp_path / "System32" / "notepad.exe"
    fake.parent.mkdir()
    fake.touch()
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setattr(focus, "sys", NS(platform="win32"))
    popen = Mock()
    monkeypatch.setattr(subprocess, "Popen", popen)
    windows = iter([SHELL, NOTE])
    monkeypatch.setattr(focus, "foreground", lambda: next(windows))
    assert "verified focus" in focus.launch("notepad", "Open Notepad", StopSignal())
    popen.assert_called_once_with([str(fake)])
    for bad in ["powershell", "cmd", "chrome"]:
        with pytest.raises(UnsafeInput):
            focus.launch(bad, "Open Notepad", StopSignal())


def test_repeated_key_aliases_and_wait():
    ledger = checkpoint.Ledger()
    ledger.record({"a": "key", "keys": "ctrl+t"}, "ok")
    with pytest.raises(UnsafeInput):
        ledger.check({"action": "hotkey", "key": "Control + T"})
    ledger.observe({"a": "wait", "s": 1})
    with pytest.raises(UnsafeInput):
        ledger.observe({"a": "wait", "s": 1})
