<!-- Thanks for contributing to OpenSkydive! Keep what applies, delete the rest. -->

## What and why

<!-- What does this change, and what problem does it solve? Link an issue if there is one. -->

## How it works

<!-- The approach in a few bullets: new flags, settings, modules, or behaviour users will notice. -->

## Tested

<!-- What you ran, on what. Real numbers are welcome: task, model, time, model calls. -->

- OS / desktop:  <!-- e.g. Ubuntu 24.04 X11, Fedora Plasma 6 Wayland, Windows 11, macOS 15 -->
- Model(s):  <!-- e.g. claude-code:haiku, an OpenRouter id, a local server -->
- [ ] `pytest tests` passes
- [ ] Tried it end to end (a sandbox display such as Xephyr, or a real desktop), not only unit tests
- [ ] If it touches the agent loop, capture or speed: `bench/run.py` before and after (paste the summary table)

## Safety

OpenSkydive drives a real mouse and keyboard, so please check:

- [ ] Stop still works: the pill's Stop button and Esc Esc
- [ ] The confirmation countdown (and Esc to cancel) still guards Send / Submit / Buy-style actions
- [ ] Taking over the mouse or keyboard still pauses the agent, or the PR says where it doesn't
- [ ] Nothing new leaves the machine without the user choosing it (screens, audio, keys, transcripts)
- [ ] No API keys, personal details or real-screen captures in code, tests, screenshots or videos

## Docs and UI

- [ ] README updated (flags, settings, platform notes, limitations)
- [ ] Screenshots or a short clip for visible changes to the pill or the app

## Notes for the reviewer

<!-- Known limits, follow-ups, anything you'd like a second opinion on. -->
