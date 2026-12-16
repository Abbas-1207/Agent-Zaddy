"""opendive: tell your computer what to do, by typing or speaking, and watch it happen."""
from __future__ import annotations

import argparse
import os
import queue
import sys
import threading
import time

DEFAULT_MODEL = "google/gemma-4-31b-it:free"
OMNI_MODEL = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
GUARD_MODEL = "nvidia/nemotron-3.5-lightning:free"

SPEEDS = {
    #            max_side frames jpeg cursor_px_s settle_quiet
    "default": dict(max_side=1280, frames=3, jpeg=72, cursor=5000, quiet=0.35),
    "fastest": dict(max_side=1024, frames=2, jpeg=60, cursor=0, quiet=0.15),
}


def main(argv=None):
    p = argparse.ArgumentParser(prog="opendive", description=__doc__)
    p.add_argument("task", nargs="*", help="what to do (omit for interactive mode)")
    p.add_argument("--model", default=None,
                   help=f"policy model: an OpenRouter id (default {DEFAULT_MODEL}; {OMNI_MODEL} with --voice) "
                        "or claude-code:haiku / claude-code:sonnet to use the local Claude Code CLI")
    p.add_argument("--voice", action="store_true", help="listen on the microphone (speech is sent as audio)")
    p.add_argument("--asr-model", default=OMNI_MODEL, help="audio model used to transcribe when the policy model can't hear")
    p.add_argument("--guard-model", default=GUARD_MODEL, help="second-stage safety reviewer ('' to disable)")
    p.add_argument("--speed", choices=SPEEDS, default="default")
    p.add_argument("--mode", choices=["dive", "classic"], default="dive",
                   help="dive = streamed multi-action chunks over a frame stream; classic = screenshot/action loop")
    p.add_argument("--fallbacks", default="google/gemma-4-26b-a4b-it:free,nvidia/nemotron-3.5-super-vl:free",
                   help="models OpenRouter routes to if the main one is rate-limited")
    p.add_argument("--reasoning", default="none", help="none | low | medium | high (provider support varies)")
    p.add_argument("--display", default=None, help="Linux only: X display to control, e.g. :2 for a Xephyr sandbox")
    p.add_argument("--max-steps", type=int, default=40)
    p.add_argument("--confirm-seconds", type=float, default=3.0)
    p.add_argument("--overlay", dest="overlay", action="store_true", default=None,
                   help="on-screen highlights and captions (default: on for Linux, off on Windows/macOS)")
    p.add_argument("--no-overlay", dest="overlay", action="store_false")
    p.add_argument("--trace", default=None, help="directory to save per-step frames + actions")
    p.add_argument("-i", "--interactive", action="store_true", help="keep running; read more instructions from stdin")
    args = p.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):      # Windows consoles default to cp1252: ✅ ⚠ 💬 would crash
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if args.display:
        os.environ["DISPLAY"] = args.display
    from . import platform as plat
    for w in plat.check_environment():
        print(f"⚠ {w}")
    if args.overlay is None:
        args.overlay = plat.overlay_default()
    # Import after DISPLAY is set: pynput binds to the display at import time.
    from .actions import Executor
    from .agent import Agent, Settings
    from .capture import ScreenStream
    from .model import Client, ModelError, make_client, model_modalities, native_coords
    from .overlay import Overlay

    model = args.model or (OMNI_MODEL if args.voice else DEFAULT_MODEL)
    sp = SPEEDS[args.speed]
    try:
        client = make_client(model, reasoning=args.reasoning, fallbacks=args.fallbacks.split(","))
    except ModelError as e:
        sys.exit(str(e))
    mods = {"text", "image"} if model.startswith("claude-code") else model_modalities(model)
    audio_native = "audio" in mods
    if "image" not in mods:
        sys.exit(f"{model} does not accept images; pick a vision model")
    asr = None
    if args.voice and not audio_native:
        asr = Client(args.asr_model, reasoning="none")
    guard_model = args.guard_model
    if guard_model == GUARD_MODEL and model.startswith("claude-code"):
        guard_model = "claude-code:haiku"          # same backend, no OpenRouter key needed
    reviewer = None
    if guard_model:
        try:
            reviewer = make_client(guard_model, reasoning="none")
        except ModelError as e:
            print(f"[safety reviewer disabled: {e}] (rules + confirmation countdown still apply)")

    stream = ScreenStream(fps=6 if args.speed == "fastest" else 4, max_side=sp["max_side"],
                          display=args.display).start()
    ex = Executor(stream.to_screen, cursor_speed=sp["cursor"])
    ex.start_listeners()
    ov = Overlay(args.overlay, display=args.display)
    inbox: queue.Queue = queue.Queue()
    settings = Settings(mode=args.mode, frames=sp["frames"], jpeg_quality=sp["jpeg"],
                        settle_quiet=sp["quiet"], max_steps=args.max_steps,
                        confirm_seconds=args.confirm_seconds, coords=native_coords(model))
    agent = Agent(client, stream, ex, ov, settings, inbox, reviewer=reviewer, asr=asr,
                  audio_native=audio_native and args.voice, trace_dir=args.trace)

    mic = None
    if args.voice:
        from .audio import Mic
        mic = Mic(inbox).start()
        print("🎙  listening… (speak your request; Esc Esc stops a task)")

    interactive = args.interactive or args.voice or not args.task
    if interactive:
        def read_stdin():
            for line in sys.stdin:
                if line.strip():
                    inbox.put(("text", line.strip(), time.monotonic()))
            inbox.put(("text", "/quit", time.monotonic()))
        threading.Thread(target=read_stdin, daemon=True).start()
        print(f"opendive · {model} · {args.mode}/{args.speed} · type a request (Esc Esc stops, Ctrl+C quits)")

    task = " ".join(args.task) or None
    try:
        st = agent.run_task(task, interactive=interactive)
        lat = st.first_action_latency
        print(f"\n— {st.t_end - st.t_start:.1f}s · {st.model_calls} model calls · {st.actions} actions · "
              f"first-action latency median {sorted(lat)[len(lat)//2] if lat else float('nan'):.2f}s · "
              f"{'done' if st.done else 'not finished'}")
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop(); ex.stop_listeners(); ov.close()
        if mic:
            mic.stop()


if __name__ == "__main__":
    main()
