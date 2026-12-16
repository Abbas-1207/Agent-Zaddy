"""Platform smoke test: real screen capture + mouse + keyboard on this OS.

Opens a Tk window with a text field and, through OpenDive's own capture and
Executor (not Tk), checks that:
  1. the screen capture shows the window (capture works, coordinates line up),
  2. clicking into the field and typing mixed text lands exactly,
  3. the select-all shortcut (cmd on macOS, ctrl elsewhere) + typing replaces it.

    python tests/smoke_platform.py        # exits 0 on success
Needs a desktop session (CI: xvfb on Linux; hosted Windows/macOS runners have one).
"""
import sys
import threading
import time
import tkinter as tk

from opendive import platform as plat
from opendive.actions import Executor
from opendive.capture import ScreenStream

# Tk on X11 can't render keysyms delivered on remapped keycodes (Chrome/GTK can: Unicode
# typing on Linux is verified in Chrome, see README), so Linux uses ASCII here.
TEXT = "Hello, World! 123 :/?" if plat.SYSTEM == "linux" else "Hello, Wörld! 123 :/? — ✓"
result = {}


def drive(root, entry):
    try:
        time.sleep(1.5)
        stream = ScreenStream(fps=4, max_side=100000).start()   # no downscale: model px == screen px
        frame = stream.fresh()
        # Where Tk says the field is, in screen points:
        ex_, ey_ = entry.winfo_rootx() + entry.winfo_width() // 2, entry.winfo_rooty() + entry.winfo_height() // 2
        mx, my = (ex_ - stream.offset[0]) / stream.scale, (ey_ - stream.offset[1]) / stream.scale
        px = frame.img.getpixel((int(mx), int(my)))
        result["capture"] = {"size": frame.img.size, "pixel_at_field": px, "screen": (stream.screen_w, stream.screen_h)}
        # the field is pure yellow: capture must show it where Tk says it is
        result["capture_ok"] = px[0] > 200 and px[1] > 200 and px[2] < 80

        ex = Executor(stream.to_screen, cursor_speed=3000)
        ex.click(mx, my)
        time.sleep(0.3)
        ex.type(TEXT)
        time.sleep(0.5)
        result["typed"] = entry.get()
        ex.hotkey(f"{plat.mod_key()}+a")
        ex.type("replaced")
        time.sleep(0.5)
        result["replaced"] = entry.get()
        ex.stop_listeners()
        stream.stop()
    except Exception as e:  # report, don't hang
        result["error"] = f"{type(e).__name__}: {e}"
    finally:
        root.after(0, root.destroy)


def main():
    root = tk.Tk()
    root.title("opendive smoke")
    root.geometry("520x160+120+120")
    root.attributes("-topmost", True)
    entry = tk.Entry(root, font=("Helvetica", 18), bg="#ffff00", fg="black", insertbackground="black")
    entry.pack(fill="x", padx=20, pady=50)
    root.bind_class("Entry", f"<{'Command' if plat.SYSTEM == 'macos' else 'Control'}-a>",
                    lambda e: (e.widget.select_range(0, "end"), e.widget.icursor("end"), "break")[-1])
    root.after(200, lambda: (root.lift(), root.focus_force()))
    threading.Thread(target=drive, args=(root, entry), daemon=True).start()
    root.after(30000, root.destroy)
    root.mainloop()

    print(f"platform: {plat.SYSTEM} ({plat.desktop_description()})")
    for k, v in result.items():
        print(f"  {k}: {v!r}")
    ok = result.get("capture_ok") and result.get("typed") == TEXT and result.get("replaced") == "replaced"
    print("SMOKE PASS" if ok else "SMOKE FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
