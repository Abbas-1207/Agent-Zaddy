"""Run inside xvfb-run only. Exercise the actual cross-process Qt input regions."""
import os
import sys
import threading
import time
from pathlib import Path

if __name__ == "__main__":
    if not os.environ.get("ZADDY_ISOLATED_X11") or sys.platform != "linux":
        sys.exit("Run in an isolated Xvfb display with ZADDY_ISOLATED_X11=1.")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import tkinter as tk
    from ultradive import guard
    from ultradive.actions import Executor
    from ultradive.overlay import Overlay

    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry(f"{root.winfo_screenwidth()}x250+0+0")
    clicks = []
    root.bind("<Button-1>", lambda e: clicks.append(e.x))
    root.update()
    ex = Executor(lambda x, y: (x, y))
    ov = Overlay(True)

    def wait_for(test, timeout=10):
        deadline = time.monotonic() + timeout
        while not test():
            assert time.monotonic() < deadline, "No response from Qt island"
            time.sleep(.03)

    def answer(i):
        wait_for(lambda: len(ov.option_rects) == 2)
        time.sleep(.4)
        x, y, w, h = ov.option_rects[i]
        ex.click(x + w // 2, y + h // 2)

    try:
        assert ov.kind == "qt"
        for index in [1, 0]:
            ov.state("ready")
            wait_for(lambda: ov.geom and ov.geom[2] < 200 and not ov.option_rects)
            before = len(clicks)
            x, y, w, h = ov.geom
            ex.click(x + w // 2, y + h // 2)
            time.sleep(.1)
            root.update()
            assert len(clicks) == before + 1, "Idle island blocked input"
            t = threading.Thread(target=answer, args=(index,), daemon=True)
            t.start()
            assert guard.confirm(ex, ov, "Simulation only", 8) is bool(index)
            t.join()
            root.update()
            assert len(clicks) == before + 1, "Active button click leaked through"
        assert not guard.confirm(ex, ov, "No answer", .7)
        print("PASS · idle click-through, explicit allow, explicit deny and timeout")
    finally:
        ov.close()
        root.destroy()
