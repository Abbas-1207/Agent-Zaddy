"""openskydive: tell your computer what to do, by typing or speaking, and watch it happen."""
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


def _utf8_streams():
    """Windows consoles default to a legacy code page: print any character instead of crashing on it."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv=None):
    _utf8_streams()
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["mcp"]:                       # `openskydive mcp`: be an MCP server for other agents
        from .mcp import serve
        serve()
        return 0
    p = argparse.ArgumentParser(prog="openskydive", description=__doc__)
    p.add_argument("task", nargs="*", help="what to do (omit for interactive mode)")
    p.add_argument("--model", default=None,
                   help=f"policy model: an OpenRouter id (default {DEFAULT_MODEL}; {OMNI_MODEL} with --voice); "
                        "claude-code:<model> for the local Claude Code CLI; or provider:model for openai, "
                        "anthropic, gemini, groq, mistral, together, xai, ollama, lmstudio or local "
                        "(any OpenAI-compatible server; set its URL with OPENSKYDIVE_LOCAL_URL)")
    p.add_argument("--voice", action="store_true", help="listen on the microphone, with live transcription")
    p.add_argument("--no-voice", dest="voice", action="store_false", help="don't listen, even if voice is on in settings")
    p.add_argument("--voice-file", default=None, help="play a 16-bit WAV as if spoken (implies --voice; demos/tests)")
    p.add_argument("--transcribe", choices=["auto", "local", "remote", "off"], default="auto",
                   help="speech-to-text: local faster-whisper (default when installed), remote OpenRouter audio "
                        "model, or off (send raw audio to an audio-capable policy model)")
    p.add_argument("--whisper-model", default="base", help="faster-whisper model: tiny, base, small, medium, large-v3-turbo, …")
    p.add_argument("--caption-model", default="tiny", help="faster-whisper model for live captions ('' = same as --whisper-model)")
    p.add_argument("--pause", type=float, default=None,
                   help="seconds of silence that end what you said (default from settings: 1.2)")
    p.add_argument("--language", default=None, help="spoken language code (default: auto-detect)")
    p.add_argument("--asr-model", default=OMNI_MODEL, help="OpenRouter audio model for --transcribe remote")
    p.add_argument("--transcript", default=None, help="session transcript file (default ~/.openskydive/transcripts/<time>.md)")
    p.add_argument("--no-transcript", action="store_true", help="don't keep a session transcript")
    p.add_argument("--guard-model", default=GUARD_MODEL, help="second-stage safety reviewer ('' to disable)")
    p.add_argument("--speed", choices=SPEEDS, default="default")
    p.add_argument("--mode", choices=["dive", "classic"], default="dive",
                   help="dive = streamed multi-action chunks over a frame stream; classic = screenshot/action loop")
    p.add_argument("--fallbacks", default="google/gemma-4-26b-a4b-it:free,nvidia/nemotron-3.5-super-vl:free",
                   help="models OpenRouter routes to if the main one is rate-limited")
    p.add_argument("--reasoning", default="none", help="none | low | medium | high (provider support varies)")
    p.add_argument("--display", default=None, help="Linux only: X display to control, e.g. :2 for a Xephyr sandbox")
    p.add_argument("--background", dest="background", action="store_true", default=None,
                   help="beta, Linux: work on a private background screen (Xvfb) so you keep yours")
    p.add_argument("--no-background", dest="background", action="store_false")
    p.add_argument("--memory", dest="memory", action="store_true", default=None,
                   help="beta: remember facts about you between sessions (~/.openskydive/memory.md)")
    p.add_argument("--no-memory", dest="memory", action="store_false")
    p.add_argument("--smooth", dest="smooth", action="store_true", default=None,
                   help="move the mouse smoothly, like a person (Settings, Speed)")
    p.add_argument("--no-smooth", dest="smooth", action="store_false")
    from . import __version__
    p.add_argument("--version", action="version", version=f"openskydive {__version__}")
    p.add_argument("--windows", dest="windows", action="store_true", default=None,
                   help="let it show results in windows of its own (Settings, Beta)")
    p.add_argument("--no-windows", dest="windows", action="store_false")
    p.add_argument("--camera", dest="camera", action="store_true", default=None,
                   help="let it look through the webcam when useful (Settings, Beta)")
    p.add_argument("--no-camera", dest="camera", action="store_false")
    p.add_argument("--camera-device", default=None, metavar="DEV",
                   help="which camera: a number, or a video file (default: the first camera)")
    p.add_argument("--wake", dest="wake", action="store_true", default=None,
                   help='only respond to speech that starts with "Hey Sky" (Settings, Voice)')
    p.add_argument("--no-wake", dest="wake", action="store_false")
    p.add_argument("--no-hotkeys", dest="hotkeys", action="store_false", default=True,
                   help="don't listen for the global keyboard shortcuts (Settings, Keyboard shortcuts)")
    p.add_argument("--tts-voice", default=None, metavar="VOICE",
                   help="voice for talking back: piper:<voice>, kokoro:<voice> or system (Settings, Voice)")
    p.add_argument("--talk-back", dest="talk_back", action="store_true", default=None,
                   help="when you speak to it, it answers out loud (Settings, Voice)")
    p.add_argument("--no-talk-back", dest="talk_back", action="store_false")
    p.add_argument("--no-mcp", dest="mcp", action="store_false", default=True,
                   help="don't connect to the MCP servers in Settings")
    p.add_argument("--no-plugins", dest="plugins", action="store_false", default=True,
                   help="don't load plugins (turn them on in Settings, Plugins)")
    p.add_argument("--no-schedules", dest="schedules", action="store_false", default=True,
                   help="don't run saved schedules in this session")
    p.add_argument("--max-steps", type=int, default=40)
    p.add_argument("--confirm-seconds", type=float, default=3.0)
    p.add_argument("--overlay", dest="overlay", action="store_true", default=None,
                   help="on-screen highlights and captions (default: on for Linux, off on Windows/macOS)")
    p.add_argument("--no-overlay", dest="overlay", action="store_false")
    p.add_argument("--trace", default=None, help="directory to save per-step frames + actions")
    p.add_argument("-i", "--interactive", action="store_true", help="keep running; read more instructions from stdin")
    from . import config
    p.set_defaults(**config.cli_defaults())     # saved settings (from the app); flags still win
    args = p.parse_args(argv)
    config.export_keys()                         # keys saved in the app, for every provider
    for stream in (sys.stdout, sys.stderr):      # Windows consoles default to cp1252: ✅ ⚠ 💬 would crash
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    beta = config.load().get("beta") or {}
    if args.background is None:
        args.background = bool(beta.get("background"))
    if args.memory is None:
        args.memory = bool(beta.get("memory"))
    bg = None
    user_display = os.environ.get("DISPLAY")
    if args.background and not args.display:
        from . import background
        try:
            bg = background.Screen()
        except RuntimeError as e:
            sys.exit(str(e))
        args.display = bg.display
        print(f"[background mode: working on a private screen {bg.display}; your screen stays yours. "
              f"Esc Esc can't reach it: use Stop]")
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
    from .model import Client, ModelError, make_client, model_modalities, native_coords, split_model
    from .overlay import Overlay

    if args.voice_file:
        args.voice = True
    model = args.model or (OMNI_MODEL if args.voice and args.transcribe == "off" else DEFAULT_MODEL)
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
    transcriber = None
    if args.voice and args.transcribe != "off":
        from .transcribe import make_transcriber
        remote = None
        if args.transcribe in ("auto", "remote") and os.environ.get("OPENROUTER_API_KEY"):
            remote = Client(args.asr_model, reasoning="none")
        transcriber = make_transcriber(args.transcribe, args.whisper_model, args.language, remote,
                                       caption_model=args.caption_model or None)
        if transcriber is None and not audio_native:
            sys.exit("no speech-to-text available: pip install faster-whisper (or set OPENROUTER_API_KEY)")
    elif args.voice and not audio_native:
        sys.exit(f"--transcribe off needs an audio-capable model; {model} can't hear")
    def make_reviewer(guard_model):
        """The second-opinion client: None in settings means the default reviewer, "" means off."""
        if guard_model is None:
            guard_model = GUARD_MODEL
        if guard_model == GUARD_MODEL and model.startswith("claude-code"):
            guard_model = "claude-code:haiku"          # same backend, no OpenRouter key needed
        elif guard_model == GUARD_MODEL and split_model(model)[0] != "openrouter" \
                and not os.environ.get("OPENROUTER_API_KEY"):
            guard_model = model                        # same provider (e.g. a local server): no extra key
        if not guard_model:
            return None
        try:
            return make_client(guard_model, reasoning="none")
        except ModelError as e:
            print(f"[safety reviewer disabled: {e}] (rules + confirmation countdown still apply)")
            return None
    reviewer = make_reviewer(args.guard_model)

    stream = ScreenStream(fps=6 if args.speed == "fastest" else 4, max_side=sp["max_side"],
                          display=args.display).start()
    ex = Executor(stream.to_screen, cursor_speed=sp["cursor"])
    ex.smooth = bool(args.smooth if args.smooth is not None else config.load().get("smooth_mouse"))
    ex.start_listeners()
    inbox: queue.Queue = queue.Queue()
    # In background mode the pill lives on the user's screen; click rings would land in the wrong place.
    # Background mode keeps out of your way: the pill shows only if you turned that on (Settings → Beta).
    show_pill = args.overlay and (not bg or bool(beta.get("background_pill")))
    ov = Overlay(show_pill, display=user_display if bg else args.display, on_stop=lambda: ex.stopped.set(),
                 on_answer=lambda text: inbox.put(("text", text, time.monotonic(), "pill")),
                 on_resume=lambda: inbox.put(("text", "/resume", time.monotonic(), "pill")))
    if bg:
        ov.marks = False
        bg.open_url("about:blank")            # start the browser now, while the user types
        bg.start_preview(stream)
    else:
        ov.attach(stream)
    ov.state("ready")
    use_win = bool(args.windows if args.windows is not None else (config.load().get("beta") or {}).get("windows"))
    cam = None
    use_cam = args.camera if args.camera is not None else bool(config.load().get("camera"))
    if use_cam:
        from . import camera as _camera
        ok, why = _camera.available()
        if ok:
            cam = _camera.Camera(args.camera_device if args.camera_device is not None
                                 else config.load().get("camera_device") or "")
        else:
            print(f"openskydive · camera: {why}", file=sys.stderr)
    settings = Settings(mode=args.mode, frames=sp["frames"], jpeg_quality=sp["jpeg"],
                        settle_quiet=sp["quiet"], max_steps=args.max_steps,
                        confirm_seconds=args.confirm_seconds, coords=native_coords(model),
                        memory=args.memory, background=bool(bg), camera=bool(cam), windows=use_win,
                        desktop=(f"a private background screen ({bg.size[0]}x{bg.size[1]}, no taskbar) with a web "
                                 f"browser" if bg else ""))
    from .transcript import Transcript
    transcript = Transcript(args.transcript, model=model, enabled=not args.no_transcript)
    reg = None
    if args.plugins:
        from . import plugins as _plugins
        loaded = _plugins.load()
        reg = _plugins.Registry([pl for pl in loaded if not pl.error])
        for pl in loaded:
            if pl.error:
                print(f"openskydive · plugin {pl.name} didn't load: {pl.error}", file=sys.stderr)
        for msg in reg.skipped:
            print(f"openskydive · {msg}", file=sys.stderr)
        if reg:
            print(f"openskydive · plugins: {', '.join(sorted(reg.actions))}", file=sys.stderr)
    hub = None
    servers = config.load().get("mcp_servers") or {}
    if servers and args.mcp:
        from .mcp import Hub
        hub = Hub(servers, log=lambda m: print(m, file=sys.stderr))
        if hub:
            print("openskydive · MCP: " + ", ".join(f"{n} ({len(sv.tools)} tools)"
                                                   for n, sv in hub.servers.items()), file=sys.stderr)
    agent = Agent(client, stream, ex, ov, settings, inbox, reviewer=reviewer, asr=asr,
                  audio_native=audio_native and args.voice and transcriber is None, trace_dir=args.trace,
                  transcript=transcript, idle_state="ready",
                  plugins=reg or None, mcp=hub or None)
    agent.background = bg
    agent.camera = cam
    if use_win:
        from .window import Windows
        agent.windows = Windows(display=bg.display if bg and hasattr(bg, "display") else None)
    if args.talk_back is None:
        args.talk_back = bool(config.load().get("talk_back"))
    if args.talk_back and args.voice:
        from . import config as _config, tts
        agent.speaker = tts.Speaker(_config.home(), on_level=ov.mouth if hasattr(ov, "mouth") else None,
                                    voice=args.tts_voice or _config.load().get("tts_voice") or tts.DEFAULT)
    agent.schedules = args.schedules and (args.interactive or args.voice or not args.task)
    agent.defer_when_busy = bool(beta.get("wait_for_idle", True))

    mic = voice = None
    wake = {"gate": None}
    voice_hooks = {"talk": None}
    pause_s = args.pause or {"short": 0.8, "normal": 1.2, "long": 2.0}.get(
        str(config.load().get("voice_pause") or "normal"), 1.2)
    if args.voice:
        from .audio import Mic
        from .tts import speaking as _speaking       # it doesn't listen to itself talking
        device = f"file:{args.voice_file}" if args.voice_file else None
        if transcriber:
            from .transcribe import VoicePipeline

            def show_partial(text):          # live caption while you're still talking
                print(f"\r\033[K🎙  {text}", end="", flush=True)
                ov.you(text, partial=True)

            def show_final(text, latency):
                print(f"\r\033[K🗣  you: {text}   ({latency:.2f}s after you paused)", flush=True)
                ov.you(text)

            from .transcribe import WakeGate
            wake_on = args.wake if args.wake is not None else bool(config.load().get("wake_word"))
            wake["gate"] = WakeGate() if wake_on else None   # live settings can swap it
            shown = {"listening": False}

            def idle():
                return not agent.goal              # only touch the pill when no task is running

            def listening():
                if idle() and not shown["listening"]:
                    shown["listening"] = True
                    ov.state("listening", "")

            def not_listening():
                if shown["listening"] and idle():
                    ov.state("ready", "")
                shown["listening"] = False

            def on_start():                      # you started talking
                if not wake["gate"]:
                    listening()

            def show_partial2(text):
                listening()                      # with a wake word: only once it's been heard
                show_partial(text)

            def show_final2(text, latency):
                shown["listening"] = False       # the agent takes it from here
                show_final(text, latency)

            def on_ignored(text):
                gate = wake["gate"]
                if gate and gate.armed():        # "Hey Sky" on its own: listening for the request
                    listening()
                    print("\r\033[K🎙  Hey Sky: listening…", flush=True)

                    def expire():
                        if not gate.armed():
                            not_listening()
                    threading.Timer(gate.ARMED_S + 0.3, expire).start()
                else:
                    not_listening()

            def talk_now():                      # the Talk now shortcut: listen without "Hey Sky"
                gate = wake["gate"]
                if gate:
                    gate.armed_until = time.monotonic() + gate.ARMED_S
                listening()
                print("\r\033[K🎙  listening…", flush=True)

                def expire():
                    if not (wake["gate"] and wake["gate"].armed()) and not agent.goal:
                        not_listening()
                threading.Timer(WakeGate.ARMED_S + 0.3, expire).start()
            voice_hooks["talk"] = talk_now

            voice = VoicePipeline(transcriber, inbox, on_partial=show_partial2, on_final=show_final2,
                                  gate=wake["gate"], on_ignored=on_ignored).start()
            mic = Mic(device=device, on_partial=voice.partial, on_final=voice.final, pause_s=pause_s,
                      muted=_speaking, on_start=on_start, on_drop=not_listening).start()
            if wake["gate"]:
                print("🎙  say \u201cHey Sky\u201d to start a request", flush=True)
        else:
            mic = Mic(inbox, device=device, pause_s=pause_s, muted=_speaking).start()
        print("🎙  listening… (speak your request; Esc Esc stops a task)")

        def pump_level():                     # drive the HUD waveform from the mic level
            while mic and not mic._stop.is_set():
                ov.level(min(1.0, mic.level / 4000.0))
                time.sleep(1 / 15)
        if ov.enabled:
            threading.Thread(target=pump_level, daemon=True).start()

    # Settings apply as soon as they change (live.py), also mid-task.
    from types import SimpleNamespace
    from .live import LiveSettings
    live = LiveSettings(SimpleNamespace(
        agent=agent, ex=ex, ov=ov, mic=mic, voice=voice, transcriber=transcriber, wake=wake, model=model,
        speeds=SPEEDS, make_reviewer=make_reviewer, voice_on=bool(args.voice), plugins_on=bool(args.plugins),
        mcp_on=bool(args.mcp), display=bg.display if bg else None,
        managed=bool(os.environ.get("OPENSKYDIVE_APP")))).start()

    # Global keyboard shortcuts (Settings → Keyboard shortcuts); they change live, like other settings.
    hk = None
    if args.hotkeys and not bg:
        from .hotkeys import Hotkeys

        def hk_talk():
            if voice_hooks["talk"]:
                voice_hooks["talk"]()
            elif not agent.goal:
                ov.state("ready", "Voice is off · turn it on in the app")
                threading.Timer(3.0, lambda: (not agent.goal) and ov.state("ready", "")).start()

        def hk_type():
            ov.prompt("Tell it something" if agent.goal else "What should I do?")

        def hk_stop():
            if agent.goal:
                print("\n⌨  stop (shortcut)", flush=True)
            ex.stopped.set()

        hk = Hotkeys({"type": hk_type, "talk": hk_talk, "stop": hk_stop, "pill": ov.toggle,
                      "resume": lambda: inbox.put(("text", "/resume", time.monotonic(), "pill"))},
                     is_injecting=lambda: time.monotonic() < getattr(ex, "_injecting_until", 0.0),
                     log=lambda m: print(m, file=sys.stderr, flush=True))
        hk.update(config.load().get("hotkeys") or {})
        live.ctx.hotkeys = hk
        if hk.bound:
            from .hotkeys import ACTIONS, display as _kd
            print("⌨  shortcuts: " + " · ".join(f"{ACTIONS[a][0]} {_kd(c)}" for a, c in hk.bound.items()),
                  flush=True)

    quitting = threading.Event()

    def quit_now():
        """Leave now: stop the task in flight and skip the goodbye pause."""
        quitting.set()
        ex.stopped.set()
        inbox.put(("text", "/quit", time.monotonic()))

    import signal

    def on_term(*_):                              # the app (or the OS) asks us to stop: clean up first
        quit_now()
        raise KeyboardInterrupt
    try:
        signal.signal(signal.SIGTERM, on_term)
    except (ValueError, AttributeError):
        pass

    interactive = args.interactive or (args.voice and not args.voice_file) or not (args.task or args.voice_file)
    if interactive or sys.stdin.isatty():
        def read_stdin():
            for line in sys.stdin:
                line = line.strip()
                if line == "/stop":               # stop the current task, keep the session
                    ex.stopped.set()
                elif line == "/quit":
                    break
                elif line:
                    inbox.put(("text", line, time.monotonic()))
            quit_now()                            # /quit or the app closed our input: leave promptly
        threading.Thread(target=read_stdin, daemon=True).start()
        if interactive:
            print(f"openskydive · {model} · {args.mode}/{args.speed} · type a request (Esc Esc stops, Ctrl+C quits)")

    task = " ".join(args.task) or None
    try:
        keep_alive = lambda: False
        if args.voice_file and mic:
            # keep going until the recording has played and every utterance is transcribed
            keep_alive = lambda: (not mic.finished.is_set()) or (voice is not None and voice.busy) \
                or not inbox.empty()
        st = agent.run_task(task, interactive=interactive, keep_alive=keep_alive)
        lat = st.first_action_latency
        print(f"\n— {st.t_end - st.t_start:.1f}s · {st.model_calls} model calls · {st.actions} actions · "
              f"first-action latency median {sorted(lat)[len(lat)//2] if lat else float('nan'):.2f}s · "
              f"{'done' if st.done else 'not finished'}")
    except KeyboardInterrupt:
        pass
    finally:
        if agent.speaker and not quitting.is_set():
            agent.speaker.wait(30)            # finish saying the last thing before leaving
        if ov.enabled and not quitting.is_set() and not interactive:
            time.sleep(3.0)                   # a one-off task: let its final message on the pill be read
        live.stop()
        if hk:
            hk.stop()
        stream.stop(); ex.stop_listeners(); ov.close()
        if agent.mcp:
            agent.mcp.close()
        if agent.camera:
            agent.camera.close()
        # the agent's windows stay open after the task (that's the point); they close on their own
        if bg:
            # Input listeners and the X connection die with the private screen: their shutdown
            # complaints aren't the user's business.
            time.sleep(0.3)
            sys.stderr.flush()
            sys.stderr = open(os.devnull, "w")
            bg.close()
        if mic:
            mic.stop()
        if voice:
            voice.stop()
            voice.join(2 if quitting.is_set() else 10)   # don't exit mid-transcription, unless quitting
            transcriber = voice = None  # free the models on this thread
        if transcript.path:
            print(f"📝 transcript: {transcript.path}")


if __name__ == "__main__":
    main()
