Download the file for your computer, unpack it, and open **OpenDive**. The first run walks you through it.

| Your computer | File |
|---|---|
| Windows 10 / 11 (64-bit) | `OpenDive-…-windows-x64.zip`: unzip, then run `OpenDive\OpenDive.exe` |
| macOS (Apple silicon) | `OpenDive-…-macos-arm64.zip`: unzip, then right-click **OpenDive.app** → Open the first time |
| Linux (x64, X11) | `OpenDive-…-linux-x64.tar.gz`: `tar xf` it, then run `OpenDive/OpenDive` |

**First-run notes**
- The builds aren't signed yet. Windows SmartScreen may say "unrecognized app": click *More info → Run anyway*. On macOS, right-click → Open, or run `xattr -dr com.apple.quarantine OpenDive.app`.
- macOS needs **Screen Recording** and **Accessibility** permission for OpenDive (System Settings → Privacy & Security).
- Choose a model in Settings: an OpenRouter key, the Claude Code CLI (`claude` on your PATH), or a local server such as Ollama or LM Studio.
- Voice is included. On Linux it uses PortAudio (`libportaudio2`), or `arecord` if PortAudio is missing.
- The same binary is also the command-line tool: `OpenDive cli "open the calendar"`.

See the [README](https://github.com/ReallyFloppyPenguin/OpenDive#readme) for everything else.
