# Keyboard shortcuts

These work from any app while OpenSkydive is running (the app is open, or `openskydive -i` in a terminal).

| Action | Default | What it does |
|---|---|---|
| Type a request | Ctrl+Alt+Space | Opens a box in the pill. Type what to do and press Enter; Esc closes it. During a task, what you type goes to the agent as a note ("use the second result") |
| Talk now | Ctrl+Alt+V | Starts listening straight away, without saying "Hey Sky". Needs voice to be on |
| Stop | Ctrl+Alt+X | Stops the task that's running. Same as the pill's Stop button, or pressing Esc twice |
| Resume | Ctrl+Alt+R | Carries on with the task you stopped |
| Show or hide the pill | Ctrl+Alt+H | Hides the pill, or brings it back |

## Changing them

Settings → **Keyboard shortcuts**. Click a shortcut, then press the new keys. **Esc** cancels and **Backspace**
turns that shortcut off. **Reset** puts all of them back to the defaults. Changes are saved in
`~/.openskydive/config.json` and work straight away, also in a session that's already running.

A shortcut needs Ctrl, Alt or Super (Cmd on a Mac), so it never fires while you're typing; F1–F20 may also be used on
their own. If two actions get the same keys, the second one is turned off and its row says why.

The agent's own typing never triggers a shortcut.

## Platforms

- **Windows:** works as is.
- **macOS:** needs the Accessibility permission, the same one OpenSkydive uses to control the Mac. Super is Cmd and
  Alt is Option.
- **Linux (X11):** works as is.
- **Linux (Wayland):** global shortcuts only fire while an X11 app has focus. You can also add a shortcut in your
  desktop's own keyboard settings that runs a command such as `openskydive "check my email"`.
- **Background mode:** shortcuts are off for now, because the session's input belongs to the private screen.

From the command line, `--no-hotkeys` turns them off for that session.
