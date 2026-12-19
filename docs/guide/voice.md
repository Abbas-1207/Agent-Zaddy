# Voice

## Talking to it

Click **Talk** in the app, turn on *Listen when the app opens* (Settings → Voice), or run `openskydive --voice -i`.
Speech is turned into text on your computer with [Whisper](https://github.com/SYSTRAN/faster-whisper). The audio is
never saved or sent anywhere.

While you're talking, the pill says **Listening** and shows what it has heard so far. When you pause, what you said
goes to the agent. If it keeps cutting you off, set *Pause before sending* to Long (Settings → Advanced → Voice
recognition).

## "Hey Sky"

Turn on **Wake word** (Settings → Voice, or `--wake`) and OpenSkydive only responds to speech that starts with
"Hey Sky":

- "Hey Sky, open my email" → it opens your email.
- "Hey Sky" on its own → it waits about 8 seconds for your request.
- Anything else you say is ignored.

The wake word is detected on your computer by the same Whisper model, so nothing listens in the cloud. It accepts the
ways Whisper tends to hear it ("Hey Skye", "Hi Sky", "Okay Sky"). In our tests with synthetic voices it caught
15 of 16 wake phrases and ignored every sentence without one, including "the sky is blue" and "skip this song".

## Talking back

Turn on **Talk back when I speak** (Settings → Voice) and, when you asked by voice, it answers out loud: its questions,
short updates and the final summary. Requests you typed stay silent. The microphone is muted while it speaks, so it
doesn't hear itself.

## Voices

Choose one in Settings → Voice → **Voice** (or `--tts-voice`). All of them run on your computer.

| Voice | Engine | Accent |
|---|---|---|
| Lessac (default), Amy, Ryan | [Piper](https://github.com/OHF-Voice/piper1-gpl) | US |
| Alan, Jenny | Piper | British |
| Heart, Bella, Michael | [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) | US |
| Emma, George | Kokoro | British |
| The system voice | `say` on macOS, SAPI on Windows, spd-say or espeak on Linux | your system's |

A Piper voice is about 60 MB and Kokoro about 115 MB for all of its voices. Each is downloaded once, the first time
you use it, into `~/.openskydive/voices`. Until it's ready, OpenSkydive uses the system voice. Kokoro sounds more
natural; Piper starts faster on older computers.

From the terminal: `--tts-voice piper:en_GB-alan-medium`, `--tts-voice kokoro:bf_emma` or `--tts-voice system`.
