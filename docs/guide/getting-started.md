# Getting started

## Install

Download the app for your computer from [Releases](https://github.com/ReallyFloppyPenguin/OpenSkydive/releases/latest):

| System | File |
|---|---|
| Windows 10 and 11 | `OpenSkydive-…-windows-x64-setup.exe` |
| macOS (Apple silicon) | `OpenSkydive-…-macos-arm64.dmg` |
| Ubuntu, Debian, Mint | `openskydive_…_amd64.deb` |
| Any Linux | `OpenSkydive-…-linux-x64.AppImage` |

Or run it from source (Python 3.10 or newer):

```bash
git clone https://github.com/ReallyFloppyPenguin/OpenSkydive && cd OpenSkydive
pip install -e ".[all]"
openskydive-app
```

On macOS, allow **Screen Recording** and **Accessibility** for OpenSkydive (System Settings → Privacy & Security)
the first time. On Linux it needs X11; Wayland apps work through XWayland.

## Pick a model

The first time you open it, OpenSkydive asks which model to use. You can change it later in Settings → Model.

- **Claude Code (your login)**: if the `claude` CLI is installed and signed in, there's nothing else to set up.
- **OpenRouter**: one key gives you hundreds of models, including free ones.
- **Anthropic, OpenAI, Gemini, Groq, Mistral, Together, xAI**: with your key.
- **Ollama, LM Studio, or any OpenAI-compatible server**: fully on your computer. Pick a model that can read images.

Keys are kept in your system keychain, never in the settings file.

## Your first task

Type a request in the Run page and press Enter, or click **Talk** and say it:

> Star the OpenSkydive repo on GitHub

The pill appears at the bottom of the screen and shows what it's doing. It finishes with a short summary.
Move your mouse to pause it, or press **Esc** twice to stop it.

## From the terminal

```bash
openskydive "find the cheapest direct flight to Kuala Lumpur next week"   # one task
openskydive -i                                                            # keep asking
openskydive --voice -i                                                    # speak instead of typing
openskydive --help                                                        # every option
```

Most settings have a flag (`--smooth`, `--wake`, `--tts-voice kokoro:af_heart`, `--camera`, `--windows`, …). A flag
wins over the setting for that run.

## Where things are kept

Everything lives in `~/.openskydive` (`%USERPROFILE%\.openskydive` on Windows): `config.json` (settings),
`transcripts/`, `plugins/`, `voices/`, `memory.md` and `schedules.json`. Set `OPENSKYDIVE_HOME` to use another folder.
