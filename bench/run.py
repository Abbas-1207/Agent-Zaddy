"""Mini OSWorld-style benchmark on a sandbox display: dive vs classic.

Each task launches a small Tk app on the sandbox display, gives the agent an
instruction, and checks the app's state file afterwards. Reports success,
wall-clock time, model calls and first-action latency per (mode, task).
This mirrors how OpenAI compared Skydive with its own existing computer use
(similar accuracy, ~2 min vs ~11 min per task on OSWorld 2.1).

    Xephyr :7 -screen 1024x700 -ac -br &
    OPENROUTER_API_KEY=... python bench/run.py --display :7 --model google/gemma-4-31b-it:free

Free OpenRouter models are rate-limited (roughly 20 requests/min and a small
daily cap without credits), so the default run is small; use --tasks and
--modes to trim further.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PRELUDE = """
import json, sys, tkinter as tk
OUT = sys.argv[1]
def save(d): open(OUT, "w").write(json.dumps(d))
r = tk.Tk(); r.geometry("760x520+40+40"); r.title("{title}")
# The sandbox has no window manager, so titles are invisible: show status in the window,
# and make ctrl+a select all like modern toolkits (Tk's default jumps to line start).
status = tk.Label(r, text="", font=("Sans", 13, "bold"), fg="#0a7d32"); status.place(x=560, y=470)
def done(msg): status.config(text=msg); r.title(msg)
r.bind_class("Entry", "<Control-a>", lambda e: (e.widget.select_range(0, "end"), e.widget.icursor("end"), "break")[-1])
r.bind_class("Spinbox", "<Control-a>", lambda e: (e.widget.selection("range", 0, "end"), e.widget.icursor("end"), "break")[-1])
r.bind_class("Text", "<Control-a>", lambda e: (e.widget.tag_add("sel", "1.0", "end"), "break")[-1])
"""

TASKS = {
    "note": dict(
        title="Notes",
        instruction="In the Notes window, write exactly: Meeting moved to 3pm  and then press the Send button.",
        app="""
t = tk.Text(r, font=("Sans", 13)); t.place(x=20, y=20, width=720, height=360)
tk.Button(r, text="Send", font=("Sans", 13), command=lambda: (save({"text": t.get("1.0", "end-1c")}), done("Sent ✓"))).place(x=330, y=410, width=100, height=44)
""",
        check=lambda d: d.get("text", "").strip() == "Meeting moved to 3pm"),
    "form": dict(
        title="Sign up",
        instruction="Fill in the Sign up form: name Ada Lovelace, email ada@example.org, tick 'Subscribe to newsletter', choose plan Pro, then click Submit.",
        app="""
fields = {}
for i, lab in enumerate(["Name", "Email"]):
    tk.Label(r, text=lab, font=("Sans", 13)).place(x=40, y=40 + i*60)
    e = tk.Entry(r, font=("Sans", 13)); e.place(x=160, y=40 + i*60, width=400, height=32); fields[lab] = e
sub = tk.IntVar(); tk.Checkbutton(r, text="Subscribe to newsletter", variable=sub, font=("Sans", 13)).place(x=160, y=170)
plan = tk.StringVar(value="Free")
for i, p in enumerate(["Free", "Plus", "Pro"]):
    tk.Radiobutton(r, text=p, value=p, variable=plan, font=("Sans", 13)).place(x=160 + i*110, y=230)
tk.Button(r, text="Submit", font=("Sans", 13), command=lambda: (save({"name": fields["Name"].get(), "email": fields["Email"].get(), "sub": sub.get(), "plan": plan.get()}), done("Submitted ✓"))).place(x=160, y=300, width=120, height=44)
""",
        check=lambda d: d.get("name", "").strip() == "Ada Lovelace" and d.get("email", "").strip() == "ada@example.org"
        and d.get("sub") == 1 and d.get("plan") == "Pro"),
    "grid": dict(
        title="Buttons",
        instruction="In the Buttons window, click the buttons labelled seven, then two, then nine, in that order.",
        app="""
import random
names = ["zero","one","two","three","four","five","six","seven","eight","nine","ten","eleven"]
random.Random({seed}).shuffle(names)
clicked = []
for i, n in enumerate(names):
    tk.Button(r, text=n, font=("Sans", 12), command=lambda n=n: (clicked.append(n), save({"clicked": clicked}))).place(x=40 + (i % 4)*175, y=40 + (i // 4)*120, width=150, height=80)
""",
        check=lambda d: d.get("clicked") == ["seven", "two", "nine"]),
    "list": dict(
        title="Travel",
        instruction="In the Travel window, scroll the city list to find Reykjavik, select it, set the number of nights to 4, and press Book.",
        app="""
cities = ["Amsterdam","Athens","Bangkok","Barcelona","Berlin","Bogota","Boston","Cairo","Chicago","Delhi","Dubai","Dublin","Hanoi","Helsinki","Istanbul","Jakarta","Kyoto","Lagos","Lima","Lisbon","London","Madrid","Manila","Mexico City","Montreal","Mumbai","Nairobi","Oslo","Paris","Prague","Quito","Reykjavik","Rome","Seoul","Sydney","Tokyo","Vienna","Warsaw","Zurich"]
lb = tk.Listbox(r, font=("Sans", 13), exportselection=False); lb.place(x=40, y=40, width=300, height=300)
for c in cities: lb.insert("end", c)
tk.Label(r, text="Nights", font=("Sans", 13)).place(x=400, y=40)
sp = tk.Spinbox(r, from_=1, to=14, font=("Sans", 13)); sp.place(x=480, y=40, width=80, height=32)
tk.Button(r, text="Book", font=("Sans", 13), command=lambda: (save({"city": lb.get(lb.curselection()[0]) if lb.curselection() else None, "nights": sp.get()}), done("Booked ✓"))).place(x=400, y=120, width=120, height=44)
""",
        check=lambda d: d.get("city") == "Reykjavik" and str(d.get("nights")) == "4"),
}


WEB = Path(__file__).parent / "web"

# Browser tasks: Playwright launches headed Chrome on the sandbox display and reads the
# result from localStorage afterwards. The agent never uses Playwright: it drives the
# browser through the screen, mouse and keyboard, exactly like the desktop tasks.
BROWSER_TASKS = {
    "shop": dict(page="shop.html", key="cart",
                 instruction="In the browser, search the shop for mugs, open the Blue Mug, set its quantity to 2 and add it to the cart.",
                 check=lambda v: v == [{"name": "Blue Mug", "qty": 2}]),
    "wiki": dict(page="start.html", key="answer",
                 instruction="In the browser, answer the quiz: find the release code on the Changelog page, then go back and submit it as the answer.",
                 check=lambda v: v == "ZEPHYR-4471"),
    "booking": dict(page="booking.html", key="booking",
                    instruction="In the browser, book a flight from Oslo to Lisbon for 2 passengers in Business class with a window seat.",
                    check=lambda v: bool(v) and v["from"].strip().lower() == "oslo" and v["to"].strip().lower() == "lisbon"
                    and v["pax"] == "2" and v["cls"] == "Business" and v["win"] is True),
    "kanban": dict(page="kanban.html", key="board",
                   instruction="On the sprint board in the browser, drag the card 'Write tests' into the Done column.",
                   check=lambda v: bool(v) and "Write tests" in dict(v)["done"]),
}


def _latest_release(repo: str) -> str:
    import httpx
    return httpx.get(f"https://api.github.com/repos/{repo}/releases/latest", timeout=15).json()["tag_name"].lstrip("v")


def _url_has(*parts):
    return lambda s: any(all(p in u for p in parts) for u in s["urls"])


# Real websites, read-only (no sign-in, nothing submitted). Start from a blank tab.
# Checked from the final URLs the browser holds, or against public ground truth.
REAL_TASKS = {
    "google": dict(instruction="Using Google, search for Ada Lovelace and open her English Wikipedia article.",
                   check=_url_has("en.wikipedia.org/wiki/Ada_Lovelace")),
    "github": dict(instruction="Go to GitHub, open the microsoft/playwright repository, find its latest release, "
                               "and finish with the version number in your done message.",
                   check=lambda s: _latest_release("microsoft/playwright") in s["summary"]),
    "gh-issues": dict(instruction="Open the python/cpython repository on GitHub and go to its Pull requests tab.",
                      check=_url_has("github.com/python/cpython/pulls")),
    "wikipedia": dict(instruction="On English Wikipedia, look up the Eiffel Tower and tell me its height from the "
                                  "article in your done message.",
                      check=lambda s: any("wikipedia.org/wiki/Eiffel_Tower" in u for u in s["urls"])
                      and any(h in s["summary"] for h in ("330", "324", "300"))),
    "hn": dict(instruction="Open Hacker News and go to the second page of the front page.",
               check=_url_has("news.ycombinator.com", "p=2")),
}


class BrowserEnv:
    """Local web server + Playwright-launched headed Chrome (throwaway profile)."""

    def __init__(self):
        import functools
        import http.server
        import threading
        from playwright.sync_api import sync_playwright
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))
        handler.log_message = lambda *a, **k: None
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}/"
        self.pw = sync_playwright().start()
        self.browser = None

    def open(self, page: str):
        self.browser = self.pw.chromium.launch(channel="chrome", headless=False, args=[
            "--window-position=0,0", "--window-size=1024,700", "--no-first-run",
            "--no-default-browser-check", "--disable-features=Translate"])
        self.ctx = self.browser.new_context(no_viewport=True)
        self.ctx.new_page().goto(self.base + page)

    def open_plain(self):
        """Ordinary Chrome with a throwaway profile (no automation flags), attached over CDP
        only so the benchmark can read the final URLs. The agent drives it via the screen."""
        import socket
        with socket.socket() as so:
            so.bind(("127.0.0.1", 0)); port = so.getsockname()[1]
        self.port = port
        self.profile = tempfile.mkdtemp(prefix="openskydive-chrome-")
        self.chrome = subprocess.Popen(["google-chrome", f"--user-data-dir={self.profile}",
                                        f"--remote-debugging-port={port}", "--no-first-run",
                                        "--no-default-browser-check", "--window-position=0,0",
                                        "--window-size=1024,700", "--disable-features=Translate",
                                        "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                self.browser = self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                break
            except Exception:
                time.sleep(0.2)
        self.ctx = self.browser.contexts[0]

    def urls(self) -> list[str]:
        # Ask Chrome itself: Playwright's CDP attach doesn't follow omnibox navigations
        # that swap the tab's renderer, and keeps reporting about:blank.
        import httpx
        tabs = httpx.get(f"http://127.0.0.1:{self.port}/json/list", timeout=5).json()
        return [t["url"] for t in tabs if t.get("type") == "page"]

    def close_plain(self):
        try:
            self.browser.close()
        except Exception:
            pass
        self.browser = None
        self.chrome.terminate()
        try:
            self.chrome.wait(5)
        except subprocess.TimeoutExpired:
            self.chrome.kill()
        import shutil
        shutil.rmtree(self.profile, ignore_errors=True)

    def state(self, key: str):
        for pg in reversed(self.ctx.pages):
            try:
                v = pg.evaluate("k => localStorage.getItem(k)", key)
            except Exception:
                continue
            if v is not None:
                try:
                    return json.loads(v)
                except json.JSONDecodeError:
                    return v
        return None

    def close_browser(self):
        if self.browser:
            self.browser.close()
            self.browser = None

    def shutdown(self):
        self.close_browser()
        self.pw.stop()
        self.httpd.shutdown()


_BROWSER: BrowserEnv | None = None


def run_one(name, mode, args, client):
    from openskydive.actions import Executor
    from openskydive.agent import Agent, Settings
    from openskydive.capture import ScreenStream
    from openskydive.model import native_coords
    from openskydive.overlay import Overlay

    global _BROWSER
    real_task = name in REAL_TASKS
    browser_task = name in BROWSER_TASKS or real_task
    app = None
    if real_task:
        spec = REAL_TASKS[name]
        if _BROWSER is None:
            _BROWSER = BrowserEnv()
        _BROWSER.open_plain()
        time.sleep(2.0)
    elif browser_task:
        spec = BROWSER_TASKS[name]
        if _BROWSER is None:
            _BROWSER = BrowserEnv()
        _BROWSER.open(spec["page"])
        time.sleep(1.0)
    else:
        spec = TASKS[name]
        out = Path(tempfile.mkdtemp()) / "state.json"
        src = PRELUDE.format(title=spec["title"]) + spec["app"].replace("{seed}", str(args.seed)) + "\nr.mainloop()\n"
        app = subprocess.Popen([sys.executable, "-c", src, str(out)])
        time.sleep(1.2)
    stream = ScreenStream(fps=4, max_side=args.max_side).start()
    ex = Executor(stream.to_screen, cursor_speed=0 if args.speed == "fastest" else 5000)
    ex.start_listeners()
    ov = Overlay(False)
    cfg = Settings(mode=mode, max_steps=args.max_steps, frames=2 if args.speed == "fastest" else 3,
                   desktop=("a bare X11 sandbox showing a Google Chrome window" if browser_task
                            else "a bare X11 sandbox (no window manager or taskbar)"),
                   coords=args.coords or native_coords(args.model))
    logs = []
    trace = Path(args.out) / f"{name}-{mode}" if args.out else None
    if trace and (trace / "trace.jsonl").exists():
        (trace / "trace.jsonl").unlink()
    ag = Agent(client, stream, ex, ov, cfg, queue.Queue(), trace_dir=str(trace) if trace else None,
               log=lambda m: (logs.append(m), print("   ", m)))
    err = None
    # A real session is open before the request arrives (the app, or `openskydive` interactive):
    # give the backend the same head start. The timer starts at run_task, as before.
    time.sleep(args.lead)
    try:
        st = ag.run_task(spec["instruction"])
    except Exception as e:  # rate limit, provider error…
        err = f"{type(e).__name__}: {e}"[:300]
        st = None
    finally:
        ex.stop_listeners(); stream.stop(); ov.close()
        time.sleep(0.3)
        if app:
            app.terminate()
            try:
                app.wait(3)
            except subprocess.TimeoutExpired:
                app.kill()
    if real_task:
        state = {"urls": _BROWSER.urls(), "summary": (st.summary if st else "")}
        _BROWSER.close_plain()
    elif browser_task:
        state = _BROWSER.state(spec["key"])
        _BROWSER.close_browser()
    else:
        state = json.loads(out.read_text()) if out.exists() else {}
    try:
        ok = bool(spec["check"](state))
    except Exception as e:
        ok, err = False, err or f"check failed: {e}"
    lat = st.first_action_latency if st else []
    return dict(task=name, mode=mode, success=ok, claimed_done=bool(st and st.done),
                seconds=round(st.t_end - st.t_start, 1) if st else None,
                model_calls=st.model_calls if st else None, actions=st.actions if st else None,
                median_first_action_s=round(sorted(lat)[len(lat) // 2], 2) if lat else None,
                model_s=round(st.model_s, 1) if st else None, act_s=round(st.act_s, 1) if st else None,
                settle_s=round(st.settle_s, 1) if st else None,
                state=state, error=err)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--display", default=":7")
    p.add_argument("--model", default="google/gemma-4-31b-it:free")
    p.add_argument("--tasks", default=",".join(TASKS),
                   help=f"desktop: {','.join(TASKS)}; browser: {','.join(BROWSER_TASKS)}; or 'all' / 'browser'")
    p.add_argument("--modes", default="dive,classic")
    p.add_argument("--speed", default="default", choices=["default", "fastest"])
    p.add_argument("--max-steps", type=int, default=25)
    p.add_argument("--max-side", type=int, default=1024)
    p.add_argument("--reasoning", default="none")
    p.add_argument("--coords", default=None, choices=["norm1000", "pixel"], help="default: the model's native convention")
    p.add_argument("--fallbacks", default="", help="comma-separated models to route to on 429/outage")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--lead", type=float, default=1.5,
                   help="seconds the session is open before the request (lets the backend warm up)")
    p.add_argument("--out", default="bench/results")
    args = p.parse_args()
    if os.environ.get("DISPLAY") == ":0" and args.display == ":0":
        sys.exit("refusing to benchmark on your real desktop; start Xephyr and pass --display")
    os.environ["DISPLAY"] = args.display

    from openskydive.model import make_client
    client = make_client(args.model, reasoning=args.reasoning, fallbacks=args.fallbacks.split(","))
    Path(args.out).mkdir(parents=True, exist_ok=True)
    rows = []
    names = {"all": [*TASKS, *BROWSER_TASKS], "browser": list(BROWSER_TASKS), "real": list(REAL_TASKS)}.get(args.tasks, args.tasks.split(","))
    for name in names:
        for mode in args.modes.split(","):
            print(f"\n=== {name} / {mode} ({args.model}) ===")
            row = run_one(name, mode, args, client)
            row["model"] = args.model
            row["served_by"] = dict(client.served_by); client.served_by.clear()
            print("   →", json.dumps({k: v for k, v in row.items() if k != "state"}))
            rows.append(row)
    if _BROWSER:
        _BROWSER.shutdown()
    if hasattr(client, "close"):
        client.close()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = Path(args.out) / f"{args.model.replace('/', '_').replace(':', '_')}-{stamp}.json"
    path.write_text(json.dumps(rows, indent=2))

    print(f"\n{'task':8} {'mode':8} {'ok':3} {'secs':>6} {'calls':>5} {'acts':>5} {'1st-act':>7}")
    for r in rows:
        print(f"{r['task']:8} {r['mode']:8} {'✓' if r['success'] else '✗':3} {r['seconds'] or 0:6.1f} "
              f"{r['model_calls'] or 0:5d} {r['actions'] or 0:5d} {r['median_first_action_s'] or 0:7.2f}"
              + f"   model {r.get('model_s') or 0:.1f}s act {r.get('act_s') or 0:.1f}s settle {r.get('settle_s') or 0:.1f}s"
              + (f"  {r['error']}" if r["error"] else ""))
    for mode in args.modes.split(","):
        rs = [r for r in rows if r["mode"] == mode]
        ok = sum(r["success"] for r in rs)
        secs = [r["seconds"] for r in rs if r["seconds"]]
        print(f"{mode:8} success {ok}/{len(rs)}  mean time {sum(secs) / max(1, len(secs)):.1f}s  "
              f"model calls {sum(r['model_calls'] or 0 for r in rs)}")
    print(f"saved {path}")


if __name__ == "__main__":
    main()
