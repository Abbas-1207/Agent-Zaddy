Download the installer for your computer. The first run walks you through it.

| Your computer | File |
|---|---|
| Windows 10 / 11 (64-bit) | `OpenDive-…-windows-x64-setup.exe`: run it (installs for you only, no admin needed) |
| macOS (Apple silicon) | `OpenDive-…-macos-arm64.dmg`: open it, drag **OpenDive** to Applications, then right-click → Open the first time |
| Debian, Ubuntu, Mint | `opendive_…_amd64.deb`: `sudo apt install ./opendive_…_amd64.deb` |
| Any Linux (x64, X11) | `OpenDive-…-linux-x64.AppImage`: `chmod +x` it, then run it |

The `.zip` and `.tar.gz` files hold the same app, unpacked, if you'd rather not install it.

**First-run notes**
- The builds aren't signed yet. Windows SmartScreen may say "unrecognized app": click *More info → Run anyway*. On macOS, right-click → Open, or run `xattr -dr com.apple.quarantine OpenDive.app`.
- macOS needs **Screen Recording** and **Accessibility** permission for OpenDive (System Settings → Privacy & Security).
- Choose a model in Settings: an OpenRouter key, the Claude Code CLI (`claude` on your PATH), or a local server such as Ollama or LM Studio.
- Voice is included. On Linux it uses PortAudio (`libportaudio2`), or `arecord` if PortAudio is missing.
- The same binary is also the command-line tool: `OpenDive cli "open the calendar"`.

See the [README](https://github.com/ReallyFloppyPenguin/OpenDive#readme) for everything else.
