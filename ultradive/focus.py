"""Windows keyboard destination checks. No window activation or clipboard access."""
from __future__ import annotations

import ctypes as ct
import re
import sys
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
    r"\b(?:open|launch|use|run|execute|type|enter|paste|write)\b.{0,48}?"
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
    if u.GetForegroundWindow() != hwnd.value:
        raise UnsafeInput("Focus changed during verification.")
    return Focus(hwnd.value, info.focus, pid.value, PureWindowsPath(path.value).stem.casefold(),
                 title.value, widget.value)


def check_target(f: Focus, goal: str, action: dict):
    """Trust the OS and user request, never the model's target label alone."""
    goal = goal.casefold()
    requested = {ALIASES.get(n, n) for n in APPS | ALIASES.keys()
                 if re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", goal)}
    declared = str(action.get("app", "")).casefold().strip().removesuffix(".exe")
    declared = ALIASES.get(declared, declared)
    if f.terminal:
        match = TERMINAL_REQUEST.search(goal)
        if declared and declared not in TERMINALS and declared != "terminal":
            raise UnsafeInput("Requested app is not a terminal.")
        if not match or re.search(r"\b(?:never|avoid|don't|do not|without)\b", goal[:match.end()]):
            raise UnsafeInput("Terminal input was not explicitly requested.")
        if requested and f.app not in TERMINALS:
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
    if len(text.value) >= len(text) - 1 or end.value > len(text.value):
        return None
    return text.value, start.value, end.value


def launch(app, goal, stopped):
    """Open only named, installed Windows apps without typing into Start or a shell."""
    import os
    import subprocess
    import time
    from pathlib import Path
    if sys.platform != "win32" or app not in ("notepad", "chrome") or not re.search(
            r"\b" + app + r"\b", goal, re.I):
        raise UnsafeInput("Only an explicitly requested Notepad or Chrome launch is available.")
    if app == "notepad":
        paths = [Path(os.environ["SystemRoot"]) / "System32" / "notepad.exe"]
    else:
        paths = [Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe"
                 for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if key in os.environ]
    exe = next((path for path in paths if path.is_file()), None)
    if not exe:
        raise UnsafeInput(f"Cannot find {app} in its standard Windows install location.")
    if stopped.is_set():
        raise UnsafeInput("Stopped before launch.")
    try:
        subprocess.Popen([str(exe)])
    except OSError as exc:
        raise UnsafeInput(f"Cannot launch {app}: {exc}") from exc
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and not stopped.wait(0.05):
        try:
            dest = foreground()
            if dest and dest.app == app and (app != "notepad" or "edit" in dest.widget.lower()):
                return f"Opened {app} and verified focus"
        except UnsafeInput:
            continue  # a splash screen may not have a focus control yet
    raise UnsafeInput(f"Launch attempted. Did not verify focus in {app}.")
