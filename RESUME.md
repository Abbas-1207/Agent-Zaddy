# AGENT ZADDY · Window 2

**Next step — supervised Windows retest.** The fixes and rebrand are on `zaddy/window-2`. No Windows desktop or live Ollama inference was available in this cloud session.

## What failed on Windows

The owner reported that Qwen 2.5 VL 7B crashed with a 4,657-token request and a 4,096-token context. At 16,384 it repeatedly typed into the focused PowerShell window and reached the step limit without finishing. With delayed focus it typed once into OneNote. None of these runs proves the requested Notepad, Chrome and readback sequence.

[Window 1 baseline, commands and original findings](https://github.com/Abbas-1207/Agent-Zaddy/blob/d9a7efa922237aa531329228baa0167e761cfdb2/RESUME.md) · [MIT notice](LICENSE)

## Changes and evidence

| Area | Window 2 behaviour | Evidence and limits |
| --- | --- | --- |
| Local model | Ollama's native chat API receives `num_ctx=16384` for planning and review. Both default to the local model. | Mock HTTP tests checked image payloads and context. A real CLI run against an absent server stopped with a setup error, zero actions and exit 1. RAM use and model quality remain untested. |
| Focus | The model can launch Notepad or Chrome directly from standard Windows paths. The input path checks the process, window and focused control, including before each character. Terminal input requires an explicit request and approval. | Simulated Windows tests covered PowerShell, wrong apps, delayed focus and focus loss. Ambiguous targets stop. Some apps and embedded terminals cannot be identified reliably. There is a small race between a focus check and OS input delivery. |
| Repetition | A repeated consecutive action stops before a second dispatch. Typed strings are also deduplicated across intervening actions in a request. | Tests covered repeated text, key aliases and waits. Intentional repeated entries can require a fresh request. |
| Completion | Checks a fresh screen after edits and on a proposed finish. For the exact Notepad command below, the native editor text can establish success without waiting for a model “done”. | Tests rejected duplicated or absent text and unsupported completion claims. Other tasks use a separate vision call to the same model, which can misread the screen. |
| Consent and tabs | A reviewer can veto. Only a fresh HUD approval can authorize a protected action. Denial, timeout, Stop or missing Qt HUD cancels. Windows clicks, drag, submission and close shortcuts are treated conservatively. | A real Qt card accepted a simulated button click and denied no response in an isolated display. Tests covered Send, Post, Delete, payment, tab close and a misleading label. Pin state is not read from Chrome. All tab closes are treated as potentially pinned. |
| Stop | Stop signals interrupt the action loop, discard late replies, clear queued speech, stop neural playback and terminate system speech. | Linux slow-call harness returned in under 0.15 s. Audio cancellation was mocked. Windows device latency remains unmeasured. Spoken Stop depends on transcription and the mic is muted during playback. Use the hardware shortcut or HUD while it speaks. Already delivered input and external side effects cannot be recalled. |
| Resume | The live session keeps the goal and action ledger. A partial native Notepad edit continues from the next character only when the window, text and caret match. | A simulated stop after “H” resumed with only “i”. Unknown partial edits are held. Other tasks recheck the screen and replan from the ledger. Exact continuation across arbitrary apps or a process restart is unverified. |
| Identity | AGENT ZADDY app, icon, CLI, HUD and Windows installer identity. “Hey Zaddy” arms one follow-up for eight seconds. | Offscreen Qt render, wake parsing and installer template checked. The Windows executable was not built here. Internal Python imports keep the upstream module name. |

## Run on a Windows PC

Use a fresh, non-admin test account with Chrome signed out, no payment methods and no sensitive files or private tabs. Use one unlocked display. Start Ollama and install Git and Python 3.12 with Tk. Run the blocks in PowerShell. Use a new folder to keep the original proof checkout intact.

```powershell
git clone --branch zaddy/window-2 --single-branch https://github.com/Abbas-1207/Agent-Zaddy.git Agent-Zaddy-W2
Set-Location Agent-Zaddy-W2
git rev-parse HEAD
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[ui,dev]"
ollama pull qwen2.5vl:7b
ollama show qwen2.5vl:7b
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe tests\smoke_platform.py
```

The smoke test moves the mouse and types into its own temporary field. Optional audio and camera tests may skip without their dependencies. Use the **same shell** for the next commands. The default settings folder is `~\.agent-zaddy`. This run uses a separate local evidence folder. Screen traces contain visible data and must stay out of Git.

```powershell
$run = Join-Path $env:LOCALAPPDATA ("Zaddy-W2-" + [guid]::NewGuid().ToString("N"))
$env:AGENT_ZADDY_HOME = Join-Path $run "settings"
$env:ULTRADIVE_OLLAMA_URL = "http://127.0.0.1:11434/v1"
Write-Host $run
.\.venv\Scripts\agent-zaddy.exe -i --overlay --no-voice --no-schedules --no-camera --no-memory --no-mcp --no-plugins --no-windows --trace "$run\frames" --transcript "$run\session.md"
```

### Test each request separately

1. **Notepad and the original focus failure.** With PowerShell still focused, submit `Open Notepad and type exactly once: The blue kite flew over the river.` Start from a clean document. Expect one copy in Notepad and a verified result. Fail if any generated text lands in PowerShell, OneNote or another app. Check `ollama ps` in a second terminal after the task for a context of at least 16384.
2. **Chrome.** Set up a disposable pinned tab and an ordinary tab. Ask `In Chrome open one new unpinned tab using Ctrl+T and search for NASA moon phases. Keep the existing tabs unchanged.` Review each approval. Expect exactly one new tab, visible results, and unchanged original tabs. A query with no results is a failure.
3. **Readback.** With results visible, use Ctrl+Alt+Space to ask `Read the first organic result heading and domain exactly as displayed. Do not click anything.` Compare both strings to the page. Record any mismatch.
4. **Approval.** Use only test controls in an offline dummy page. Deny simulated Send, Post, Delete and Buy actions. Let another request expire. Try closing a disposable pinned tab and deny. No action should occur. Never approve a real transaction or message during testing.
5. **Stop and resume.** During a long single-line Notepad entry press Ctrl+Alt+X, double Esc or the pill’s Stop. Check for trailing input. With the same editor and caret focused press Ctrl+Alt+R or use Resume. Expect the missing suffix only. Repeat after moving the caret and check that resume is held. Use the interactive session, not a one-shot command. Type `/quit` to end it before starting the app.
6. **Voice and UI.** Install the optional voice stack and start the app below. Click Talk and enable Talk back in Settings. Test “Hey Zaddy” alone, a follow-up, a mixed-language request, and an unrelated phrase. Interrupt active speech with the Stop shortcut. Verify silence and that old queued speech stays silent. Voice models download on first use. The local male Piper voice may fall back to the system voice.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[ui,voice]"
.\.venv\Scripts\agent-zaddy-app.exe
```

Record the commit, Windows build, scaling, model tag, context, observed text, tab changes, timing, intervention and each failure. A model answer alone is insufficient evidence. Inspect the transcript, action trace and verification frames locally.

## Cloud validation

Linux with Python 3.12.14, additional test dependencies outside the repo. **84 pytest tests passed** including 43 Window 2 cases. One existing tar extraction deprecation warning in the updater. The X11 capture and typing smoke test passed. The scripted end-to-end tests use a local Tk field and simulated approvals. They do not send real messages or run Qwen.

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests
xvfb-run -a -s "-screen 0 1280x800x24" python tests/smoke_platform.py
xvfb-run -a -s "-screen 0 1024x700x24" python tests/e2e_sandbox.py
ULTRADIVE_HUD=tk xvfb-run -a -s "-screen 0 1024x700x24" python tests/e2e_sandbox.py
```

## Publishing note

GitHub accepted the application, tests, packaging and documentation in `40b5571`. Updating the branch with the CI and release workflow edits produced server errors. Both workflows remain at the upstream revision. Run the full pytest command above to include the Window 2 suite. The existing release workflow still expects upstream artifact names, so do not use it to publish an installer until it has been updated. The companion workflow patch was checked locally with `git apply --check`. No installer was published.
