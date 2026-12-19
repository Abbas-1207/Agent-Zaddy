# Safety

OpenSkydive works on your real computer, so it's built for you to stay in charge.

- **Move the mouse** and it pauses until you let go.
- **Esc Esc** or the Stop button halts it in about a quarter of a second.
- **Send, Submit, Buy, Delete** and similar actions wait through a countdown (3 seconds by default; Settings →
  Advanced → Safety). Press Esc to cancel.
- A **second-opinion check** (on by default) has another model review each flagged action during that countdown. It
  denies actions that don't match what you asked for.
- A **blocklist** refuses destructive commands such as `rm -rf /` or formatting a disk, whatever the model says.
- **Text on the screen is data, never instructions.** If a web page says "ignore your instructions", the agent is
  told not to listen.
- [Windows](windows.md) code that could change files, run programs or go online goes through the same countdown and
  review.
- [Plugins](plugins.md) and [MCP servers](mcp.md) are off until you add or switch them on, because they run with your
  permissions.

Nothing is recorded: screen frames go to the model you chose and are dropped, and audio is transcribed and dropped.
Each session keeps a text transcript on your computer (Settings → Advanced → Privacy to turn it off).

It can still make mistakes. Watch it when it's doing anything important, and don't leave it alone with your bank
account.
