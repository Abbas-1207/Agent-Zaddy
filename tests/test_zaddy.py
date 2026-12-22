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
    monkeypatch.setattr(focus, "windows", lambda: False)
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
    popen.assert_called_once_with([str(fake)], shell=False)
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


def native_session(monkeypatch, request, initial="", readback=True):
    ag = harness(monkeypatch, [])
    monkeypatch.setattr(focus, "windows", lambda: True)
    events = []
    contents = [initial]
    def launch(app, goal, stopped):
        events.append(("launch", app))
        return NOTE
    def write(a):
        events.append(("typed", a["text"]))
        if readback:
            contents[0] += a["text"]
        return "ok"
    monkeypatch.setattr(focus, "start_verified", launch)
    monkeypatch.setattr(focus, "foreground", lambda: NOTE if events else SHELL)
    monkeypatch.setattr(focus, "editor_state", lambda _: (contents[0], len(contents[0]), len(contents[0])))
    ag.x.run.side_effect = write
    return ag, events


def test_powershell_start_launches_then_types_once(monkeypatch):
    request = "Open Notepad and type exactly once: Hello, दोस्त!"
    ag, events = native_session(monkeypatch, request)
    result = ag.run_task(request)
    assert result.done and result.actions == 2
    assert events == [("launch", "notepad"), ("typed", "Hello, दोस्त!")]
    ag.c.stream_text.assert_not_called()
    ag.c.complete.assert_not_called()


@pytest.mark.parametrize("initial,passed", [("Hello", True), ("my original notes", False)])
def test_no_duplicate_or_overwriting_restored_document(monkeypatch, initial, passed):
    request = "Open Notepad and type exactly once: Hello"
    ag, events = native_session(monkeypatch, request, initial)
    assert ag.run_task(request).done is passed
    assert events == [("launch", "notepad")]


def test_changed_focus_after_launch_does_not_write(monkeypatch):
    request = "Open Notepad and type exactly once: Hello"
    ag, events = native_session(monkeypatch, request)
    monkeypatch.setattr(focus, "foreground", lambda: SHELL)
    assert not ag.run_task(request).done
    assert events == [("launch", "notepad")]


def test_failed_launch_never_falls_back_to_model(monkeypatch):
    request = "Open Chrome and search"
    ag, _ = native_session(monkeypatch, request)
    monkeypatch.setattr(focus, "start_verified", Mock(side_effect=UnsafeInput("Cannot find chrome")))
    result = ag.run_task(request)
    assert not result.done and "Cannot find chrome" in result.summary
    ag.x.run.assert_not_called()
    ag.c.stream_text.assert_not_called()


@pytest.mark.parametrize("request_text,app", [
    ("Notepad open karo", "notepad"), ("Bhai, Chrome kholo", "chrome"),
    ("Open Microsoft Edge", "msedge"), ("Open OneNote", "onenote"),
    ("Notepad open pannu", "notepad"), ("افتح Chrome", "chrome"),
    ("Abre Chrome", "chrome"), ("Don't open Notepad", None),
    ("Describe how to open Chrome", None), ("Start powershell", None)])
def test_launch_intent(request_text, app):
    assert focus.launch_request(request_text) == app


@pytest.mark.parametrize("suffix", ["", ".", ":"])
def test_missing_sentence_opens_but_never_invents_text(monkeypatch, suffix):
    request = "Open Notepad and type exactly once" + suffix
    ag, events = native_session(monkeypatch, request)
    st = ag.run_task(request)
    assert not st.done and "Specify the sentence" in st.summary
    assert events == [("launch", "notepad")] and not ag.c.stream_text.called


def test_resume_after_launch_timeout_needs_focus_and_never_relaunches(monkeypatch):
    request = "Open Notepad and type exactly once: Hello"
    ag, events = native_session(monkeypatch, request)
    launch = Mock(side_effect=UnsafeInput("Timed out"))
    monkeypatch.setattr(focus, "start_verified", launch)
    assert not ag.run_task(request).done
    ag.inbox.put(("text", "/resume", time.monotonic()))
    st = ag.run_task()
    assert not st.done and "Resume held" in st.summary and not ag.c.stream_text.called
    monkeypatch.setattr(focus, "foreground", lambda: NOTE)
    ag.inbox.put(("text", "/resume", time.monotonic()))
    assert ag.run_task().done
    assert launch.call_count == 1 and events == [("typed", "Hello")]


def test_chrome_standard_path_delayed_focus_and_missing_exe(monkeypatch, tmp_path):
    monkeypatch.setattr(focus, "windows", lambda: True)
    for name in focus.PROGRAMS:
        monkeypatch.setenv(name, str(tmp_path))
    popen = Mock()
    monkeypatch.setattr(focus.subprocess, "Popen", popen)
    with pytest.raises(UnsafeInput, match="Cannot find chrome"):
        focus.start_verified("chrome", "Open Chrome", StopSignal())
    path = tmp_path / "Google/Chrome/Application/chrome.exe"
    path.parent.mkdir(parents=True)
    path.touch()
    chrome = Focus(21, 22, 23, "chrome", "New tab", "Chrome_WidgetWin_1")
    windows = iter([SHELL, Focus(21, 0, 23, "chrome", "No control"), chrome])
    monkeypatch.setattr(focus, "foreground", lambda: next(windows))
    assert focus.start_verified("chrome", "Open Chrome and search", StopSignal()) == chrome
    popen.assert_called_once_with([str(path)], shell=False)
    monkeypatch.setattr(focus, "foreground", lambda: SHELL)
    with pytest.raises(UnsafeInput, match="No input sent"):
        focus.start_verified("chrome", "Open Chrome", StopSignal(), .055)
    stop = StopSignal()
    stop.set()
    with pytest.raises(UnsafeInput, match="Stopped"):
        focus.start_verified("chrome", "Open Chrome", stop)
    assert popen.call_count == 2


@pytest.mark.parametrize("request_text", ["Type PowerShell", "Type 'open terminal' in Notepad",
                                          "Open Notepad and type exactly once: open terminal"])
def test_terminal_name_in_content_is_not_permission(request_text):
    with pytest.raises(UnsafeInput):
        focus.check_target(SHELL, request_text, {"a": "type", "text": "PowerShell"})


def test_island_flags_animation_and_buttons(monkeypatch):
    import os
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from ultradive import overlay_qt as ui, hotkeys

    app = QApplication.instance() or QApplication([])
    events = []
    monkeypatch.setattr(ui, "_out", events.append)
    hud = ui.Hud(True, settings={"remember_position": False})
    hud.show()
    try:
        assert hud.frame_timer.interval() == 16 and hud.frame_timer.timerType() == Qt.PreciseTimer
        assert hud.windowFlags() & Qt.WindowStaysOnTopHint
        assert hud.idle and hud.windowFlags() & Qt.WindowTransparentForInput
        screen = app.primaryScreen().availableGeometry()
        assert abs(hud.geometry().center().x() - screen.center().x()) <= 1
        assert hud.y() + ui.M == screen.top() + 12
        hud.handle({"op": "state", "state": "listening"})
        assert not hud.windowFlags() & Qt.WindowTransparentForInput
        QTest.qWait(340)
        assert hud.pw == ui.W
        hud.handle({"op": "jobs", "names": ["Coder", "Checker"]})
        assert hud.jobs == ["Coder", "Checker"]
        hud.handle({"op": "approval", "text": "Allow?", "options": ["Deny", "Approve 123"]})
        assert hud._hit(hud.opt_rects[1].center()) is None
        QTest.qWait(340)
        assert hud.expanded and not hud.edit.isVisible() and len(hud.opt_rects) == 2
        assert not any(e.startswith("answer ") for e in events)
        QTest.mouseClick(hud, Qt.LeftButton, Qt.NoModifier, hud.opt_rects[1].center().toPoint())
        assert 'answer "Approve 123"' in events
        hud.handle({"op": "state", "state": "ready"})
        QTest.qWait(320)
        assert hud.windowFlags() & Qt.WindowTransparentForInput and hud.pw == ui.WI
        assert hotkeys.DEFAULTS["pill"] == "Ctrl+Alt+H"
        hud.handle({"op": "toggle"})
        assert not hud.isVisible()
        hud.handle({"op": "toggle"})
        assert hud.isVisible()
    finally:
        hud.close()


def test_chrome_foreground_change_blocks_model_typing(monkeypatch):
    a = harness(monkeypatch, [dict(TYPE, app="chrome")])
    chrome = Focus(100, 101, 102, "chrome", "New tab", "Chrome_WidgetWin_1")
    other = Focus(110, 111, 102, "chrome", "Old tab", "Chrome_WidgetWin_1")
    monkeypatch.setattr(focus, "windows", lambda: True)
    monkeypatch.setattr(focus, "start_verified", Mock(return_value=chrome))
    monkeypatch.setattr(focus, "foreground", Mock(side_effect=[chrome, other]))
    result = a.run_task("Open Chrome and type Hi")
    assert not result.done and "lost focus" in result.summary
    a.x.run.assert_not_called()


def test_native_stop_and_resume_with_launched_editor(monkeypatch):
    task = "Open Notepad and type exactly once: Hello"
    a, events = native_session(monkeypatch, task)
    parts = []
    def write(action):
        if not parts:
            parts.append("He")
            a.x.typed_count = 2
            a.x.stopped.set()
            raise Stopped()
        parts.append(action["text"])
        return "ok"
    def contents(_):
        value = "".join(parts)
        return value, len(value), len(value)
    a.x.run.side_effect = write
    monkeypatch.setattr(focus, "editor_state", contents)
    assert not a.run_task(task).done
    a.inbox.put(("text", "/resume", time.monotonic()))
    assert a.run_task().done and parts == ["He", "llo"]
    assert events == [("launch", "notepad")] and not a.c.stream_text.called
