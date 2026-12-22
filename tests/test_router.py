"""Specialists never receive the desktop executor, inbox or consent callbacks."""
import shutil
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from ultradive import guard, local_tools, router
from ultradive.focus import UnsafeInput
from test_zaddy import harness, native_session

MODES = {
    "desktop": "pc",
    "text": "coder health translate podcast meeting knowledge checker",
    "mail": "email",
    "draft": "messenger social",
    "export": "calendar documents sheets slides image video music files transcribe voice",
    "web": "search shopping travel restaurants places",
    "local": "security",
    "budget": "budget",
}
ALL = {key: mode for mode, names in MODES.items() for key in names.split()}
CHECK = '{"verified":true,"evidence":"compared inputs"}'


def model(answer="A result", review=CHECK):
    client = Mock(provider="ollama")
    client.complete.side_effect = [answer, review]
    return client


@pytest.mark.parametrize("key,mode", ALL.items())
def test_each_route_and_permissions(monkeypatch, key, mode):
    assert set(router.SKILLS) == set(ALL)
    job = router.route("@" + key + " test")
    assert job.key == key and job.skill.mode == mode
    cancel = router.Cancel()
    client = model()
    monkeypatch.setattr(local_tools, "run", Mock(return_value="verified"))
    monkeypatch.setattr(local_tools, "search", Mock())
    if mode in {"web", "export", "local"}:
        assert job.approval
        with pytest.raises(UnsafeInput, match="Approval required"):
            router.perform(job, client, cancel)
        assert not client.complete.called and not local_tools.run.called and not local_tools.search.called
    elif mode == "desktop":
        with pytest.raises(UnsafeInput, match="PC hands"):
            router.perform(job, client, cancel, True)
    else:
        assert not job.approval
        if key == "budget":
            assert router.perform(job, client, cancel) == "verified"
        else:
            result = router.perform(job, client, cancel)
            assert result.startswith("Draft only") == (mode in ("draft", "mail"))
            assert client.complete.call_count == 2 and router.LANGUAGE in client.complete.call_args_list[0].args[0][0]["content"]
            assert not local_tools.run.called and not local_tools.search.called


@pytest.mark.parametrize("text,expected", [
    ("Bhai, Notepad kholo", "pc"), ("@pc Open WhatsApp and send a message", "messenger"),
    ("send an email to Pat", "email"), ("@pc post to my feed", "social"),
    ("Open Notepad and type exactly once: post a message", "pc"),
    ("Read the text on the screen", "pc"), ("traduce este texto", "translate"),
    ("ترجم لي", "translate"), ("अनुवाद करो", "translate"), ("மொழிபெயர் hello", "translate"),
    ("deep web search for buses", "search"), ("budget 2,-1", "budget"),
    ("@maps local parks", "places"), ("@defensive-security status", "security"),
])
def test_natural_routes(text, expected):
    assert router.route(text).key == expected


@pytest.mark.parametrize("text", ["@fake test", "@video", "@pc hello || @pc bye",
                                  "@coder x || @coder x", " || ".join(f"@coder {i}" for i in range(9))])
def test_refuse_invalid_batches(text):
    with pytest.raises(UnsafeInput):
        router.split(text)


def test_approval_denial_precedes_all_work(monkeypatch):
    a = harness(monkeypatch, [])
    monkeypatch.setattr(guard, "confirm", Mock(side_effect=[True, False]))
    monkeypatch.setattr(router, "perform", Mock())
    st = a.run_task("@documents Title | Contents || @search travel || @pc Open Chrome")
    assert not st.done and not router.perform.called and not a.x.run.called
    assert guard.confirm.call_count == 2


def test_mixed_batch_reports_once(monkeypatch):
    task = "Open Notepad and type exactly once: Hi"
    a, events = native_session(monkeypatch, task)
    a.log = Mock()
    st = a.run_task("@pc " + task + " || @budget 10.20,-3")
    assert st.done and "7.20" in st.summary and "Hi" in st.summary
    assert sum(call.args[0].startswith("✅") for call in a.log.call_args_list) == 1
    assert events == [("launch", "notepad"), ("typed", "Hi")]


def test_parallel_workers_and_checker(monkeypatch):
    a = harness(monkeypatch, [])
    a.c.provider = "ollama"
    barrier = threading.Barrier(2, timeout=2)
    def respond(messages, **kwargs):
        if messages[0]["content"].startswith("You are Checker."):
            return CHECK
        barrier.wait()
        return "Yo"
    a.c.complete.side_effect = respond
    st = a.run_task("@messenger hello || @social hello")
    assert st.done and st.summary.count("Draft only") == 2
    assert a.c.complete.call_count == 4 and not a.x.run.called
    a.ov.jobs.assert_any_call(["Messenger", "Social"])


def test_no_done_on_checker_failure(monkeypatch):
    a = harness(monkeypatch, [])
    a.c = model(review='{"verified":true}')
    st = a.run_task("@coder check my code")
    assert not st.done and "Checker" in st.summary and not a.x.run.called


def test_stop_ignores_late_results(monkeypatch):
    a = harness(monkeypatch, [])
    entered, release = threading.Event(), threading.Event()
    a.c.provider = "ollama"
    def respond(*args, **kwargs):
        entered.set()
        release.wait(2)
        return "late"
    a.c.complete.side_effect = respond
    t = threading.Thread(target=a.run_task, args=("@translate Hola",))
    t.start()
    try:
        assert entered.wait(2)
        a.x.stopped.set()
        t.join(.6)
        assert not t.is_alive() and a.suspended.cancel.is_set()
    finally:
        release.set()
    assert not a.suspended.results and a.c.complete.call_count == 1


def test_resume_skips_completed_jobs(monkeypatch):
    finished, pending = router.split("@search completed || @budget 20,-1")
    batch = router.Batch([finished, pending], results={finished: "saved"})
    client = model()
    batch.start(client, set())
    until = time.monotonic() + 2
    while batch.active and time.monotonic() < until:
        batch.poll()
        time.sleep(.005)
    assert not batch.errors and batch.results[finished] == "saved" and "19.00" in batch.results[pending]
    assert not client.complete.called


@pytest.mark.parametrize("key", MODES["web"].split())
def test_public_query_and_citations(monkeypatch, key):
    ddgs = Mock()
    ddgs.DDGS.return_value.text.return_value = [
        {"href": "https://one.test/a", "body": "A"}, {"href": "https://one.test/b", "body": "A"},
        {"href": "https://two.test/b", "body": "B"}]
    monkeypatch.setitem(sys.modules, "ddgs", ddgs)
    j = router.Job(key, "question")
    with pytest.raises(UnsafeInput, match="Ollama"):
        router.perform(j, Mock(provider="other"), router.Cancel(), True)
    assert not ddgs.DDGS.called
    answer = router.perform(j, model("From [1] vs [2]"), router.Cancel(), True)
    assert "https://two.test/b" in answer and "https://one.test/a" in answer
    with pytest.raises(UnsafeInput, match="citations"):
        router.perform(j, model("From [1] and [3]"), router.Cancel(), True)


@pytest.fixture
def export(monkeypatch, tmp_path):
    monkeypatch.setattr(local_tools.config, "home", lambda: tmp_path)
    def execute(text):
        result = router.perform(router.route(text), None, router.Cancel(), True)
        path = Path(result.split(" · ", 1)[1])
        assert path.is_file() and path.is_relative_to(tmp_path / "exports")
        return path
    return execute


def test_files_mail_calendar_and_music(tmp_path, export):
    eml = tmp_path / "a.eml"
    eml.write_text("Subject: Meeting\nFrom: Pat\n\nTest body")
    mail = router.route(f"read email {eml}")
    with pytest.raises(UnsafeInput, match="Approval"):
        router.perform(mail, None, router.Cancel())
    assert "Test body" in router.perform(mail, None, router.Cancel(), True)
    assert export(f"copy file {eml}").read_bytes() == eml.read_bytes()
    assert eml.name in router.perform(router.route(f"list files {tmp_path}"), None, router.Cancel(), True)
    event = export("@calendar 2027-03-01 11:30 | Review, team")
    assert r"SUMMARY:Review\, team" in event.read_text()
    (tmp_path / "song.mp3").touch()
    assert "song.mp3" in export(f"@music {tmp_path}").read_text(encoding="utf-8")
    assert "5.23" in router.perform(router.route("budget 10.23,-5"), None, router.Cancel())


def test_office_files(tmp_path, export):
    docx = pytest.importorskip("docx")
    pptx = pytest.importorskip("pptx")
    excel = pytest.importorskip("openpyxl")
    doc = docx.Document(export("@documents Q1 | Hello दोस्त"))
    assert doc.paragraphs[1].text == "Hello दोस्त"
    slides = pptx.Presentation(export("@slides Intro:Hello | Agenda:Plan"))
    assert slides.slides[1].shapes.title.text == "Agenda"
    csv = tmp_path / "data.csv"
    csv.write_text("a,b\n1,=2+2")
    sheet = excel.load_workbook(export(f"@sheets {csv}")).active
    assert sheet["B2"].data_type == "s" and sheet["B2"].value == "=2+2"


def test_image_export(tmp_path, export):
    from PIL import Image
    src = tmp_path / "test.png"
    Image.new("RGB", (12, 16)).save(src)
    with Image.open(export(f"resize image {src} | 14x20")) as data:
        assert data.size == (14, 20)
    assert export(f"@image grayscale | {src}") != src
    assert export(f"@image rotate | {src} | 90") != src


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_cut_merge_captions(tmp_path, export):
    import subprocess
    clip = tmp_path / "test.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:d=1", str(clip)], check=True)
    cut = export(f"@video cut | {clip} | 0 | 0.6")
    merge = export(f"@video merge | {clip} | {cut}")
    srt = tmp_path / "words.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:00,500\nTest\n")
    assert export(f"@video captions | {merge} | {srt}").stat().st_size
    with pytest.raises(UnsafeInput):
        export(f"@video generate | {clip}")


def test_voice_and_transcription_are_local(monkeypatch, tmp_path, export):
    voices = tmp_path / "voices"
    voices.mkdir()
    for suffix in (".onnx", ".onnx.json"):
        (voices / ("en_US-ryan-medium" + suffix)).touch()
    def write(text, f):
        f.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
        f.writeframes(b"\x00\x00" * 100)
    piper = Mock()
    piper.PiperVoice.load.return_value.synthesize_wav.side_effect = write
    monkeypatch.setitem(sys.modules, "piper_tts", piper)
    audio = export("@voice Hello")
    whisper = Mock()
    whisper.WhisperModel.return_value.transcribe.return_value = ([NS(start=0, text="Hello")], None)
    monkeypatch.setitem(sys.modules, "faster_whisper", whisper)
    assert "Hello" in export(f"@transcribe {audio}").read_text()
    assert whisper.WhisperModel.call_args.kwargs["local_files_only"]


def test_security_only_this_pc(monkeypatch):
    monkeypatch.setattr(local_tools, "command", Mock())
    with pytest.raises(UnsafeInput, match="this PC"):
        router.perform(router.route("@security other system"), None, router.Cancel(), True)
    assert not local_tools.command.called


def test_schedule_delivers_only_one_desktop_task_at_a_time(tmp_path, monkeypatch):
    from ultradive import schedule
    monkeypatch.setattr(schedule.config, "home", lambda: tmp_path)
    schedule.save([{"text": "Open Notepad", "next": 1}, {"text": "Open Chrome", "next": 1}])
    assert schedule.due(2, limit=1) == [{"text": "Open Notepad", "next": 1}]
    assert schedule.load() == [{"text": "Open Chrome", "next": 1}]


@pytest.mark.parametrize("text,key", [
    ("Bhai msg karo Sam ko", "messenger"), ("envía un mensaje a Pedro", "messenger"),
    ("أرسل رسالة", "messenger"), ("पोस्ट करो", "social"), ("message pannu", "messenger"),
    ("ابحث عن الدوحة", "search"), ("खोजो Mumbai", "search"), ("অনুবাদ hello", "translate"),
])
def test_mixed_language_routes(text, key):
    assert router.route(text).key == key


def test_incomplete_external_job_never_replays_on_resume(monkeypatch):
    a = harness(monkeypatch, [])
    a.suspended = router.Batch([router.Job("search", "query")])
    a.suspended.cancel.set()
    monkeypatch.setattr(router, "perform", Mock())
    a.inbox.put(("text", "/resume", time.monotonic()))
    assert not a.run_task().done and not router.perform.called


def test_explicit_video_generation_refused():
    with pytest.raises(UnsafeInput, match="editing only"):
        router.route("generate a video")
