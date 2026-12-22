# AGENT ZADDY

A Windows desktop assistant with local vision, text commands and an optional **Hey Zaddy** wake phrase.

**Window 2 is ready for supervised testing.** See [RESUME.md](RESUME.md) for Windows setup, test cases, limitations and the prior baseline.

- The default model is Ollama `qwen2.5vl:7b` with a 16,384-token context. It needs no API key.
- The Windows input path checks the foreground process and focused control before typing. Try a blank, disposable Notepad document first.
- The approval card offers **Deny** and a one-time **Approve** choice. There is no automatic approval. Use **Stop**, **Ctrl+Alt+X** or double **Esc** to interrupt a task.
- Start the desktop app with `agent-zaddy-app` after installing the UI extra. Use `agent-zaddy -i` for an interactive terminal session.
- Keep test transcripts and screen traces private. Use a separate account without sensitive data. Leave plugins, custom windows and external tools disabled during testing.

[Original source and technical documentation](https://github.com/ReallyFloppyPenguin/UltraDive/tree/ac121b5b7ab029206ac325258e4fcb52dc4584d5) · [License](LICENSE)
