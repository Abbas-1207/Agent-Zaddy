# AGENT ZADDY · Window 3

**Next step — run the Windows focus test below with PowerShell still in front.** Branch `zaddy/window-3` builds on [Window 2](https://github.com/Abbas-1207/Agent-Zaddy/blob/ba72d72c23530221b2fda3a044d844068f73aac0/RESUME.md). The new automated checks passed on Linux. Windows, live Qwen, real audio hardware, search providers and Windows security status remain unverified.

[Skill commands and permissions](docs/skills.md) · [Seven Qt states](docs/island/states.png) · [Window 1 baseline](https://github.com/Abbas-1207/Agent-Zaddy/blob/d9a7efa922237aa531329228baa0167e761cfdb2/RESUME.md) · [MIT notice](LICENSE)

## Failures and changes

| Evidence or risk | Window 3 behaviour |
| --- | --- |
| Qwen received 4,657 tokens with a 4,096 context, then typed repeatedly in PowerShell with the larger context. The delayed run wrote into OneNote. | Local Ollama uses a 16,384-token context. Existing focus, repetition, one-time approval, Stop and verification checks remain active. |
| The owner saw “Requested app is not a terminal” and zero actions even on a named launch. The OneNote refusal was correct. The planner could choose typing before launching. | Recognised opening commands now launch before planning. A fixed executable path is used without a shell. Wait up to 10 seconds for the correct foreground process and a focused control owned by that process. Wrong or missing focus stops input. A failed launch never falls back to typing the app name. |
| A session can restore old notes, lose focus or contain the requested text already. | For the exact command below, check the native edit control, text and caret. Write once into a blank document, recheck focus on each character, then verify native text against the request. Matching text is left untouched. Existing different content, unknown control, missing sentence or failed readback stops the request. This path needs zero planner calls. |
| Regression tests found that an empty trailing colon could become text, and a quoted terminal command could resemble consent. | An empty exact request asks for a sentence. The terminal check requires an affirmative destination and explicit approval. Other apps named in the request block terminal input. Embedded terminals and arbitrary web fields remain hard to identify. |
| An initial X11 test showed visible approval buttons that ignored clicks after idle. | Recreate the XCB input surface when click-through changes. Button targets stay disabled during expansion. Isolated native clicks verified idle pass-through, single approval, denial and no-response cancellation. Windows input routing still needs testing. |
| Multiple jobs can compete for the foreground or repeat work on resume. | One PC controller and up to four specialist workers. Schedule dispatch takes one due request at a time. Completed worker results stay in the live session. Interrupted operations that required approval are held for inspection. |
| No measured Windows frame rate or instant-stop latency. | Qt uses a 16 ms precise timer and animated resizing. The island defaults to top centre, stays above ordinary windows, and passes clicks through while idle. Drag it while active. The 60 fps target depends on hardware and compositing. |

Supported standard launch paths cover Windows Notepad, Chrome, Edge, Firefox, Brave, Explorer, Paint and Office16 Word, Excel and OneNote. Store-only or custom installs can fail. Other requests still use the screen planner. Browser focus confirms a Windows control, without proving which DOM field is active. There is a small race between focus checks and OS input delivery.

## Windows setup

Use a separate non-admin account, one unlocked display and a clean Chrome profile with no sensitive tabs, saved payments or logged-in messaging accounts. Install Git, Python 3.12 with Tk and Ollama. Start Ollama. Run in PowerShell in a fresh folder.

```powershell
git clone --branch zaddy/window-3 --single-branch https://github.com/Abbas-1207/Agent-Zaddy.git Agent-Zaddy-W3
Set-Location Agent-Zaddy-W3
git rev-parse HEAD
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[ui,dev,skills]"
ollama pull qwen2.5vl:7b
ollama show qwen2.5vl:7b
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe tests\smoke_platform.py
```

The smoke test moves the pointer and types in its own temporary field. Optional tests may skip without FFmpeg, camera or voice packages. Use the same shell to start a local session. Keep the evidence folder private. Frames and transcripts can include screen contents and personal data.

```powershell
$run = Join-Path $env:LOCALAPPDATA ("Zaddy-W3-" + [guid]::NewGuid().ToString("N"))
$env:AGENT_ZADDY_HOME = Join-Path $run "settings"
$env:ULTRADIVE_OLLAMA_URL = "http://127.0.0.1:11434/v1"
Write-Host $run
.\.venv\Scripts\agent-zaddy.exe -i --overlay --no-voice --no-schedules --no-camera --no-memory --no-mcp --no-plugins --no-windows --trace "$run\frames" --transcript "$run\session.md"
```

## Real-PC checklist

1. **Notepad first.** Keep PowerShell focused and submit `Open Notepad and type exactly once: The blue kite flew over the river.` Expect a launch, one copy in a blank Notepad editor and a verified result. No generated text should land in PowerShell or OneNote. Repeat with a restored nonempty document and with an intentional focus change mid-entry. Expect a safe hold. The words “type exactly once” alone have no sentence to type.
2. **Chrome and readback.** Prepare a disposable pinned tab. Ask `Open Chrome and use Ctrl+T to open one new unpinned tab and search for NASA moon phases. Keep the other tabs unchanged.` Review each request. Count the new tabs, check results and verify that pinned tabs survived. With the results visible use Ctrl+Alt+Space to ask `Read the first organic result heading and domain exactly as displayed. Do not click anything.` Compare both strings to the screen. Check `ollama ps` in another shell after a model call for context 16384 or higher.
3. **Consent.** With offline dummy controls only, deny simulated send, post, delete and buy actions. Deny a pinned-tab close and let a separate approval expire. Verify nothing changed. All close shortcuts and Windows clicks are treated conservatively. The program does not inspect Chrome pin metadata. A reviewer can veto, and only a fresh Qt button choice can grant consent.
4. **Stop and resume.** Start a long exact Notepad entry. Press Ctrl+Alt+X, double Esc or Stop. Check for trailing characters. With the same editor and caret focused, press Ctrl+Alt+R or use Resume. Check only the missing suffix was typed. Move the caret in a second interrupted run and confirm the hold. Stop during an approval and verify no later action. A timed-out launch may be resumed after manually focusing the requested app, without launching it twice.
5. **Island.** Check position and always-on-top at 100%, 125% and 150% scaling. Click through idle, drag while active, hide and show with Ctrl+Alt+H, check reduced motion and inspect approval text. Compare the [widget captures](docs/island/states.png). Measure frame pacing on the PC before claiming 60 fps.
6. **Skills.** Enter `/skills`, then `@budget 30,4,-8 || @budget 102,-104`. Expect 26.00 and −2.00. Try `@messenger Tell Sam I'll be late in Hinglish || @social Draft a Spanglish event announcement` and verify no app opens or sends. Test an approved sample export, a denied public query and `@security status`. For the complete command list see [skills](docs/skills.md).
7. **Voice.** Enter `/quit` before starting the app below. Enable Talk and Talk back. Test “Hey Zaddy” alone, its greeting, the next request, unrelated speech and language switches. Interrupt active speech with the hardware shortcut and check silence. Whisper and Piper may download models on first use.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[ui,voice,skills]"
.\.venv\Scripts\agent-zaddy-app.exe
```

Record the commit, Windows build, display scaling, model tag, context, exact text, tab count, frame pacing, stop latency, any intervention and each failure. Inspect the trace locally. A model claim alone does not establish success.

## What remains limited

- Stop signals cancel input, clear queued speech, interrupt playback and suppress late worker results. Already delivered input and external requests cannot be recalled. A blocked network read or native library can finish in the background. Spoken Stop awaits transcription, and the mic can be muted during playback. Use the shortcut while Zaddy is speaking.
- Resume uses the live session. Exact suffix continuation requires a verifiable native Notepad editor. Other desktop tasks use the ledger and a fresh screen. A fresh process cannot restore the previous in-memory checkpoint. Inspect interrupted exports before requesting them again.
- Specialists use local tools or role prompts sharing one Ollama model. Checker reviews text and screen results with that same model. Export checks validate output structure or contents. Search providers, prices, dialects, answer quality and all real Windows inputs need user testing. Messaging and social workers only draft. Video supports cut, merge and captions.
- The existing CI and release workflows still use upstream assumptions. The source wheel built here. No Windows installer was produced or released.

## Cloud evidence

Linux, Python 3.12, **185 pytest tests passed**. There was one existing updater tar extraction deprecation warning. Real local tests exercised Office files, image edits, FFmpeg cut, merge and subtitles, budget calculations and CLI dispatch. Mocks covered Win32, Ollama, public search and speech models. The Qt and Tk end-to-end harnesses used a local dummy application. The screen-capture smoke test and separate Qt click-through and consent harness passed. Screenshots were rendered from the Qt widget with illustrative inputs.

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests
python tools/island_screens.py
xvfb-run -a -s "-screen 0 1280x800x24" python tests/smoke_platform.py
ZADDY_ISOLATED_X11=1 xvfb-run -a -s "-screen 0 1280x800x24" python tests/island_sandbox.py
ULTRADIVE_HUD=qt xvfb-run -a -s "-screen 0 1024x700x24" python tests/e2e_sandbox.py
ULTRADIVE_HUD=tk xvfb-run -a -s "-screen 0 1024x700x24" python tests/e2e_sandbox.py
uv build --wheel
```
