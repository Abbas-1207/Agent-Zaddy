"""Non-executable capability handlers. Inputs are selected explicitly, outputs are always new."""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
from decimal import Decimal, InvalidOperation
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import urlsplit
import shutil
import subprocess
import uuid

from . import config
from .focus import UnsafeInput


def selected(value, directory=False):
    name = value.strip().strip('"')
    if not name or name.startswith(("\\\\", "//")):
        raise UnsafeInput("Specify a local file or directory.")
    path = Path(name).expanduser().resolve(strict=True)
    if not str(path).startswith(("\\\\", "//")) and (path.is_dir() if directory else path.is_file()):
        return path
    raise UnsafeInput("Unexpected input type.")


def search(query, cancel):
    from ddgs import DDGS
    cancel.check()
    rows, seen = [], set()
    for hit in DDGS(timeout=12).text(query, max_results=10, safesearch="moderate"):
        cancel.check()
        url = hit.get("href", "")
        host = (urlsplit(url).hostname or "").removeprefix("www.")
        if not url.startswith(("https://", "http://")) or not host or host in seen or not hit.get("body"):
            continue
        seen.add(host)
        rows.append({"title": hit.get("title", "")[:180], "excerpt": hit.get("body", "")[:600], "url": url})
    if len(rows) < 2:
        raise UnsafeInput("Insufficient public results to compare. No answer generated.")
    return rows


def command(args, cancel, timeout=120):
    """No command shell. Kill the child promptly when the owning batch stops."""
    import time
    cancel.check()
    end = time.monotonic() + timeout
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        try:
            while True:
                cancel.check()
                if time.monotonic() >= end:
                    raise UnsafeInput("Local tool timed out.")
                try:
                    stdout, stderr = proc.communicate(timeout=.05)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
        if proc.returncode:
            raise UnsafeInput(stderr.decode(errors="replace")[-380:] or "Local tool failed.")
        return stdout.decode(errors="replace").strip()


def security(body, cancel):
    if body.casefold() not in {"status", "security status", "defensive security status", "my pc"}:
        raise UnsafeInput("Only @security status on this PC is supported.")
    if os.name != "nt":
        raise UnsafeInput("Local Defender status requires Windows.")
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    fixed = ("$ErrorActionPreference='Stop'; $d=Get-MpComputerStatus; "
             "@{Defender=$d.AntivirusEnabled;Realtime=$d.RealTimeProtectionEnabled;"
             "Firewall=@(Get-NetFirewallProfile | Select-Object Name,Enabled)} | ConvertTo-Json -Depth 4")
    report = json.loads(command([str(ps), "-NoProfile", "-NonInteractive", "-Command", fixed], cancel, 15))
    if not report.get("Firewall") or not isinstance(report.get("Realtime"), bool):
        raise UnsafeInput("Could not verify Windows protection status.")
    return "This PC · " + json.dumps(report, ensure_ascii=False)


def video(fields, out, cancel):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise UnsafeInput("Install FFmpeg with ffprobe and add both to PATH.")
    op = fields[0].casefold()
    base = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
    def media(value):
        path = selected(value)
        if path.suffix.lower() not in {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}:
            raise UnsafeInput("Choose an existing local video clip.")
        return str(path)
    def streams(path):
        raw = command(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                       "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(path)], cancel)
        obj = json.loads(raw)
        kinds = {s["codec_type"] for s in obj["streams"]}
        if "video" not in kinds:
            raise UnsafeInput("No video stream.")
        return kinds, float(obj["format"]["duration"])
    def source(path):
        return ["-protocol_whitelist", "file", "-i", path]
    if op == "cut" and len(fields) == 4:
        path = media(fields[1])
        start, end = map(float, fields[2:])
        if not 0 <= start < end <= streams(path)[1] + .05:
            raise UnsafeInput("Use valid start and end times in seconds.")
        duration = end - start
        args = source(path) + ["-ss", str(start), "-t", str(duration), "-c:v", "libx264", "-c:a", "aac"]
    elif op == "merge" and 3 <= len(fields) <= 9:
        clips = [media(v) for v in fields[1:]]
        info = [streams(v) for v in clips]
        audio = {"audio" in types for types, _ in info}
        if len(audio) != 1:
            raise UnsafeInput("Use clips with matching audio tracks.")
        has_audio = int(True in audio)
        duration = sum(length for _, length in info)
        channels = "".join(f"[{i}:v:0]" + (f"[{i}:a:0]" if has_audio else "") for i in range(len(clips)))
        graph = channels + f"concat=n={len(clips)}:v=1:a={has_audio}[v]" + ("[a]" if has_audio else "")
        args = [x for clip in clips for x in source(clip)] + ["-filter_complex", graph, "-map", "[v]"]
        if has_audio:
            args += ["-map", "[a]"]
        args += ["-c:v", "libx264", "-c:a", "aac"]
    elif op == "captions" and len(fields) == 3:
        path, sub = media(fields[1]), selected(fields[2])
        if sub.suffix.lower() != ".srt":
            raise UnsafeInput("Choose an SRT caption file.")
        duration = streams(path)[1]
        args = source(path) + source(str(sub)) + ["-map", "0:v:0", "-map", "0:a?", "-map", "1:0",
                                                 "-c", "copy", "-c:s", "mov_text"]
    else:
        raise UnsafeInput("Use cut | clip | start | end, merge | clip | clip, or captions | clip | file.srt.")
    command(base + args + [str(out)], cancel, 1800)
    kinds, length = streams(out)
    if length <= 0 or abs(length-duration) > .5 or (op == "captions" and "subtitle" not in kinds):
        raise UnsafeInput("Video duration or subtitle verification failed.")


def run(key, body, cancel):
    cancel.check()
    fields = [v.strip() for v in body.split("|")]
    if key == "security":
        return security(body, cancel)
    if key == "budget":
        try:
            values = [Decimal(n.strip()) for n in body.split(",")]
        except InvalidOperation as exc:
            raise UnsafeInput("Use comma-separated amounts, e.g. @budget 100,-30.") from exc
        if not values or any(not v.is_finite() or abs(v) > 10**16 or v.as_tuple().exponent < -4 for v in values):
            raise UnsafeInput("Use signed decimal amounts in a single currency.")
        return f"Net {sum(values):,.2f} · {len(values)} entries"
    if key == "email":
        path = selected(body[5:])
        if path.suffix.lower() != ".eml" or path.stat().st_size > 10_000_000:
            raise UnsafeInput("Select an .eml file under 10 MB.")
        m = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        plain = m.get_body(preferencelist=("plain",))
        if plain is None:
            raise UnsafeInput("No plain text body. HTML and attachments are disabled.")
        return f"From {m['from']}\nSubject {m['subject']}\n{plain.get_content()[:8000]}"
    if key in ("files", "calendar", "image", "video", "documents") and (len(fields) < 2 or not all(fields)):
        raise UnsafeInput(f"Missing input for @{key}. Separate fields with |.")
    if key in ("files", "image"):
        fields[0] = fields[0].casefold()
    if key in ("files", "calendar") and len(fields) != 2:
        raise UnsafeInput(f"Use two fields separated by | for @{key}.")
    if key == "image" and len(fields) != (2 if fields[0] == "grayscale" else 3):
        raise UnsafeInput("Use grayscale | path, resize | path | WxH or rotate | path | degrees.")
    if key == "files" and fields[0] == "list":
        return "\n".join(sorted(p.name for p in selected(fields[1], True).iterdir())[:200]) or "Empty folder"
    extensions = dict(calendar="ics", documents="docx", sheets="xlsx", slides="pptx", image="png",
                      video="mp4", music="m3u8", files="txt", transcribe="txt", voice="wav")
    destination = config.home() / "exports" / uuid.uuid4().hex
    folder = destination.with_name(".pending-" + destination.name)
    folder.mkdir(parents=True, exist_ok=False)
    out = folder / (key + "." + extensions[key])
    if key == "calendar":
        start = dt.datetime.fromisoformat(fields[0])
        if start.tzinfo:
            raise UnsafeInput("Use local time, for example 2026-10-15 14:00 | Team meeting.")
        title = " ".join(fields[1].split()).replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")
        now = dt.datetime.now(dt.timezone.utc)
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AGENT ZADDY//EN", "BEGIN:VEVENT",
                 f"UID:{folder.name}@agent-zaddy.local", f"DTSTAMP:{now:%Y%m%dT%H%M%SZ}",
                 f"DTSTART:{start:%Y%m%dT%H%M%S}", f"SUMMARY:{title}", "END:VEVENT", "END:VCALENDAR"]
        out.write_bytes(("\r\n".join(lines) + "\r\n").encode())
        if f"SUMMARY:{title}" not in out.read_text(encoding="utf-8") or not title:
            raise UnsafeInput("Invalid calendar event.")
    elif key == "documents":
        from docx import Document
        doc = Document()
        doc.add_heading(fields[0], 0)
        for section in fields[1:]:
            doc.add_paragraph(section)
        doc.save(out)
        if [p.text for p in Document(out).paragraphs] != fields:
            raise UnsafeInput("Report verification failed.")
    elif key == "sheets":
        from openpyxl import Workbook, load_workbook
        src = selected(body)
        if src.suffix.lower() != ".csv" or src.stat().st_size > 8_000_000:
            raise UnsafeInput("Choose a CSV under 8 MB.")
        book = Workbook()
        sheet = book.active
        sheet.freeze_panes = "A2"
        with src.open(encoding="utf-8-sig", newline="") as f:
            for n, row in enumerate(csv.reader(f), 1):
                cancel.check()
                for i, value in enumerate(row, 1):
                    if len(value) > 32767:
                        raise UnsafeInput("Cell exceeds Excel's text limit.")
                    cell = sheet.cell(n, i, value)
                    cell.data_type = "s"
        book.save(out)
        check = load_workbook(out, read_only=True)
        try:
            if check.active.max_row != sheet.max_row:
                raise UnsafeInput("Row count verification failed.")
        finally:
            check.close()
    elif key == "slides":
        from pptx import Presentation
        doc = Presentation()
        for slide in fields:
            title, _, content = slide.partition(":")
            page = doc.slides.add_slide(doc.slide_layouts[1])
            page.shapes.title.text = title.strip()
            page.placeholders[1].text = content.strip()
        doc.save(out)
        if len(Presentation(out).slides) != len(fields):
            raise UnsafeInput("Slide count verification failed.")
    elif key == "image":
        from PIL import Image, ImageOps
        with Image.open(selected(fields[1])) as src:
            image = ImageOps.exif_transpose(src).convert("RGBA")
            if fields[0] == "resize":
                w, h = map(int, fields[2].lower().split("x"))
                if not 1 <= w <= 8192 or not 1 <= h <= 8192:
                    raise UnsafeInput("Choose dimensions from 1 to 8192.")
                image = image.resize((w, h), Image.Resampling.LANCZOS)
            elif fields[0] == "rotate":
                image = image.rotate(float(fields[2]), expand=True)
            elif fields[0] == "grayscale":
                image = ImageOps.grayscale(image)
            else:
                raise UnsafeInput("Choose resize, rotate or grayscale.")
            image.save(out)
            with Image.open(out) as check:
                if check.size != image.size:
                    raise UnsafeInput("Image size verification failed.")
                check.verify()
    elif key == "video":
        video(fields, out, cancel)
    elif key == "music":
        tracks = [str(p) for p in sorted(selected(body, True).iterdir())
                  if p.is_file() and p.suffix.lower() in {".mp3", ".flac", ".wav", ".m4a", ".ogg"}]
        if not tracks:
            raise UnsafeInput("No supported tracks found.")
        out.write_text("#EXTM3U\n" + "\n".join(tracks), encoding="utf-8")
    elif key == "files":
        if fields[0] != "copy":
            raise UnsafeInput("Use list | folder or copy | file.")
        src = selected(fields[1])
        out = folder / src.name
        with src.open("rb") as source, out.open("xb") as dest:
            while block := source.read(1024 * 1024):
                cancel.check()
                dest.write(block)
        if out.stat().st_size != src.stat().st_size:
            raise UnsafeInput("Copy size mismatch.")
    elif key == "transcribe":
        from faster_whisper import WhisperModel
        segments, _ = WhisperModel("base", device="cpu", compute_type="int8", local_files_only=True).transcribe(
            str(selected(body)))
        with out.open("x", encoding="utf-8") as f:
            for part in segments:
                cancel.check()
                f.write(f"[{part.start:.1f}] {part.text.strip()}\n")
    elif key == "voice":
        import wave
        try:
            from piper_tts import PiperVoice
        except ImportError:
            from piper import PiperVoice
        path = config.home() / "voices/en_US-ryan-medium.onnx"
        if not path.exists() or not path.with_suffix(".onnx.json").exists():
            raise UnsafeInput("Install the local Ryan voice first using Talk back.")
        voice = PiperVoice.load(str(path))
        with wave.open(str(out), "wb") as f:
            voice.synthesize_wav(body, f)
        with wave.open(str(out)) as f:
            if not f.getnframes():
                raise UnsafeInput("Empty voice output.")
    cancel.check()
    if not out.is_file() or not out.stat().st_size:
        raise UnsafeInput("No usable output was created.")
    cancel.check()
    folder.rename(destination)
    return f"Verified export · {destination / out.name}"
