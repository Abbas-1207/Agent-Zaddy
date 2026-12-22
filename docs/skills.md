# AGENT ZADDY skills

Type `/skills` for the live list. Use `@name request` to pick a worker explicitly. Use a single `|` between fields and ` || @` to start an independent task. Use full Windows paths for local files. Quotes around paths are optional.

```text
@pc Open Notepad and type exactly once: Let's meet at six. || @budget 700,-125.50,-18
@messenger Say I'll arrive at 6 in Hinglish || @translate Say the same time, 6 pm, in Gulf Arabic
```

Each task gets its own input. Workers cannot read sibling results. Up to eight tasks can share a batch. Up to four specialist threads can run alongside a single desktop controller. Ollama or the GPU may queue inference. The small count on the island includes pending work. Submit the next batch after the current one finishes.

## Permissions and examples

**Text** produces a local answer with a second Ollama review. **Draft** has no sending or posting tool. **Local** requests one explicit approval for the displayed local operation. **Web** requests approval to share the query with public search providers. **Desktop** uses the Windows action checks. **Calculation** uses supplied numbers only.

| Route | Permission | Try this | Result and boundary |
| --- | --- | --- | --- |
| PC hands | Desktop | `@pc Open Chrome` | Launch, focus and screen checks. Keyboard and mouse stay with the PC controller. |
| Coder | Text | `@coder Write a Python month formatter with tests` | Code or review suggestions. No execution or repository writes. |
| Deep Search | Web | `@search Compare commuter rail passes in London` | Compare excerpts from different sites with numbered links. |
| Email | Local or Draft | `@email read C:\Demo\sample.eml` or `@email Draft a subject and reply thanking Nia` | Plain-text local mail under 10 MB or a draft. No mailbox login, attachments or sending. |
| Messenger | Draft | `@messenger Tell Ali I'll be there by 6, Dakini Urdu` | Draft only, even if asked to send. |
| Calendar | Local | `@calendar 2027-04-01 15:30 \| Team review` | Local-time ICS for import. No invitations. Timed PC requests also use the existing scheduler with separate approval. |
| Documents | Local | `@documents Q1 report \| Results \| Next steps` | DOCX with title and paragraphs. |
| Spreadsheets | Local | `@sheets C:\Demo\sales.csv` | UTF-8 CSV under 8 MB to XLSX, cells stored as literal text. |
| Presentations | Local | `@slides Intro:Overview \| Plan:Three milestones` | PPTX with one title and body per slide. |
| Image editing | Local | `@image resize \| C:\Demo\photo.jpg \| 800x600` | PNG. Also accepts `rotate \| path \| degrees` or `grayscale \| path`. |
| Video editing | Local | `@video cut \| C:\Demo\clip.mp4 \| 2 \| 7.5` | MP4. Times are seconds. Also accepts `merge \| path1 \| path2` for compatible clips or `captions \| clip.mp4 \| words.srt` for a selectable subtitle track. No generation. |
| Social | Draft | `@social Draft a Spanglish event announcement` | Draft only. No account or post tool. |
| Shopping | Web | `@shopping Compare USB-C hubs under ₹3000 in India` | Offer comparison. No checkout. |
| Travel | Web | `@travel Compare flights and hotels in Kochi for April` | Search-based options. No booking or guaranteed availability. |
| Restaurants | Web | `@restaurants Vegetarian dinner in Jubilee Hills` | Dining options. No reservations. |
| Places and maps | Web | `@places Museums near Doha Corniche` | Addresses and links where supported by results. No GPS access. |
| Finance and budget | Calculation | `@budget 1200,-150.75,-20` | Sum signed amounts in one currency, displayed to two decimals. No bank access. |
| Fitness and health | Text | `@health Summarize Mon 4 km, Thu 6 km` | Activity summary using supplied records. No diagnosis. |
| Music | Local | `@music C:\Demo\Tracks` | M3U8 playlist of local tracks. |
| File management | Local | `@files list \| C:\Demo` or `@files copy \| C:\Demo\note.txt` | Up to 200 names or one fresh copy. No removal or overwrite. |
| Translation | Text | `@translate Translate “meet tomorrow” into Tanglish` | Requested dialect or mix. |
| Transcription | Local | `@transcribe C:\Demo\call.wav` | Timestamped TXT using cached Whisper base. |
| Podcast | Text | `@podcast Draft a two-minute intro about cricket` | Script, chapters and show notes. |
| Voice | Local | `@voice Welcome to the show` | WAV using the installed English Ryan voice. |
| Meeting follow-up | Text | `@meeting Anu to deliver the draft Friday. QA owner unknown.` | Decisions, assignments and follow-up draft. |
| Knowledge organisation | Text | `@knowledge Group my notes by theme and flag contradictions …` | Structured text from supplied notes. |
| Defensive Security | Local | `@security status` | Reads Defender, real-time protection and firewall profile status on this Windows PC only. |
| Checker | Text | `@checker Claim: revenue doubled. Evidence: 80 to 120.` | Review against supplied evidence. |

## Operational limits

- The text workers share the configured local Ollama model. The review call checks for evidence and can still be wrong. Web comparisons require at least two distinct hosts and two valid source indices. Sources are search excerpts and may be outdated. The provider can see approved queries. No private accounts or paid data feeds are connected.
- Text prompts ask for natural language matching and code switching. Natural command recognition covers a limited vocabulary. Use explicit handles with any script for predictable routing. Speech recognition, dialect quality and output voices depend on installed models.
- File handlers use local paths. Choose trusted, ordinary local files and avoid synced folders and mapped drives. Exports go under `%USERPROFILE%\.agent-zaddy\exports` or the chosen settings directory. Each operation gets a new folder. A failed or interrupted write can leave a `.pending-*` folder. Inspect it before repeating an operation.
- Install the `skills` extra for Office formats and public search. Video editing requires FFmpeg and ffprobe on PATH with H.264 support. Voice and transcription require the `voice` extra and already downloaded models. Use Talk and Talk back to populate the local cache.
- Draft workers have no desktop access. The general PC worker can still interact with real applications. Inspect the actual target before approving any action. Leave third-party plugins, MCP and custom Python windows off for the proof run.
