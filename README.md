# OpenDive

**An open-source, real-time "tell your computer what to do" agent for Linux, modelled on OpenAI's Skydive.**

Type or speak a request. OpenDive watches your screen continuously and starts clicking
and typing while the model is still writing its answer. Move your mouse and it backs off;
press <kbd>Esc</kbd> <kbd>Esc</kbd> and it stops. It runs on open-weight models through
OpenRouter's free tier, or on Claude through a locally installed Claude Code CLI.

A real run on a sandbox display, using Claude Haiku via the Claude Code CLI. An `xmessage` dialog
offered Cancel / Later / Install update, and its exit code confirmed "Install update" was clicked.
The model flagged the click as consequential, so OpenDive paused for a cancellable countdown first.
(The "eyes graphic" is a leftover `xeyes` test window.)

```
$ opendive --model claude-code:haiku "there's an update prompt on screen, install the update"
⚠ About to: Installs the pending system update the user requested, which may restart the machine  —  Esc to cancel
  ▸ {"a": "click", "x": 515, "y": 362, "target": "Install update button", "confirm": "Installs the pending system update…"}
✅ Clicked Install update; the update prompt has closed and the screen now shows only the eyes graphic, so the install appears to be running.

— 6.5s · 2 model calls · 1 actions · first-action latency median 1.42s · done
```

> ⚠️ OpenDive drives your **real** mouse and keyboard. Try it in the sandbox first (see [Quick start](#quick-start)).
> Keep <kbd>Esc</kbd> <kbd>Esc</kbd> in mind.

---

## Why

On 14 Dec 2026 OpenAI launched **Skydive** in the ChatGPT Mac app. It controls your computer by
voice "at human speed": 17× faster reaction time than its previous computer-use agent, and about
2 minutes instead of 11 per OSWorld task at similar accuracy. It's closed, Mac-only and limited to
paid tiers. OpenDive reproduces the *architecture* in the open, so the idea can be studied,
benchmarked and improved on any model.

## How it works, next to Skydive

| Skydive (from OpenAI's launch post and coverage) | OpenDive |
|---|---|
| **A live video feed** of the desktop replaces "take screenshot → send → act → take screenshot". The model sees the screen while actions run, and the passage of time. | `capture.py` grabs the screen continuously, keeps every frame that **changed** (exact byte comparison), and each look sends the **sequence of frames since the last look** with relative timestamps. A look always takes a fresh frame. |
| **Speech goes in as audio tokens**, and it starts on step 1 while you're still talking. | `audio.py` cuts speech at short pauses, so the first clause is sent while you keep talking. The raw WAV goes to an audio-capable open model (NVIDIA Nemotron-3 Nano Omni). No separate speech-to-text step. |
| **17–26× faster** reaction time from a rebuilt real-time inference stack. | **Streamed action execution.** The model writes one JSON action per line, and each runs as soon as its line finishes streaming. The model plans *chunks* (fill a whole form in one reply) and only asks for a new look when the next step depends on an unseen screen. New input cancels the request in flight. |
| — | **Settle-aware waiting.** A `wait` ends as soon as the screen stops changing instead of sleeping blind. After every chunk, the agent waits until the result of its *last* action has painted. |
| Default / Fastest speed tiers. | `--speed default` / `--speed fastest` (smaller frames, fewer per look, instant cursor). |
| Overlays, circles and on-screen text replies. | `overlay.py`: highlight boxes on click targets, `point` and `say` actions, confirmation banners. |
| **User input always wins.** Moving the mouse overrides; Esc twice stops. | Listeners separate your input from injected input. Your input pauses the agent until you've been idle for 1.5 s; <kbd>Esc</kbd><kbd>Esc</kbd> stops the task. |
| Real-time safeguards (a fast probe, then a reasoning reviewer). Pauses for review before sending messages or permanently deleting. | `guard.py`: zero-latency rules on every action (destructive-command blocklist, consequential keywords, the model's own `confirm` flag), then an optional LLM reviewer for flagged actions only, then a 3-second countdown that <kbd>Esc</kbd> cancels. Only the user gives instructions; on-screen text is data. |

Out of scope, because it needs things only OpenAI has: a video-native model, safety probes on
model activations, server-side streaming of video into inference.

### Things we learned building it

These are the measured fixes that took the agent from flaky to reliable:

1. **Stale frames were the #1 cause of failure.** A thumbnail-based change detector missed small
   changes: typed characters, a list scrolling inside a box. The model then acted on screens up
   to 2 s old and concluded "my typing didn't work". Exact frame comparison plus a fresh grab on
   every look took classic mode from 2/4 to 4/4 on the desktop suite.
2. **"Settled" must be measured from the last action, not the last change.** Otherwise the agent
   looks again before the app repaints and repeats clicks (one run added an item to a cart twice).
3. **Use each model family's native pointing convention.** Gemma, Gemini, Qwen and Nemotron VLMs
   answer on a 0–1000 grid whatever the prompt says. Claude answers in screen pixels. Asking
   for the wrong one gave consistent misses.
4. **Chunking needs a worked example.** Without one, models emit a single action per reply and
   you lose most of the speed-up.
5. **Fixed waits are the main source of latency on real websites.** Models pad every
   navigation with a 2 s wait (in one profile, 9 of them across 3 tasks). With settle-aware waits,
   a `wait` returns as soon as the page has painted.
6. **Settling must wait for navigation to *start*.** After Enter in the address bar, Chrome
   paints nothing for a few hundred ms. A plain "quiet screen" check returned at once, the model
   saw the old page and retyped the URL. OpenDive now waits for a significant change to begin after
   navigation-like actions. Changes under 0.2% of the screen (blinking caret, tab spinner) don't
   count, so pages with small animations still settle.
7. **Never click a browser's address bar to type a URL.** On `about:blank`, clicking and typing
   gives `chrome://blankhttps//…` every time; `ctrl+l` is exact. Adding that one rule to the prompt
   took the real-website suite from 16.3 s to 7.3 s mean in dive mode (single runs each).
8. **Older frames can be smaller.** Only the newest frame needs full resolution for pointing.
   Earlier frames are sent at half size, so they show motion while keeping time-to-first-token low.
9. **Use XTest for keyboard input.** pynput sends characters as synthetic `XSendEvent`s, which many apps
   ignore. OpenDive injects real key events and remaps a spare keycode for characters that aren't in the layout.
10. **A malformed action must not kill the task.** It's returned to the model as an error, and it retries.

## Benchmarks

`bench/run.py` is a small OSWorld-style suite. Each task has a programmatic check. It runs inside a
nested X server (Xephyr), so your desktop is never touched. **dive** is the Skydive-style agent. **classic**
is the traditional loop: one screenshot, one action, wait, repeat. Same model, same harness, same prompt otherwise.

- **Desktop** (Tk apps): `note` (type + guarded Send), `form` (fields, checkbox, radio), `grid` (click 3 named buttons among 12 shuffled), `list` (scroll a list, pick a city, set a spinbox).
- **Browser** (local pages in real Chrome, launched by Playwright and checked through the DOM): `shop` (delayed search results, quantity, add to cart), `wiki` (follow a link, scroll to a footer, go back, answer), `booking` (dismiss a cookie wall, native `<select>`, checkbox), `kanban` (drag and drop).
- **Real websites** (plain Chrome with a throwaway profile; read-only, no sign-in): `google` (search, open Wikipedia), `github` (find microsoft/playwright's latest release, checked against the GitHub API), `gh-issues` (open python/cpython pull requests), `wikipedia` (Eiffel Tower height), `hn` (Hacker News page 2).

Playwright only launches browsers and reads results. The agent drives everything through pixels,
mouse and keyboard, like Skydive.

### Results

Final code, 16 Dec 2026, one run per task, max 20 steps, `--speed default`. Times are wall-clock
from instruction to `done`, and include a deliberate 3-second confirmation pause wherever the
guard fires (e.g. on Send, Submit and Book). Real-website numbers depend on network and page
weight, so expect ±30% between runs.

| model | suite | mode | success | mean time | model calls | median first-action latency |
|---|---|---|---|---|---|---|
| claude-code:haiku | desktop | **dive** | 4/4 | 7.6 s | 11 | 1.82 s |
| claude-code:haiku | desktop | **classic** | 4/4 | 9.5 s | 23 | 0.81 s |
| claude-code:haiku | browser (local pages) | **dive** | 4/4 | 9.8 s | 17 | 1.13 s |
| claude-code:haiku | browser (local pages) | **classic** | 4/4 | 13.8 s | 38 | 0.81 s |
| claude-code:haiku | real websites | **dive** | 5/5 | 8.8 s | 18 | 0.92 s |
| claude-code:haiku | real websites | **classic** | 5/5 | 9.6 s | 28 | 0.78 s |

<details><summary>Per-task results</summary>

| model | task | mode | ok | seconds | model calls | actions | time in model / actions / settling |
|---|---|---|---|---|---|---|---|
| claude-code:haiku | note | dive | ✓ | 6.1 | 2 | 3 | 2.2 / 3.3 / 0.5 s |
| claude-code:haiku | note | classic | ✓ | 8.9 | 4 | 3 | 4.2 / 3.2 / 1.4 s |
| claude-code:haiku | form | dive | ✓ | 10.3 | 4 | 8 | 5.2 / 3.4 / 1.5 s |
| claude-code:haiku | form | classic | ✓ | 13.6 | 8 | 7 | 7.1 / 3.3 / 3.0 s |
| claude-code:haiku | grid | dive | ✓ | 3.9 | 2 | 3 | 3.1 / 0.2 / 0.6 s |
| claude-code:haiku | grid | classic | ✓ | 5.6 | 4 | 3 | 4.0 / 0.2 / 1.4 s |
| claude-code:haiku | list | dive | ✓ | 10.2 | 3 | 6 | 8.9 / 0.2 / 1.0 s |
| claude-code:haiku | list | classic | ✓ | 10.0 | 7 | 6 | 6.9 / 0.2 / 2.7 s |
| claude-code:haiku | shop | dive | ✓ | 7.4 | 5 | 9 | 5.0 / 0.7 / 1.6 s |
| claude-code:haiku | shop | classic | ✓ | 19.7 | 16 | 14 | 12.3 / 1.1 / 6.0 s |
| claude-code:haiku | wiki | dive | ✓ | 13.1 | 6 | 11 | 5.8 / 5.2 / 1.9 s |
| claude-code:haiku | wiki | classic | ✓ | 14.5 | 8 | 7 | 7.4 / 3.3 / 3.7 s |
| claude-code:haiku | booking | dive | ✓ | 15.1 | 4 | 12 | 7.5 / 6.0 / 1.5 s |
| claude-code:haiku | booking | classic | ✓ | 16.1 | 11 | 10 | 10.6 / 0.4 / 4.9 s |
| claude-code:haiku | kanban | dive | ✓ | 3.6 | 2 | 1 | 3.0 / 0.1 / 0.4 s |
| claude-code:haiku | kanban | classic | ✓ | 4.9 | 3 | 2 | 3.6 / 0.3 / 1.0 s |
| claude-code:haiku | google | dive | ✓ | 12.9 | 6 | 8 | 6.5 / 3.8 / 2.3 s |
| claude-code:haiku | google | classic | ✓ | 10.2 | 6 | 5 | 5.4 / 1.9 / 2.7 s |
| claude-code:haiku | github | dive | ✓ | 6.1 | 3 | 4 | 3.5 / 1.5 / 0.8 s |
| claude-code:haiku | github | classic | ✓ | 6.6 | 4 | 3 | 3.9 / 1.1 / 1.6 s |
| claude-code:haiku | gh-issues | dive | ✓ | 10.2 | 3 | 4 | 3.5 / 4.0 / 2.3 s |
| claude-code:haiku | gh-issues | classic | ✓ | 9.5 | 4 | 3 | 4.6 / 3.2 / 1.7 s |
| claude-code:haiku | wikipedia | dive | ✓ | 7.6 | 3 | 5 | 4.2 / 1.8 / 1.5 s |
| claude-code:haiku | wikipedia | classic | ✓ | 7.8 | 5 | 4 | 4.8 / 0.8 / 2.1 s |
| claude-code:haiku | hn | dive | ✓ | 7.3 | 3 | 5 | 3.8 / 2.4 / 1.0 s |
| claude-code:haiku | hn | classic | ✓ | 14.1 | 9 | 8 | 7.9 / 2.5 / 3.5 s |

</details>


**Reading it.** At equal success rates, dive needs **about half the model calls** (46 vs 89 on
Haiku). It's **20% faster on the desktop suite and 29% faster on the local-browser suite**, and
up to 2.7× faster on a single task (shop: 7.4 s vs 19.7 s), because one reply can fill a whole form
and its actions run while the reply is still streaming. Short real-website
tasks (2–4 actions) leave less to batch, so the two modes come out close. Classic's first-action
latency is lower because it sends one frame per look, against dive's frame sequence.

**How this relates to Skydive's numbers.** OpenAI reports 17–26× faster *reaction time* and about 5×
faster OSWorld tasks (about 2 vs 11 minutes) than its own earlier computer use. OSWorld tasks are much
longer than these. OpenDive's classic baseline is also already a fast loop: a non-reasoning model,
a warm session and no fixed waits. So the headroom here is smaller, and the numbers aren't directly comparable. The remaining gap to Skydive is
mostly the model: a natively streaming video+audio model removes the per-look request overhead
(about 0.8–1.5 s here) that a request/response API can't.

**Open-weight models.** On the OpenRouter free tier (50 requests/day), an earlier version of the
harness ran with free-tier calls routed to `nvidia/nemotron-3.5-super-vl:free`:
- dive mode solved grid, form and note (5.5–11 s each); the form took 7 actions from a single model call
- the list task failed
- the free daily quota ran out before the classic comparison

The Claude backend was then used to iterate on the harness quickly, and those fixes (fresh frames,
settling, navigation, URL entry) help every model. Re-running the open-model suite on the final
code is the top item on the roadmap.


## Quick start

Requirements: Linux with X11 (Wayland isn't supported yet), Python ≥ 3.11,
[uv](https://docs.astral.sh/uv/), and `arecord` for voice.

```bash
git clone https://github.com/ReallyFloppyPenguin/OpenDive && cd OpenDive
uv venv --python 3.12 --managed-python .venv     # uv's Python ships Tk, used for overlays
uv pip install -p .venv -e .
```

Pick a model backend:

```bash
# A) open-weight models via OpenRouter (a free key gives 50 requests/day)
export OPENROUTER_API_KEY=sk-or-...
# B) Claude through the Claude Code CLI you're already logged into: no key, uses your plan
#    pass --model claude-code:haiku  (or claude-code:sonnet / claude-code:opus)
```

Try it in a sandbox first:

```bash
Xephyr :7 -screen 1024x700 -ac -br &              # a nested X server in a window
DISPLAY=:7 xeyes &
.venv/bin/opendive --display :7 --model claude-code:haiku "close the xeyes window"
```

Then on your desktop:

```bash
.venv/bin/opendive -i                              # type requests
.venv/bin/opendive --voice                         # speak them (Nemotron Omni hears the audio directly)
.venv/bin/opendive --speed fastest "open a terminal and run uptime"
```

| flag | meaning |
|---|---|
| `--model` | OpenRouter model id (default `google/gemma-4-31b-it:free`), or `claude-code:<haiku\|sonnet\|opus>` |
| `--fallbacks` | models OpenRouter routes to when the main one is rate-limited |
| `--mode dive\|classic` | the Skydive-style agent, or the screenshot-per-action baseline |
| `--speed default\|fastest` | trade frame size and settling time for speed |
| `--voice` | always-on microphone |
| `--guard-model` | second-stage safety reviewer (`''` to disable; rules and countdown still apply) |
| `--confirm-seconds` | length of the cancellable pause before consequential actions |
| `--trace DIR` | save every look (frame) and the actions taken |
| `--display :N` | control another X display (sandbox) |

## Run the tests and benchmarks

```bash
.venv/bin/python -m pytest -q tests                        # stream parser, guard, frame sampling
Xephyr :7 -screen 1024x700 -ac -br &
DISPLAY=:7 .venv/bin/python tests/e2e_sandbox.py           # full harness, scripted model, no key needed
uv pip install -p .venv playwright                         # browser suites use your installed Chrome
.venv/bin/python bench/run.py --display :7 --model claude-code:haiku --tasks all --modes dive,classic
.venv/bin/python bench/run.py --display :7 --model claude-code:haiku --tasks real  # real websites
.venv/bin/python bench/run.py --display :7 --model nvidia/nemotron-3.5-super-vl:free \
    --fallbacks google/gemma-4-31b-it:free --tasks grid,form
.venv/bin/python bench/report.py bench/results/*.json      # markdown tables like the ones above
```

`e2e_sandbox.py` checks on a real X server, without a model:
- actions run before the model's stream ends
- typing reaches a real app
- the guard pauses on Send
- real mouse movement pauses the agent
- <kbd>Esc</kbd><kbd>Esc</kbd> stops it
- `rm -rf ~` is blocked

## The action protocol

The model replies only with JSON objects, one per line:

```json
{"a":"click","x":420,"y":180,"target":"Name field"}
{"a":"type","text":"Jo Smith"}
{"a":"key","keys":"ctrl+l"}
{"a":"scroll","x":500,"y":400,"dy":-5}
{"a":"drag","x":100,"y":200,"x2":600,"y2":200}
{"a":"wait","s":2}
{"a":"point","x":300,"y":90,"text":"this is the setting you want"}
{"a":"say","text":"Found it"}
{"a":"look"}
{"a":"done","text":"Booked Oslo → Lisbon, 2 passengers"}
```

Also available: `double_click`, `right_click`, `"keys":"backspace*5"` repeats, and `"confirm":"why"` on
any action that sends, buys or deletes. `heard` is used for transcribed speech.

## Layout

```
opendive/capture.py   continuous capture, exact change detection, fresh grabs, settle detection
opendive/model.py     OpenRouter streaming client (with fallbacks), Claude Code CLI backend,
                      incremental JSON-action parser, per-model coordinate convention
opendive/agent.py     dive / classic loop, prompt, history, interruption, settle-aware waits
opendive/actions.py   XTest keyboard, mouse, user override, Esc Esc
opendive/guard.py     blocklist, consequential-action rules, LLM reviewer, countdown
opendive/overlay.py   Tk overlay process: target boxes, captions, banners
opendive/audio.py     microphone + VAD utterance segmentation
opendive/cli.py       the `opendive` command
bench/run.py          desktop / browser / real-site benchmark, dive vs classic
bench/report.py       result JSON → markdown tables
bench/web/            the local browser task pages
tests/                unit tests + the sandbox end-to-end test
```

## Limitations and roadmap

- X11 only. Wayland needs a portal-based capture and input path.
- No native video model yet. Frames are sampled, so very fast animations can be missed between looks.
- Voice input has only been exercised offline (VAD/segmentation). Live tests against Nemotron Omni ran into free-tier rate limits.
- Open-weight results are from an earlier harness version: re-run `bench/run.py` with an OpenRouter model on the final code.
- Open-weight free endpoints are often rate-limited upstream; `--fallbacks` helps.
- Next steps:
  - accessibility-tree (AT-SPI) hints to complement pixels
  - a persistent warm session per open model (like the Claude CLI backend)
  - Wayland support
  - a larger task suite

## Disclaimer

OpenDive is an independent project. It isn't affiliated with or endorsed by OpenAI.
"Skydive" is used only to describe the system this project is modelled on.

## License

MIT
