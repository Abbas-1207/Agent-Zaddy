# Troubleshooting

**It clicks in the wrong place.** Try a stronger model (Claude Sonnet, or a large model on OpenRouter). Small local
models often misjudge positions. On a screen with scaling (HiDPI), make sure you're running the latest version.

**It doesn't hear me.** Check the right microphone is the system default. The pill should say *Listening* while you
talk. With the wake word on, start with "Hey Sky". If it cuts you off mid-sentence, set *Pause before sending* to
Long (Settings → Advanced → Voice recognition).

**It doesn't answer out loud.** *Talk back* only answers requests you spoke. The first time, it downloads the voice
(60 to 115 MB) and uses the system voice meanwhile. On Linux, install `speech-dispatcher` or `espeak-ng` for a system
voice.

**macOS: it can't see or click.** Allow Screen Recording and Accessibility for OpenSkydive in System Settings →
Privacy & Security, then restart it.

**Linux on Wayland: it can't see other apps.** OpenSkydive needs X11. Log in to an X11 session, or run apps through
XWayland.

**An MCP server doesn't show up.** Check the command runs in a terminal. The agent's log (Run page, or the terminal)
prints `MCP: <server> (N tools)` at the start of each task, or the error.

**The camera doesn't open.** Close other apps that use it. Try `1` in *Which camera*. On macOS, allow Camera for
OpenSkydive.

**Still stuck?** [Open an issue](https://github.com/ReallyFloppyPenguin/OpenSkydive/issues/new/choose). Include your
system and the end of the transcript (History → the session).
