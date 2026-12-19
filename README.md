# OpenSkydive: the open-source alternative to OpenAI Skydive

[![ci](https://github.com/ReallyFloppyPenguin/OpenSkydive/actions/workflows/ci.yml/badge.svg)](https://github.com/ReallyFloppyPenguin/OpenSkydive/actions/workflows/ci.yml)
[![release](https://img.shields.io/github/v/release/ReallyFloppyPenguin/OpenSkydive)](https://github.com/ReallyFloppyPenguin/OpenSkydive/releases/latest)
[![license: MIT](https://img.shields.io/badge/license-MIT-black)](LICENSE)
![Windows · macOS · Linux](https://img.shields.io/badge/platforms-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-black)

**OpenSkydive is a free, open-source computer-use AI agent: you tell it what to do, by typing or speaking, and it
watches your screen and clicks and types for you.** It's a real-time, Skydive-style desktop agent for Windows, macOS and
Linux that works with Claude, OpenRouter (including free models), Ollama, LM Studio or any OpenAI-compatible model.

*Formerly OpenDive. An independent project, not affiliated with or endorsed by OpenAI.*

[Download](https://github.com/ReallyFloppyPenguin/OpenSkydive/releases/latest) ·
[Website](https://reallyfloppypenguin.github.io/OpenSkydive/) ·
[Guide](https://reallyfloppypenguin.github.io/OpenSkydive/docs/) · [FAQ](#faq) ·
[OpenSkydive vs Skydive vs Freefall](#openskydive-vs-skydive-vs-freefall) · [MCP](#mcp) · [Plugins](#plugins)

Type or speak a request. OpenSkydive watches your screen continuously and starts clicking
and typing while the model is still writing its answer. Move your mouse and it backs off;
press <kbd>Esc</kbd> <kbd>Esc</kbd> and it stops. It runs on open-weight models through
OpenRouter's free tier, or on Claude through a locally installed Claude Code CLI.

<p align="center"><a href="docs/demo-skyscanner.mp4"><img src="docs/demo-skyscanner.gif" width="860" alt="Demo: OpenSkydive searches Skyscanner for the cheapest direct flight from London to Malaysia"></a></p>

<p align="center"><sub><b>Demo</b> on a real site: <i>"On Skyscanner, find the cheapest direct one-way flight from London
to Malaysia leaving in the next week."</i> Claude Sonnet via the Claude Code CLI. It picks Malaysia, switches to one way and
direct, searches, opens the whole-week price view, closes a pop-up, waits for the live results and reports
Malaysia Airlines LHR→KUL, 24 Dec, £859, noting which days it checked live and which came from cached prices.
55 s, 32 actions, nothing booked. GIF at 2× speed; <a href="docs/demo-skyscanner.mp4">the MP4</a> is real time.</sub></p>

<p align="center"><a href="docs/captcha.mp4"><img src="docs/captcha.gif" width="420" alt="OpenSkydive passing a CAPTCHA-style test page: checkbox, tile selection, distorted text and a slider puzzle"></a></p>

<p align="center"><sub><b>A CAPTCHA-style test</b> (<code>bench/web/captcha.html</code>, our own page with new puzzles on
every load): tick the box, select every tile with a blue triangle, read distorted text, drag a slider into the gap.
Passed all four with no mistakes in 21.9 s. It's a test of seeing and precise pointing; on real sites, OpenSkydive
stops and tells you when it meets a bot check.</sub></p>

<table><tr>
<td width="46%" valign="top"><img src="docs/hud.png" alt="The pill in each state: ready, listening, thinking, paused, working, confirming, a question with answer options, and a final summary rendered from Markdown"></td>
<td valign="top">

**The pill.** A small black bar that shows what OpenSkydive is doing, with a Stop button.
Each state has its own glyph, so it never relies on colour alone:
ready ○ · listening (waveform) · thinking (spinner) · paused ‖ · working ● ·
confirm (red, *Esc cancels*) · question ? · done ✓.

When nothing is happening it shrinks to just its symbol and the Stop button, with no text.
It never repeats what you said. It grows only to ask you something (click an option
or type an answer) and to show the final summary, rendered from Markdown with clickable links.
Drag it anywhere and it remembers the spot. It never takes keyboard focus, except while you
type an answer.

</td></tr></table>

<p align="center"><img src="docs/app-run.png" width="32%" alt="The app's Run page"> <img src="docs/app-history.png" width="32%" alt="The app's History page"> <img src="docs/app-settings.png" width="32%" alt="The app's Settings page"></p>

<p align="center"><sub><b>The app</b> (<code>openskydive-app</code>): run requests, read past sessions, and change settings.
Black and white, in light or dark (or matching your desktop), saved as you go. Everyday settings are on
the Settings page; fine-tuning, safety, privacy, plugins and MCP are on Advanced. Changes apply straight away,
even mid-task (a new model or background mode starts a fresh session as soon as it's idle). Text meets WCAG AA contrast, control borders meet 3:1, every control has a keyboard focus ring and a screen-reader name, and Reduce motion applies to the app as well as the pill.</sub></p>

A real run on a sandbox display, using Claude Haiku via the Claude Code CLI. An `xmessage` dialog
offered Cancel / Later / Install update, and its exit code confirmed "Install update" was clicked.
The model flagged the click as consequential, so OpenSkydive paused for a cancellable countdown first.
(The "eyes graphic" is a leftover `xeyes` test window.)

```
$ openskydive --model claude-code:haiku "there's an update prompt on screen, install the update"
⚠ About to: Installs the pending system update the user requested, which may restart the machine  —  Esc to cancel
  ▸ {"a": "click", "x": 515, "y": 362, "target": "Install update button", "confirm": "Installs the pending system update…"}
✅ Clicked Install update; the update prompt has closed and the screen now shows only the eyes graphic, so the install appears to be running.

— 6.5s · 2 model calls · 1 actions · first-action latency median 1.42s · done
```

> ⚠️ OpenSkydive drives your **real** mouse and keyboard. Try it in the sandbox first (see [Quick start](#quick-start)).
> Keep <kbd>Esc</kbd> <kbd>Esc</kbd> in mind.

## Download

Get the app from [**Releases**](https://github.com/ReallyFloppyPenguin/OpenSkydive/releases/latest). No Python is needed.

| Your computer | Download |
|---|---|
| Windows 10 / 11 | `OpenSkydive-…-windows-x64-setup.exe`: installs for you only (no admin), adds it to the Start menu |
| macOS (Apple silicon) | `OpenSkydive-…-macos-arm64.dmg`: drag OpenSkydive to Applications |
| Linux: Debian, Ubuntu, Mint | `openskydive_…_amd64.deb`: `sudo apt install ./openskydive_…_amd64.deb`, then *OpenSkydive* in your menu |
| Linux: any distro | `OpenSkydive-…-linux-x64.AppImage`: `chmod +x` it and run it |

The `.zip` / `.tar.gz` files are the same app unpacked, for running without installing (the in-app updater uses them).
 The builds aren't signed yet, so the release notes explain the first-run prompts.
The first run walks you through it and offers a sample task: *"Star the openskydive repo on github"*.

## Quick start (from source)

Requirements: Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/) (or plain pip).
Linux needs an X11 session.

```bash
git clone https://github.com/ReallyFloppyPenguin/OpenSkydive && cd OpenSkydive
uv venv --python 3.12 --managed-python .venv     # uv's Python ships Tk (overlays, tests)
uv pip install -p .venv -e ".[ui]"               # text only: the core + the Qt HUD
# or ".[all]" to add voice (microphone + local Whisper)
```

The commands below use `.venv/bin/…`; on Windows that's `.venv\Scripts\…`
(e.g. `.venv\Scripts\openskydive.exe -i`).

Pick a model backend:

```bash
# A) open-weight models via OpenRouter (a free key gives 50 requests/day)
export OPENROUTER_API_KEY=sk-or-...
# B) Claude through the Claude Code CLI you're already logged into: no key, uses your plan
#    pass --model claude-code:haiku  (or claude-code:sonnet / claude-code:opus)
```

Try it in a sandbox first (Linux; on Windows/macOS start with a harmless request in a spare window):

```bash
Xephyr :7 -screen 1024x700 -ac -br &              # a nested X server in a window
DISPLAY=:7 xmessage -center -buttons "Cancel,Later,Install" "An update is available." &
.venv/bin/openskydive --display :7 --model claude-code:haiku "click Later on the update dialog"
```

Then on your desktop, either open the app:

```bash
.venv/bin/openskydive-app                             # Run · History · Settings
```

or use the terminal:

```bash
.venv/bin/openskydive --model claude-code:sonnet -i  # type requests, one per line
.venv/bin/openskydive --voice                         # speak them (local Whisper, or Omni hears the audio directly)
.venv/bin/openskydive --speed fastest "open a terminal and run uptime"
```

Settings you save in the app become the defaults for these flags; a flag you pass still wins.
The app also remembers its window, the page you were on, an unsent request and where you dragged the pill.

### Models and providers

Pick a provider and model in the app (Settings → Model), or pass `--model provider:model`:

| provider | `--model` example | key |
|---|---|---|
| Claude Code (your Claude login) | `claude-code:sonnet`, `claude-code:opus`, `claude-code:claude-haiku-5-5` | none |
| OpenRouter | `google/gemma-4-31b-it:free` (no prefix) | `OPENROUTER_API_KEY` |
| OpenAI · Anthropic API · Google Gemini · Groq · Mistral · Together AI · xAI | `openai:<model>`, `anthropic:claude-sonnet-5-5`, `gemini:<model>`, … | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, … |
| Ollama (local) | `ollama:qwen2.5vl:7b` | none |
| LM Studio (local) | `lmstudio:<model>` | none |
| Any OpenAI-compatible server (llama.cpp, vLLM, …) | `local:<model>` with `OPENSKYDIVE_LOCAL_URL=http://host:port/v1` | optional `LOCAL_API_KEY` |

The app lists each provider's or server's models for you (Refresh re-asks a local server) and saves keys in a file only
you can read. Use a model that accepts images: OpenSkydive works from screenshots.

| flag | meaning |
|---|---|
| `--model` | OpenRouter model id (default `google/gemma-4-31b-it:free`), or `claude-code:<haiku\|sonnet\|opus>` |
| `--fallbacks` | models OpenRouter routes to when the main one is rate-limited |
| `--mode dive\|classic` | the Skydive-style agent, or the screenshot-per-action baseline |
| `--speed default\|fastest` | trade frame size and settling time for speed |
| `--voice` | always-on microphone |
| `--voice-file X.wav` | feed a recording instead of the mic (tests, demos) |
| `--transcribe auto\|local\|remote\|off` | speech-to-text: local faster-whisper, an OpenRouter audio model, or none (raw audio to an audio model) |
| `--whisper-model` / `--caption-model` | Whisper sizes for the final transcript (default `base`) and live captions (default `tiny`) |
| `--language` | spoken language (default: auto-detect) |
| `--background` / `--memory` | Beta: work on a private background screen (Linux); remember facts about you |
| `--no-schedules` | don't run saved schedules in this session |
| `--transcript PATH` / `--no-transcript` | where the session transcript goes, or don't write one |
| `--guard-model` | second-stage safety reviewer (`''` to disable; rules and countdown still apply) |
| `--confirm-seconds` | length of the cancellable pause before consequential actions |
| `--trace DIR` | save every look (frame) and the actions taken |
| `--overlay` / `--no-overlay` | the HUD and click rings (default on; without PySide6 the Tk fallback is Linux-only) |
| `--display :N` | Linux: control another X display (sandbox) |

---

## Why

On 14 Dec 2026 OpenAI launched **Skydive** in the ChatGPT Mac app. It controls your computer by
voice "at human speed": 17× faster reaction time than its previous computer-use agent, and about
2 minutes instead of 11 per OSWorld task at similar accuracy. It's closed, Mac-only and limited to
paid tiers. OpenSkydive reproduces the *architecture* in the open, so the idea can be studied,
benchmarked and improved on any model.

## How it works, next to Skydive

| Skydive (from OpenAI's launch post and coverage) | OpenSkydive |
|---|---|
| **A live video feed** of the desktop replaces "take screenshot → send → act → take screenshot". The model sees the screen while actions run, and the passage of time. | `capture.py` grabs the screen continuously, keeps every frame that **changed** (exact byte comparison), and each look sends the **sequence of frames since the last look** with relative timestamps. A look always takes a fresh frame. |
| **Speech goes in as audio tokens**, and it starts on step 1 while you're still talking. | `audio.py` cuts speech at short pauses, so the first clause is sent while you keep talking. With an audio-capable model (NVIDIA Nemotron-3 Nano Omni) the raw WAV goes straight in. With any other model, `transcribe.py` runs local faster-whisper: live captions while you talk, a final transcript at each pause. |
| Shows what you said and keeps a **transcript and text summary** of the session, never screen images or audio. | Every session writes a Markdown transcript (what you typed or said, what OpenSkydive did and replied) to `~/.openskydive/transcripts/`. Screens and audio are never saved unless you pass `--trace`. |
| **17–26× faster** reaction time from a rebuilt real-time inference stack. | **Streamed action execution.** The model writes one JSON action per line, and each runs as soon as its line finishes streaming. The model plans *chunks* (fill a whole form in one reply) and only asks for a new look when the next step depends on an unseen screen. New input cancels the request in flight. |
| — | **Settle-aware waiting.** A `wait` ends as soon as the screen stops changing instead of sleeping blind. After every chunk, the agent waits until the result of its *last* action has painted. |
| Default / Fastest speed tiers. | `--speed default` / `--speed fastest` (smaller frames, fewer per look, instant cursor). |
| A floating control with on-screen overlays, circles and text replies. | `overlay_qt.py`: a small draggable pill (a glyph per state, the current action, Stop) that grows into a card for questions and the final Markdown summary, rings around click targets, and a red countdown for confirmations. It never takes focus and the rings are click-through. `overlay.py` is a Tk fallback. |
| Asks when it needs you. | An `ask` action shows the question on the pill with clickable options and a text box. You can also type the answer in the terminal (or say it). The agent waits for your answer instead of guessing. |
| **User input always wins.** Moving the mouse overrides; Esc twice stops. | Listeners separate your input from injected input. Your input pauses the agent until you've been idle for 1.5 s. <kbd>Esc</kbd><kbd>Esc</kbd> or the pill's Stop button stops the task within about 0.25 s, even while the model is still thinking (tested in `tests/e2e_sandbox.py`). |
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
   saw the old page and retyped the URL. OpenSkydive now waits for a significant change to begin after
   navigation-like actions. Changes under 0.2% of the screen (blinking caret, tab spinner) don't
   count, so pages with small animations still settle.
7. **Never click a browser's address bar to type a URL.** On `about:blank`, clicking and typing
   gives `chrome://blankhttps//…` every time; `ctrl+l` is exact. Adding that one rule to the prompt
   took the real-website suite from 16.3 s to 7.3 s mean in dive mode (single runs each).
8. **Older frames can be smaller.** Only the newest frame needs full resolution for pointing.
   Earlier frames are sent at half size, so they show motion while keeping time-to-first-token low.
9. **Use XTest for keyboard input.** pynput sends characters as synthetic `XSendEvent`s, which many apps
   ignore. OpenSkydive injects real key events and remaps a spare keycode for characters that aren't in the layout.
10. **A malformed action must not kill the task.** It's returned to the model as an error, and it retries.
11. **Your own UI must not count as screen activity.** The animated pill kept every "wait until the
    screen settles" running to its 4 s timeout on a real desktop (measured: 4.01 s per wait with the pill
    animating, 0.45 s without). The screen watcher now leaves the pill and click rings out of change
    detection. The same one-click task went from 15.1 s to 3.3 s.
12. **Check that a launcher actually opened before typing into it.** On a real desktop the Super key
    sometimes didn't open the app menu, and the app name was typed into the chat window that still
    had focus. After a launcher key the agent now waits for the screen to change; if nothing happens
    it stops and looks instead of typing.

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

**Latest, 18 Dec 2026** (claude-code:haiku, `--speed fastest`, the 8 local desktop and browser tasks, one run each):

| | dive (before) | dive (now) | classic (before) | classic (now) |
|---|---|---|---|---|
| success | 8/8 | 8/8 | 8/8 | 8/8 |
| mean time | 9.4 s | **7.1 s** | 13.7 s | 11.2 s |
| model calls | 28 | 27 | 67 | 66 |

Dive mode finishes the same tasks about 37% faster than the classic one-screenshot-per-action loop, with 60% fewer
model calls. What made both faster:

- **Faster settle detection.** The screen watcher normally grabs 4 to 6 frames a second. While the agent waits for
  the screen to settle, it grabs 25 a second, so "nothing has changed for 0.35 s" is noticed within about 40 ms
  instead of up to 250 ms. That saving applies on every look.
- **A warm model connection.** The Claude Code CLI takes about a second to start, and an HTTPS provider needs a
  handshake. Both now start when the session opens, not when the first request arrives.
- **Review during the countdown.** For guarded actions (Send, Submit, Buy), the safety reviewer runs during the
  3-second cancel countdown instead of before it.

The rest of this section is the earlier, fuller run (16 Dec, `--speed default`, also real websites and Sonnet).

16 Dec 2026, Linux (X11), one run per task per model, max 20 steps, `--speed default`. Times are wall-clock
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
| claude-code:sonnet | desktop | **dive** | 4/4 | 5.8 s | 9 | 1.38 s |
| claude-code:sonnet | desktop | **classic** | 4/4 | 10.3 s | 23 | 0.94 s |
| claude-code:sonnet | browser (local pages) | **dive** | 4/4 | 9.6 s | 15 | 1.31 s |
| claude-code:sonnet | browser (local pages) | **classic** | 4/4 | 13.8 s | 30 | 0.97 s |
| claude-code:sonnet | real websites | **dive** | 5/5 | 10.9 s | 23 | 1.11 s |
| claude-code:sonnet | real websites | **classic** | 5/5 | 10.7 s | 29 | 1.11 s |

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
| claude-code:sonnet | note | dive | ✓ | 6.6 | 2 | 3 | 2.7 / 3.2 / 0.5 s |
| claude-code:sonnet | note | classic | ✓ | 9.6 | 4 | 3 | 4.8 / 3.2 / 1.4 s |
| claude-code:sonnet | form | dive | ✓ | 8.5 | 3 | 7 | 4.1 / 3.4 / 0.9 s |
| claude-code:sonnet | form | classic | ✓ | 15.1 | 8 | 7 | 8.3 / 3.3 / 3.3 s |
| claude-code:sonnet | grid | dive | ✓ | 2.5 | 1 | 3 | 2.3 / 0.2 / 0.0 s |
| claude-code:sonnet | grid | classic | ✓ | 6.2 | 4 | 3 | 4.5 / 0.2 / 1.4 s |
| claude-code:sonnet | list | dive | ✓ | 5.4 | 3 | 6 | 4.1 / 0.2 / 1.0 s |
| claude-code:sonnet | list | classic | ✓ | 10.5 | 7 | 6 | 7.5 / 0.2 / 2.8 s |
| claude-code:sonnet | shop | dive | ✓ | 13.0 | 6 | 14 | 7.6 / 3.3 / 1.9 s |
| claude-code:sonnet | shop | classic | ✓ | 17.9 | 10 | 9 | 10.0 / 0.1 / 7.7 s |
| claude-code:sonnet | wiki | dive | ✓ | 12.1 | 4 | 9 | 5.3 / 5.4 / 1.2 s |
| claude-code:sonnet | wiki | classic | ✓ | 14.5 | 7 | 6 | 7.7 / 3.2 / 3.4 s |
| claude-code:sonnet | booking | dive | ✓ | 9.9 | 3 | 10 | 5.6 / 3.3 / 0.9 s |
| claude-code:sonnet | booking | classic | ✓ | 18.9 | 11 | 10 | 10.8 / 3.4 / 4.6 s |
| claude-code:sonnet | kanban | dive | ✓ | 3.5 | 2 | 1 | 2.7 / 0.1 / 0.5 s |
| claude-code:sonnet | kanban | classic | ✓ | 3.8 | 2 | 1 | 3.0 / 0.3 / 0.5 s |
| claude-code:sonnet | google | dive | ✓ | 24.7 | 10 | 19 | 12.1 / 8.2 / 4.1 s |
| claude-code:sonnet | google | classic | ✓ | 25.2 | 13 | 12 | 15.5 / 1.6 / 7.8 s |
| claude-code:sonnet | github | dive | ✓ | 6.5 | 3 | 4 | 4.4 / 1.3 / 0.7 s |
| claude-code:sonnet | github | classic | ✓ | 6.8 | 4 | 3 | 4.5 / 0.7 / 1.5 s |
| claude-code:sonnet | gh-issues | dive | ✓ | 8.7 | 3 | 4 | 3.9 / 3.9 / 0.8 s |
| claude-code:sonnet | gh-issues | classic | ✓ | 7.8 | 4 | 3 | 5.6 / 0.6 / 1.6 s |
| claude-code:sonnet | wikipedia | dive | ✓ | 8.7 | 4 | 5 | 5.4 / 1.7 / 1.4 s |
| claude-code:sonnet | wikipedia | classic | ✓ | 6.7 | 4 | 3 | 4.7 / 0.2 / 1.7 s |
| claude-code:sonnet | hn | dive | ✓ | 5.8 | 3 | 4 | 3.8 / 1.2 / 0.7 s |
| claude-code:sonnet | hn | classic | ✓ | 7.0 | 4 | 3 | 4.5 / 0.6 / 1.8 s |

</details>


**Reading it.** Both models solve all 13 tasks in both modes. At equal success rates, dive needs
**about half the model calls** (Haiku 46 vs 89, Sonnet 47 vs 82) and is faster overall
(Haiku 8.8 s vs 10.9 s mean, Sonnet 8.9 s vs 11.5 s). The gain is largest on multi-step UI work:
- the desktop suite is 20% faster on Haiku and 44% faster on Sonnet
- the local-browser suite is 29–30% faster
- the best single task is 2.7× faster (shop: 7.4 s vs 19.7 s)

That's because one reply can fill a whole form, and its actions run while the reply is still streaming. Short real-website
tasks (2–4 actions) leave less to batch, so the two modes come out close. Classic's first-action
latency is lower because it sends one frame per look, against dive's frame sequence.

**How this relates to Skydive's numbers.** OpenAI reports 17–26× faster *reaction time* and about 5×
faster OSWorld tasks (about 2 vs 11 minutes) than its own earlier computer use. OSWorld tasks are much
longer than these. OpenSkydive's classic baseline is also already a fast loop: a non-reasoning model,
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


## Check-ins, schedules and Beta features

**Check-ins.** For anything slow (a download, an install, a build, waiting for a reply), the agent doesn't sit in
a long wait. It says when it will look again and frees your screen meanwhile. The pill shows *Back at 14:05*.
Then it comes back with a fresh look:
`{"a":"later","in":600,"text":"see if the build passed"}`.

**Schedules.** Ask for something at a time or on repeat, such as *"every morning at 9, check my calendar"* or
*"check the inbox for a reply from Sam every hour"*. The agent saves it with
`{"a":"schedule","text":…,"at":"09:00","every":"day"}`. Schedules live in `~/.openskydive/schedule.json` and fire
while OpenSkydive is open (the app, or `openskydive -i`). You can see and remove them in Settings.

By default, a check-in or schedule that comes due while you're using the mouse or keyboard **waits until you've left
them alone for 30 seconds**, so it never grabs the computer from under you. A check-in only waits if you've used the
computer since it was set (just watching doesn't count), and a drifting pointer or a nudge of a few pixels isn't
counted as using it. You can turn this off in Settings
(*Don't start while I'm using the computer*). In background mode there's no need to wait.

**A face (optional).** Settings → The pill → *Face* swaps the status symbol for a tiny face. Pick its *Face style*:
six pixel faces (Classic, LED matrix, Big eyes, Dot eyes, Visor robot, Cat) or eight drawn ones (Soft, Line art, Orb,
Eyes only, Halo, Screen, Level bars, Text face). It blinks, leans and looks towards the mouse pointer (so it watches
where it's clicking), and its expression follows what's being said: happy when it's done, sad only when the summary
opens with a failure, curious when it asks, surprised, thinking, or alert during a confirmation. *Reduce motion*
keeps it still.

<p align="center"><a href="docs/demo-talk.mp4"><img src="docs/demo-talk.gif" width="640" alt="Demo: the user asks out loud for two blue mugs in the cart; OpenSkydive does it in a browser, with the pixel face on the pill listening, glancing towards the pointer, then answering out loud with a happy face"></a></p>

<p align="center"><sub><b>Talking back, with the pixel face</b>, a real run: the request is spoken (a synthetic voice played
in as the microphone), OpenSkydive does it in 16 s with Claude Sonnet, then says what it did. The strip under the
screen is the pill at 2×. The GIF is silent; <a href="docs/demo-talk.mp4"><b>the MP4 has sound</b></a>.</sub></p>

**Talking back (optional).** Settings → Voice → *Talk back when I speak*: when you speak a request, OpenSkydive
answers out loud (its updates, questions and the final summary), and the face's mouth moves with the words.
Typed requests stay silent, and speaking again cuts it off. The microphone ignores it while it talks.
CLI: `--talk-back`.

**Voices.** Settings → Voice → *Voice* has eleven, all running on your computer: five
[Piper](https://github.com/OHF-Voice/piper1-gpl) voices (US and British, about 60 MB each), five
[Kokoro](https://github.com/thewh1teagle/kokoro-onnx) voices (more natural; about 115 MB for all of them), and the
system voice. Each downloads once, the first time it's used; until then it uses the system voice.
CLI: `--tts-voice kokoro:af_heart`, `--tts-voice piper:en_GB-alan-medium`, `--tts-voice system`.

**"Hey Sky".** Settings → Voice → *Wake word*: it only responds to speech that starts with "Hey Sky" ("Hey Sky, open
my email"), or to whatever you say in the 8 seconds after a bare "Hey Sky". Everything else is ignored. It's detected on
your computer by the same Whisper model, and accepts the ways Whisper hears it ("Hey Skye", "Hi Sky", "Okay Sky").
With synthetic voices it caught 15 of 16 wake phrases and never fired on sentences without one ("The sky is blue
today", "Skip this song"). The pill says **Listening** only while you're actually talking (with the wake word: once
it has heard it). CLI: `--wake`.

**Keyboard shortcuts.** They work from any app while OpenSkydive runs, and you can change each one in Settings →
Keyboard shortcuts (click it, press the new keys; Backspace turns it off):

| Shortcut | Does |
|---|---|
| Ctrl+Alt+Space | Type a request: opens a box in the pill (mid-task, it sends a note to the agent) |
| Ctrl+Alt+V | Talk now: listens straight away, no "Hey Sky" needed |
| Ctrl+Alt+X | Stop the task |
| Ctrl+Alt+R | Resume the task you stopped |
| Ctrl+Alt+H | Hide the pill, or bring it back |

On macOS, Ctrl is Ctrl and Super is Cmd; they need the Accessibility permission OpenSkydive already asks for. On
Wayland, global shortcuts only work while an X11 app has focus. CLI: `--no-hotkeys`.

**Smooth mouse movement.** Settings → Speed: the pointer glides along a gentle curve to each target, easing in and
out, instead of jumping. It's easier to follow and adds about a quarter of a second per move. CLI: `--smooth`.

**The pill follows the cursor.** Settings → Advanced → The pill → *Follow the cursor*: the pill stays just below and
to the right of the mouse pointer, flipping sides near the screen edges and never sitting under the pointer.

**Progress and Resume.** For long multi-step work the pill shows a progress bar
(`{"a":"progress","value":0.4,"text":"2 of 5 files"}`), and a check-in counts down to its next look. After you press
Stop, the stop button turns into **▶ Resume** for a minute: it carries on where it left off.

**Beta** (Settings → Beta):

- **Background mode** (Linux). OpenSkydive works on its own invisible screen (Xvfb) with its own browser, so you keep
  your mouse, keyboard and screen. The Run page shows a live preview of the
  background screen. Its browser profile is separate and persistent: use *Sign in to the background browser* once
  for sites it should use while signed in. The pill is hidden in background mode unless you turn on *Show the pill
in background mode*. Esc Esc can't reach that screen, so use Stop. Needs `xvfb` and Chrome,
  Chromium or Firefox. CLI: `--background`.
- **Memory.** The agent learns lasting facts about you (your name, the apps and sites you use, preferences) with
  `{"a":"remember","text":…}`, and reads them at the start of each session. They're kept only on your computer,
  in `~/.openskydive/memory.md`. You can view, edit or clear them in Settings. Anything that looks like a password, code,
  key or card number is refused. CLI: `--memory`.
- **Windows.** The agent can show results in a window of its own: a table of prices, a chart, a summary to keep on
  screen. It writes the content in Python (`{"a":"window","id":"…","title":"…","python":"win.table(rows)"}`) with
  helpers for Markdown, tables, images and any PySide6 widget. The window has the app's frame, icon, background and
  fonts and follows the theme. Each runs in its own process; if the code fails, the error goes back to the agent
  to fix. Code that could change files, run programs or go online waits through the usual countdown and review.
  CLI: `--windows`. [More](docs/guide/windows.md).
- **Camera.** The agent can look through your webcam when it helps ("what am I holding up?", "read the code on this
  card"): `{"a":"camera"}` adds one picture to its next look. The camera opens only when asked and closes 20 seconds
  later; pictures are never saved. *Which camera* takes a number, or a video file for testing. In a test with a
  generated video of a card reading "CODE 4271", Claude Haiku read it back in 3.0 s. CLI: `--camera`.
  [More](docs/guide/camera.md).

<p align="center"><img src="docs/app-window.png" width="460" alt="A window made by OpenSkydive: a table of the four largest planets with their diameters"></p>

<p align="center"><sub><b>A window the agent made</b> for <i>"Show me a window with a table of the four largest
planets and their diameters"</i> (Claude Haiku, 3.5 s, one action).</sub></p>

## MCP

OpenSkydive speaks [MCP](https://modelcontextprotocol.io) both ways.

**It can use MCP servers.** Settings → Advanced → MCP → *Edit*, and paste the `mcpServers` JSON that Claude Desktop or
Cursor use:

```json
{ "mcpServers": { "github": { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"],
                              "env": { "GITHUB_PERSONAL_ACCESS_TOKEN": "…" } } } }
```

The servers start with each task, and their tools are listed next to clicking and typing; the agent calls one with
`{"a":"mcp","server":"github","tool":"search_repositories","args":{…}}`. Add `"disabled": true` to switch one off;
`--no-mcp` skips them all. Local (stdio) servers are supported.

**Other agents can use it.** `openskydive mcp` is an MCP server with `run_task(task)` (does it on your screen and
returns the summary) and `screenshot()`:

```bash
claude mcp add openskydive -- openskydive mcp
```

Both sides were tested against the official MCP Python SDK: our client with an SDK-built server, and the SDK's client
with ours. [More](docs/guide/mcp.md).

## Plugins

A plugin gives the agent a new action: look something up, call an API, drive an app through its own CLI. It's one
Python file in `~/.openskydive/plugins/` (Settings → Plugins → *Open folder*; *Add example* writes a dice roller):

```python
NAME = "Weather"
DESCRIPTION = "Look up the weather for a city."

from openskydive.plugins import action

@action("weather", example='{"a":"weather","city":"Paris"}', help="current weather for a city")
def weather(args, ctx):
    import urllib.request
    with urllib.request.urlopen(f"https://wttr.in/{args.get('city', '')}?format=3", timeout=10) as r:
        return r.read().decode()             # goes back to the model at its next look

RULES = "Use weather instead of opening a weather website."      # optional, added to the prompt
```

`ctx.say(text)` and `ctx.progress(value, text)` update the pill. Plugins are **off until you switch each one on** in
Settings, because a plugin runs with your permissions. Their names and descriptions are read without running them.
Packages can offer plugins through the `openskydive.plugins` entry-point group. CLI: `--no-plugins` skips them all.

## Updates

The app checks GitHub for a new release once a day (Settings → Updates; you can turn that off) and shows
*Update available* in the sidebar. For the downloaded app, **Install** fetches the build for your computer and
checks it against the release's `SHA256SUMS.txt`. It then swaps it in and restarts. If the swap fails, the old
version stays. The AppImage and the `.deb` can't replace themselves, so for those *Install* opens the release
page to download the new one. From a source checkout, it runs `git pull --ff-only`. To publish a release, bump
`openskydive/__init__.py`, then tag: `git tag v0.3.0 && git push --tags`. The release workflow builds and
smoke-tests all three platforms (including installing each installer), then publishes them with checksums.

## Platforms

| | Linux (X11) | Windows 10/11 | macOS 12+ |
|---|---|---|---|
| screen capture | mss | mss (DPI-aware) | mss (Retina: frames mapped to points) |
| mouse | pynput → XTest | pynput → SendInput | pynput → Quartz events |
| keyboard | XTest, any character (spare-keycode remap) | SendInput Unicode | CGEvent Unicode |
| you take over / <kbd>Esc</kbd><kbd>Esc</kbd> | ✓ | ✓ | ✓ (needs Input Monitoring) |
| voice | sounddevice or arecord | sounddevice | sounddevice |
| HUD (Qt) | ✓ | ✓ (not yet tried on real hardware) | ✓ (not yet tried on real hardware) |
| shortcuts the model is told to use | ctrl, super | ctrl, win | **cmd**, cmd+space |
| CI | unit + smoke + full e2e (Xvfb) | unit + smoke | unit + smoke |
| benchmarks (`bench/run.py`) | ✓ (Xephyr sandbox) | – | – |

The **smoke test** (`tests/smoke_platform.py`) runs on every OS in CI. It opens a real window,
checks that the screen capture shows it at the coordinates the OS reports, then clicks into a
text field, types mixed text (including non-ASCII on Windows/macOS), and replaces it with the native
select-all shortcut. Unicode typing on Linux is verified in Chrome (`Hello, Wörld! — naïve ✓ 日本`
arrives exactly).

Wayland: OpenSkydive needs X11 (or apps running under XWayland). Native Wayland would need portal-based
capture and input; it's on the roadmap.

**macOS permissions.** Give your terminal (or the Python that runs OpenSkydive) these three permissions in
System Settings → Privacy & Security: **Screen Recording** (to see), **Accessibility** (to click and type),
and **Input Monitoring** (to notice when you take over). Restart the terminal afterwards.

## Run the tests and benchmarks

```bash
.venv/bin/python -m pytest -q tests                        # parser, guard, frame sampling, VAD, platform
.venv/bin/python tests/smoke_platform.py                    # real capture + mouse + keyboard on this OS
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
any action that sends, buys or deletes. `heard` is used for transcribed speech. Depending on settings:
`ask`, `progress`, `later`, `schedule`, `remember`, `mcp` (a tool on an MCP server), `window` (Beta), `camera` (Beta),
and any plugin's actions.

## Layout

```
openskydive/capture.py   continuous capture, exact change detection, fresh grabs, settle detection
openskydive/model.py     OpenRouter streaming client (with fallbacks), Claude Code CLI backend,
                      incremental JSON-action parser, per-model coordinate convention
openskydive/agent.py     dive / classic loop, prompt, history, interruption, settle-aware waits
openskydive/actions.py   mouse, XTest keyboard (Linux), user override, Esc Esc
openskydive/platform.py  per-OS keyboard backend, desktop description, shortcuts, permission checks
openskydive/guard.py     blocklist, consequential-action rules, LLM reviewer, countdown
openskydive/overlay_qt.py the pill (PySide6): light/dark, state glyphs, questions, scrolling Markdown summaries,
                      progress bar, Stop / Resume, click rings
openskydive/app.py       the desktop app: Run, History, Settings
openskydive/config.py    saved settings (~/.openskydive/config.json), shared by the app, CLI and pill
openskydive/live.py      settings apply as soon as they change, also in a running session
openskydive/hotkeys.py   global keyboard shortcuts (type, talk, stop, resume, show/hide the pill)
openskydive/faces.py     the pill's face styles: six pixel faces and eight drawn ones
openskydive/ui_style.py  monochrome palette + bundled Inter font (assets/fonts, SIL OFL)
openskydive/overlay.py   HUD client + Tk fallback HUD
openskydive/audio.py     microphone (sounddevice / arecord / WAV file) + VAD segmentation, partials
openskydive/transcribe.py local faster-whisper / remote ASR, caption + final pipeline, "Hey Sky" wake word
openskydive/transcript.py the Markdown session transcript
openskydive/cli.py       the `openskydive` command
openskydive/tts.py       talking back (Piper, Kokoro or the system voice), lip-sync levels for the face
openskydive/plugins.py   plugin discovery (without running them), loading, the action registry
openskydive/memory.py    Beta memory (~/.openskydive/memory.md)
openskydive/schedule.py  check-ins and schedules (~/.openskydive/schedule.json), "are you using the computer"
openskydive/background.py Beta background screen (Xvfb + its own browser profile)
openskydive/update.py    release check, verified download, swap-and-restart
openskydive/mcp.py       MCP client (tools from servers in Settings) and the `openskydive mcp` server
openskydive/window.py    Beta windows: the agent's Python in a themed window of its own
openskydive/camera.py    Beta camera: one webcam picture on request (OpenCV)
bench/run.py          desktop / browser / real-site benchmark, dive vs classic
bench/report.py       result JSON → markdown tables
bench/web/            the local browser task pages
docs/guide/            the guide (also on the website)
packaging/            PyInstaller entry point, build script, and the installers (.exe, .dmg, .deb, .AppImage)
tests/                unit tests, per-OS smoke test, sandbox end-to-end test
.github/workflows/    CI on Linux, Windows and macOS
```

## Limitations and roadmap

- Linux needs X11 (or XWayland apps); native Wayland needs a portal-based capture and input path.
- The benchmark suites run on Linux only (they use a Xephyr sandbox). Windows and macOS are covered by
  CI unit and smoke tests, but haven't been benchmarked with a live model yet.
- The Qt HUD has been checked on Linux (X11, with and without a compositor) and renders headless in tests;
  it hasn't been tried on real Windows/macOS desktops yet. Without a compositor (plain X11) it falls back
  to shape masks: still rounded, but no soft shadow.
- No native video model yet. Frames are sampled, so very fast animations can be missed between looks.
- Voice was tested end to end with synthesized speech (piper TTS → `--voice-file`): a two-part spoken request
  ("There is a dialog on the screen." … "Press the button that says later.") was transcribed by local Whisper
  and carried out. On a busy CPU (load average 6–10 from other work) the final transcript took 5–12 s after the pause with `base`;
  that hasn't been measured on an idle machine yet. Use `--whisper-model tiny.en` on slow hardware. Live tests against Nemotron Omni
  (audio in, no transcription) ran into free-tier rate limits.
- Open-weight results are from an earlier harness version: re-run `bench/run.py` with an OpenRouter model on the final code.
- Open-weight free endpoints are often rate-limited upstream; `--fallbacks` helps.
- Next steps:
  - accessibility-tree (AT-SPI) hints to complement pixels
  - a persistent warm session per open model (like the Claude CLI backend)
  - native Wayland support
  - a larger task suite

## OpenSkydive vs Skydive vs Freefall

| | OpenSkydive | OpenAI Skydive | Freefall |
|---|---|---|---|
| Open source | Yes (MIT) | No | Yes (MIT) |
| Platforms | Windows, macOS (Apple silicon), Linux (X11) | OpenAI's desktop app | macOS 14+ (Apple silicon); Windows and Linux in preview |
| Models | Claude (API or Claude Code login), OpenRouter, Ollama, LM Studio, any OpenAI-compatible server | OpenAI's own | OpenAI, Anthropic, Gemini, OpenRouter, Ollama and others |
| How it sees the screen | Continuous capture; every changed frame since the last look, timestamped | Live video feed | Changed frames, downscaled and timestamped; optional accessibility element list |
| Acts while the model is still writing | Yes, one action per streamed line | Yes | Yes, one command per streamed line |
| Voice | Local Whisper, or audio straight into audio-capable models | Yes | Yes (cloud or on-device speech-to-text) |
| Installers | `.exe`, `.dmg`, `.deb`, `.AppImage` | — | `.app`, `.msi` and `.AppImage` (previews) |
| Extras | Plugins, check-ins and schedules, background mode, memory, light/dark | — | MCP server, a no-model path for instant commands |

**Speed.** Both projects stream actions out of the model, so most of the time is the model's. These figures come from
different machines, models and measurements, so treat them as a rough guide, not a race result:

| | OpenSkydive | Freefall (its README) |
|---|---|---|
| Time to the first action of a step, with a real model | **0.7 s** median (classic mode) and 1.1 s (dive mode, whose first reply plans more), from the look to the action running, with Claude Haiku via Claude Code, measured on 8 real desktop and browser tasks | **1.2 s** (typing) and 1.7 s (clicking) median, from releasing the talk keys to the action, on an M1 Pro with a simulated app that acknowledges in 20 ms |
| A whole task | 7.1 s mean over 8 desktop and browser tasks (8/8 done), see [Benchmarks](#benchmarks) | Not published |
| Commands that need no model ("scroll down") | Go through the model | About 23 ms (a local fast path) |

Freefall's figures are from [its README](https://github.com/walidboulanouar/freefall) (17 Dec 2026). We didn't run
Freefall ourselves: its Linux build is a preview, and our benchmark machine is Linux.

## FAQ

### What is OpenSkydive?
An open-source AI agent that uses your computer for you. You type or say what you want ("find the cheapest direct
flight to Malaysia next week"), and it watches the screen and moves the mouse and keyboard to do it, telling you what
it's doing in a small floating pill.

### Is OpenSkydive a free alternative to OpenAI Skydive?
Yes. It's MIT-licensed, it copies Skydive's main ideas (continuous screen video, acting while the model is still
answering, voice, Esc Esc to stop, confirmation before risky actions), and it runs on free OpenRouter models or local
models through Ollama or LM Studio. See [How it works, next to Skydive](#how-it-works-next-to-skydive).

### Which AI models does it work with?
Claude (with an Anthropic key, or the login of a locally installed Claude Code CLI), any model on OpenRouter, local
models through Ollama or LM Studio, and any OpenAI-compatible server. It needs a model that can read images.

### Can it run fully offline with a local model?
Yes: point it at Ollama or LM Studio with a vision model, and speech is transcribed locally with Whisper. Small local
models are slower and less accurate than Claude or large hosted models.

### Does it work on Windows, macOS and Linux?
Yes. Windows 10 and 11, macOS on Apple silicon, and Linux on X11 (Wayland apps work through XWayland). Download the
`.exe`, `.dmg`, `.deb` or `.AppImage` from [Releases](https://github.com/ReallyFloppyPenguin/OpenSkydive/releases/latest).

### Is it safe to let an AI control my computer?
It's built so you stay in charge. Moving your mouse pauses it, <kbd>Esc</kbd> <kbd>Esc</kbd> or Stop halts it in about a
quarter of a second, and actions like Send, Submit, Buy or Delete wait through a 3-second countdown you can cancel.
A blocklist refuses destructive commands, and text on the screen is treated as data, never as instructions.
Still, watch it on anything important.

### Does it record my screen or voice?
No. Frames go to the model you chose and are not saved. Audio is transcribed and dropped. Each session keeps a text
transcript (what you asked, what it did) on your computer only.

### How fast is it?
On the 8 benchmark tasks it finishes in 7.1 s on average, with the first action of each step about 0.7 to 1.1 s
after it looks. That's about 37% faster than the classic screenshot-per-action approach. See [Benchmarks](#benchmarks).

### Does it support MCP?
Yes, both ways. Add MCP servers in Settings → Advanced → MCP (the same JSON as Claude Desktop or Cursor) and the agent
can call their tools. And `openskydive mcp` lets Claude Code, Cursor or Claude Desktop ask OpenSkydive to do things on
your screen. See [MCP](#mcp).

### Can I add my own actions?
Yes, with [plugins](#plugins): one Python file adds an action, such as calling an API.

### Can it work in the background while I use my computer?
On Linux, yes (Beta): it works on its own invisible screen and browser, and you keep yours. It can also check back later,
or run things on a schedule.

## Disclaimer

OpenSkydive is an independent project. It isn't affiliated with or endorsed by OpenAI.
"Skydive" is used only to describe the system this project is modelled on.

## License

MIT

The bundled Inter font (`openskydive/assets/fonts`) is © The Inter Project Authors, under the SIL Open Font License 1.1.

## Contributors

Thanks to everyone who has helped build OpenSkydive. [Contribute](https://github.com/ReallyFloppyPenguin/OpenSkydive/pulls),
[report a bug or ask for a feature](https://github.com/ReallyFloppyPenguin/OpenSkydive/issues/new/choose).

<a href="https://github.com/ReallyFloppyPenguin/OpenSkydive/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=ReallyFloppyPenguin/OpenSkydive" alt="Contributors to OpenSkydive">
</a>
