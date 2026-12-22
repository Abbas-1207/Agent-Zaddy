# AGENT ZADDY

A Windows desktop assistant with a floating Dynamic Island, local vision and an optional **Hey Zaddy** wake phrase.

[Windows setup and proof checklist](RESUME.md) · [28 skills and examples](docs/skills.md) · [Island screenshots](docs/island/states.png)

Window 3 is ready for supervised Windows testing. The launch regression was reproduced with simulated foreground windows. Live Windows focus, Chrome, speech and Qwen still need the [real-PC checks](RESUME.md#real-pc-checklist).

- Open the desktop app with `agent-zaddy-app`. Type `/skills` for the router.
- Try `Open Notepad and type exactly once: The blue kite flew over the river.` with a blank document. Zaddy checks the foreground app and reads the editor back.
- Try `@budget 100,-20 || @translate Say good morning in Tanglish` for two independent tasks. Only one task controls the desktop.
- The default model is local Ollama `qwen2.5vl:7b` with a 16,384-token context. No key is needed.
- Use **Ctrl+Alt+X**, double **Esc**, or **Stop** to interrupt work. Use **Ctrl+Alt+R** to request a checked resume. **Ctrl+Alt+H** hides or shows the island.
- Protected actions require a fresh **Approve once** on the Qt island. Denial, timeout and missing approval cancel the action.
- Keep private files, sensitive tabs and payment accounts out of tests. Screen traces and transcripts can capture visible data.

[Original source](https://github.com/ReallyFloppyPenguin/UltraDive/tree/ac121b5b7ab029206ac325258e4fcb52dc4584d5) · [MIT license](LICENSE)
