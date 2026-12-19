# Settings

Changes save and apply straight away, even while it's working on a task: the pill, the mouse, the voice, safety,
plugins, MCP servers and the rest switch over within half a second. Changing the model, the transcription model,
*Show the pill* or background mode starts a fresh session, right away if it's idle, or as soon as the current task
finishes. **Settings** has what most people change; **Advanced** (Ctrl+4) has the rest.

## Settings

| Section | Setting | What it does |
|---|---|---|
| Model | Provider, Model | Which AI drives it. See [Getting started](getting-started.md#pick-a-model) |
| Speed | Speed | *Fastest* sends smaller frames and waits less between steps |
| | Smooth mouse movement | The pointer glides to each target like a person's would, instead of jumping (about a quarter of a second per move) |
| Voice | Listen when the app opens | Start listening right away. The pill opens with the app either way |
| | Talk back when I speak | Answer out loud when you asked by voice |
| | Voice | Which voice it talks with. See [Voices](voice.md#voices) |
| | Wake word: "Hey Sky" | Only respond after "Hey Sky" |
| Appearance | Theme | Match system, Light or Dark |
| The pill | Show the pill, Face, Face style, Reduce motion | See [The pill](pill.md) |
| Keyboard shortcuts | Type a request, Talk now, Stop, Resume, Show or hide the pill | Global shortcuts. See [Keyboard shortcuts](shortcuts.md) |
| Beta | Background mode, Memory, Schedules, Windows, Camera, … | See [Beta](beta.md), [Windows](windows.md), [Camera](camera.md) |
| Updates | Check for updates | Once a day; *Install* updates in place |

## Advanced

| Section | Setting | What it does |
|---|---|---|
| Agent | Mode | *Dive* plans several actions at once while watching the screen. *Classic* takes one screenshot per action (slower; for comparison) |
| Voice recognition | Transcription accuracy | Bigger Whisper models are more accurate but slower |
| | Pause before sending | How long you can pause mid-sentence |
| | Language | A language code such as `en` or `de`, or empty to detect it |
| The pill | Follow the cursor | The pill stays next to the mouse pointer |
| | Remember where I put it, Pill position | Where the pill appears |
| Safety | Pause before sending or deleting | The countdown length. See [Safety](safety.md) |
| | Second-opinion check | A second model reviews risky actions |
| Privacy | Keep transcripts | A text record of each session, shown in History |
| Plugins | | See [Plugins](plugins.md) |
| MCP | MCP servers, Use OpenSkydive from other agents | See [MCP](mcp.md) |

Settings are stored in `~/.openskydive/config.json`.
