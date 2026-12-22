"""Windows keyboard destination checks. No window activation or clipboard access."""
from __future__ import annotations

import ctypes as ct
import re
import sys
import time
import os
import subprocess
from dataclasses import dataclass
from pathlib import PureWindowsPath


class UnsafeInput(Exception):
    """The task must stop before the next input event."""


@dataclass(frozen=True)
class Focus:
    hwnd: int
    control: int
    pid: int
    app: str
    title: str
    widget: str = ""

    @property
    def identity(self):
        return self.hwnd, self.control, self.pid, self.app

    @property
    def terminal(self):
        return self.app in TERMINALS or self.widget.lower() in {
            "consolewindowclass", "cascadia_hosting_window_class", "pseudoconsolewindow"
        } or bool(re.search(r"\b(powershell|command prompt|cmd\.exe|terminal|pwsh)\b", self.title, re.I))


TERMINALS = {"powershell", "powershell_ise", "pwsh", "cmd", "windowsterminal",
             "windowsterminalpreview", "conhost", "openconsole", "wezterm-gui",
             "mintty", "alacritty", "wsl", "wt", "hyper", "bash"}
ALIASES = {"google chrome": "chrome", "microsoft edge": "msedge", "edge": "msedge",
           "one note": "onenote", "word": "winword", "windows terminal": "windowsterminal",
           "file explorer": "explorer", "start menu": "startmenuexperiencehost"}
APPS = {"notepad", "onenote", "chrome", "msedge", "firefox", "brave", "wordpad",
        "winword", "excel", "outlook", "code", "explorer"}
LAUNCHERS = {"startmenuexperiencehost", "searchhost", "searchapp", "searchui"}
TERMINAL_REQUEST = re.compile(
    r"^(?:(?:please|can you|could you|hey zaddy|zaddy|bro|bhai)[, ]+)*(?:(?:open|launch|use|run|execute)\s+(?:a |the )?|"
    r"(?:type|enter|paste|write|run|execute)\b.{0,64}?\s(?:in|into|using|on)\s+(?:a |the )?)"
    r"\b(?:powershell|pwsh|cmd|command prompt|terminal|bash)\b", re.I)


def foreground() -> Focus | None:
    if sys.platform != "win32":
        return None
    from ctypes import wintypes as w

    class Info(ct.Structure):
        _fields_ = [("size", w.DWORD), ("flags", w.DWORD)] + [
            (n, w.HWND) for n in ("active", "focus", "capture", "menu", "move", "caret")
        ] + [("rect", w.RECT)]

    u, k = ct.windll.user32, ct.windll.kernel32
    u.GetForegroundWindow.restype = w.HWND
    k.OpenProcess.restype = w.HANDLE
    hwnd = w.HWND(u.GetForegroundWindow())
    pid = w.DWORD()
    tid = u.GetWindowThreadProcessId(hwnd, ct.byref(pid))
    info = Info(ct.sizeof(Info))
    if not tid or not u.GetGUIThreadInfo(tid, ct.byref(info)) or not info.focus or info.active != hwnd.value:
        raise UnsafeInput("Cannot identify the focused Windows control.")
    process = w.HANDLE(k.OpenProcess(0x1000, False, pid))
    if not process.value:
        raise UnsafeInput("Cannot verify the foreground process.")
    try:
        size = w.DWORD(32768)
        path = ct.create_unicode_buffer(size.value)
        if not k.QueryFullProcessImageNameW(process, 0, path, ct.byref(size)):
            raise UnsafeInput("Cannot read the foreground app name.")
    finally:
        k.CloseHandle(process)
    title, widget = ct.create_unicode_buffer(512), ct.create_unicode_buffer(128)
    u.GetWindowTextW(hwnd, title, len(title))
    u.GetClassNameW(w.HWND(info.focus), widget, len(widget))
    control_pid = w.DWORD()
    if not u.GetWindowThreadProcessId(w.HWND(info.focus), ct.byref(control_pid)) or control_pid.value != pid.value:
        raise UnsafeInput("Cannot verify the focused control belongs to the foreground process.")
    if u.GetForegroundWindow() != hwnd.value:
        raise UnsafeInput("Focus changed during verification.")
    app = PureWindowsPath(path.value).stem.casefold()
    if app == "notepad":
        # A Find or Save dialog may have an Edit control owned by the same process.
        top_class = ct.create_unicode_buffer(128)
        u.GetClassNameW(hwnd, top_class, len(top_class))
        if top_class.value.casefold() == "#32770":
            raise UnsafeInput("A Notepad dialog has focus. Return to the editor.")
    return Focus(hwnd.value, info.focus, pid.value, app, title.value, widget.value)


def check_target(f: Focus, goal: str, action: dict):
    """Trust the OS and user request, never the model's target label alone."""
    goal = goal.casefold()
    requested = {ALIASES.get(n, n) for n in APPS | ALIASES.keys()
                 if re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", goal)}
    launch = launch_request(goal)
    if launch:
        requested.add(launch)
    declared = str(action.get("app", "")).casefold().strip().removesuffix(".exe")
    declared = ALIASES.get(declared, declared)
    if f.terminal:
        command = re.sub(r""""[^"]*"|“[^”]*”|'[^']*'""", "literal", goal.strip())
        match = TERMINAL_REQUEST.match(command)
        if declared and declared not in TERMINALS and declared != "terminal":
            raise UnsafeInput("Requested app is not a terminal.")
        if requested or not match or re.search(r"\b(?:never|avoid|don't|do not|without|not)\b", command[:match.end()]):
            raise UnsafeInput("Terminal input was not explicitly requested.")
        if f.app not in TERMINALS:
            raise UnsafeInput("Cannot distinguish a terminal from the requested editor.")
        return
    if f.app in LAUNCHERS:
        name = str(action.get("text", "")).strip().casefold().removesuffix(".exe")
        if name and (ALIASES.get(name, name) in requested or name in TERMINALS and TERMINAL_REQUEST.search(goal)) and "\n" not in action["text"]:
            return
        raise UnsafeInput("Start search may only receive a requested app name.")
    if not requested and declared and re.search(r"\b" + re.escape(declared) + r"\b", goal):
        requested.add(declared)
    if f.app not in requested or (declared and f.app != declared) or (len(requested) > 1 and not declared):
        raise UnsafeInput(f"Wrong or ambiguous destination ({f.app}). Name the target app explicitly.")
    if f.app == "notepad" and "edit" not in f.widget.lower():
        raise UnsafeInput("The Notepad editor does not have keyboard focus.")


def unchanged(expected: Focus | None):
    if expected:
        current = foreground()
        if not current or current.identity != expected.identity:
            raise UnsafeInput("Keyboard focus changed. Input stopped.")


def editor_state(f: Focus | None):
    """Exact text and selection for native Notepad edits. Never read other controls."""
    if not f or f.app != "notepad" or "edit" not in f.widget.lower():
        return None
    from ctypes import wintypes as w
    send = ct.windll.user32.SendMessageTimeoutW
    result = ct.c_size_t()
    text = ct.create_unicode_buffer(65536)
    start, end = w.DWORD(), w.DWORD()
    for msg, a, b in [(0x000D, len(text), text), (0x00B0, ct.byref(start), ct.byref(end))]:
        if not send(w.HWND(f.control), msg, a, b, 2, 100, ct.byref(result)):
            return None
    # Windows edit offsets count UTF-16 code units, Python strings count code points.
    value = text.value
    if len(value) >= len(text) - 1:
        return None
    raw = value.encode("utf-16-le")
    if start.value > end.value or end.value * 2 > len(raw):
        return None
    try:
        return (value, len(raw[:2 * start.value].decode("utf-16-le")),
                len(raw[:2 * end.value].decode("utf-16-le")))
    except UnicodeError:
        return None


# Executable names and arguments never come from model output.
PROGRAMS = ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
OFFICE = "Microsoft Office/root/Office16/"
PROGRAM_PATHS = {
    "notepad": (("SystemRoot",), "System32/notepad.exe"),
    "chrome": (PROGRAMS, "Google/Chrome/Application/chrome.exe"),
    "msedge": (PROGRAMS, "Microsoft/Edge/Application/msedge.exe"),
    "firefox": (PROGRAMS, "Mozilla Firefox/firefox.exe"),
    "brave": (PROGRAMS, "BraveSoftware/Brave-Browser/Application/brave.exe"),
    "winword": (PROGRAMS[:2], OFFICE + "WINWORD.EXE"),
    "excel": (PROGRAMS[:2], OFFICE + "EXCEL.EXE"),
    "onenote": (PROGRAMS[:2], OFFICE + "ONENOTE.EXE"),
    "mspaint": (("SystemRoot",), "System32/mspaint.exe"),
    "explorer": (("SystemRoot",), "explorer.exe"),
}
ALIASES.update({"paint": "mspaint", "microsoft word": "winword", "microsoft excel": "excel",
                "one note": "onenote", "windows notepad": "notepad", "google chrome": "chrome"})
APPS.update(PROGRAM_PATHS)
_NAMES = "|".join(map(re.escape, sorted(PROGRAM_PATHS.keys() | ALIASES.keys(), key=len, reverse=True)))
_OPEN = r"(?:open|launch|start|kholo|khol|abre|abrir|ouvrir|öffne|apri|افتح|खोलो|திற|打开)"
_PREFIX = r"^(?:(?:please|can you|could you|hey zaddy|zaddy|bro|bhai|yaar|mach[aã]n|por favor)[, ]+)*"
_REQUEST = re.compile(_PREFIX + rf"(?:{_OPEN}\s*(?:the )?(?P<pre>{_NAMES})|"
                      rf"(?P<post>{_NAMES})\s+(?:open (?:pannu|karo)|kholo|khol|खोलो|திற))(?:\.exe)?(?=$|[\s,.:!?])", re.I)


def windows():
    return sys.platform == "win32"


def launch_request(goal):
    """Only a leading user command can select a process, never quoted text or a screen label."""
    m = _REQUEST.match(goal.strip())
    if not m:
        return None
    name = (m["pre"] or m["post"]).casefold()
    app = ALIASES.get(name, name)
    return app if app in PROGRAM_PATHS else None


def launch_only(goal):
    match = _REQUEST.match(goal.strip())
    return bool(match and not goal.strip()[match.end():].strip(" .!?"))


def ready(dest, app):
    return bool(dest and dest.app == app and dest.hwnd and dest.pid and dest.control
                and not dest.terminal and (app != "notepad" or "edit" in dest.widget.lower()))


def start_verified(app, goal, stopped, timeout=10):
    from pathlib import Path
    if not windows() or app not in PROGRAM_PATHS or launch_request(goal) != app:
        raise UnsafeInput(f"Explicitly request a supported Windows app before launching {app}.")
    roots, relative = PROGRAM_PATHS[app]
    paths = [Path(os.environ[key]) / relative for key in roots if os.environ.get(key)]
    exe = next((path for path in paths if path.is_absolute() and path.is_file()), None)
    if not exe:
        raise UnsafeInput(f"Cannot find {app} in its standard Windows locations ({relative}). No input sent.")
    if stopped.is_set():
        raise UnsafeInput("Stopped before launch.")
    try:
        subprocess.Popen([str(exe)], shell=False)
    except OSError as exc:
        raise UnsafeInput(f"Windows could not launch {app}: {exc}. No input sent.") from exc
    deadline = time.monotonic() + timeout
    last = "no focused control"
    while time.monotonic() < deadline and not stopped.wait(0.05):
        try:
            dest = foreground()
            if ready(dest, app):
                return dest
            if dest:
                last = f"{dest.app} ({dest.widget or 'no suitable control'})"
        except UnsafeInput as exc:
            last = str(exc)
    if stopped.is_set():
        raise UnsafeInput(f"Stopped while opening {app}. No input sent.")
    raise UnsafeInput(f"Opened {app} but could not verify focus within {timeout:g}s. "
                      f"Last focus: {last}. No input sent. Focus the intended editor and resume.")


def launch(app, goal, stopped):
    dest = start_verified(app, goal, stopped)
    return f"Opened {dest.app} and verified focus"
