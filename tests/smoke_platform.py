"""Platform smoke test: real screen capture + mouse + keyboard on this OS.

A child process shows a Tk window with a yellow text field and keeps writing the
field's on-screen geometry and value to a JSON file. This process (main thread,
like the real CLI: macOS requires Tk and keyboard input on the main thread) uses
OpenSkydive's own capture and Executor to check that:
  1. the screen capture shows the field where the OS says it is,
  2. clicking into it and typing mixed text lands exactly,
  3. the select-all shortcut (cmd on macOS, ctrl elsewhere) + typing replaces it.

    python tests/smoke_platform.py        # exits 0 on success
Needs a desktop session (CI: xvfb on Linux; hosted Windows/macOS runners have one).
"""
import json
import os
import subprocess
import sys
import tempfile
import time

from openskydive import platform as plat
from openskydive.actions import Executor
from openskydive.capture import ScreenStream

for s in (sys.stdout, sys.stderr):           # Windows consoles default to cp1252
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

# Tk on X11 can't render keysyms delivered on remapped keycodes (Chrome/GTK can: Unicode
# typing on Linux is verified in Chrome, see README), so Linux uses ASCII here.
TEXT = "Hello, World! 123 :/?" if plat.SYSTEM == "linux" else "Hello, Wörld! 123 :/? — ✓"

APP = r'''
import json, os, sys, tkinter as tk
out, mod = sys.argv[1], sys.argv[2]
r = tk.Tk(); r.title("openskydive smoke"); r.geometry("520x160+120+120"); r.attributes("-topmost", True)
e = tk.Entry(r, font=("Helvetica", 18), bg="#ffff00", fg="black", insertbackground="black")
e.pack(fill="x", padx=20, pady=50)
r.bind_class("Entry", f"<{mod}-a>", lambda ev: (ev.widget.select_range(0, "end"), ev.widget.icursor("end"), "break")[-1])
def dump():
    with open(out + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"x": e.winfo_rootx(), "y": e.winfo_rooty(), "w": e.winfo_width(), "h": e.winfo_height(),
                   "value": e.get()}, f, ensure_ascii=False)
    os.replace(out + ".tmp", out)
    r.after(100, dump)
r.after(300, lambda: (r.lift(), r.focus_force()))
r.after(500, dump)
r.after(40000, r.destroy)
r.mainloop()
'''


def read_state(path, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            time.sleep(0.1)
    raise RuntimeError("smoke app did not start")


def main():
    state_file = os.path.join(tempfile.mkdtemp(), "state.json")
    mod = "Command" if plat.SYSTEM == "macos" else "Control"
    app = subprocess.Popen([sys.executable, "-c", APP, state_file, mod])
    result = {}
    try:
        read_state(state_file)
        time.sleep(1.0)
        st = read_state(state_file)
        stream = ScreenStream(fps=4, max_side=100000).start()   # no downscale: model px == logical px
        frame = stream.fresh()
        cx, cy = st["x"] + st["w"] // 2, st["y"] + st["h"] // 2
        mx, my = (cx - stream.offset[0]) / stream.scale, (cy - stream.offset[1]) / stream.scale
        px = frame.img.getpixel((int(mx), int(my)))
        result["capture"] = {"size": frame.img.size, "pixel_at_field": px, "screen": (stream.screen_w, stream.screen_h)}
        result["capture_ok"] = px[0] > 200 and px[1] > 200 and px[2] < 80

        ex = Executor(stream.to_screen, cursor_speed=3000)
        ex.click(mx, my)
        time.sleep(0.4)
        ex.type(TEXT)
        time.sleep(0.8)
        result["typed"] = read_state(state_file)["value"]
        ex.hotkey(f"{plat.mod_key()}+a")
        ex.type("replaced")
        time.sleep(0.8)
        result["replaced"] = read_state(state_file)["value"]
        if hasattr(ex.kb, "close"):
            ex.kb.close()
        stream.stop()
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
    finally:
        app.terminate()

    print(f"platform: {plat.SYSTEM} ({plat.desktop_description()})")
    for k, v in result.items():
        print(f"  {k}: {v!r}")
    ok = result.get("capture_ok") and result.get("typed") == TEXT and result.get("replaced") == "replaced"
    print("SMOKE PASS" if ok else "SMOKE FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
