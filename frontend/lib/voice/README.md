# Sahara voice answers

A mic button for **Sahara's answer box only** (`app/dashboard/chat`). The user taps it, speaks an answer to
Sahara's question, taps again; the words appear in the box to check, edit and send. It never sends by itself,
there is no spoken output, and no other assistant (Vakil, Nisaab) uses it.

- **English** speech is transcribed.
- **Urdu or mixed Urdu-English** speech is translated to English by Whisper (`task: "translate"`), because the
  knowledge base and Sahara work in English and Roman Urdu, not Urdu script. A note under the button says so and
  asks the user to check amounts and dates.

## Privacy

The audio never leaves the browser. Whisper runs in a Web Worker on the user's device (Transformers.js, ONNX
runtime, CPU/WASM, 8-bit weights). The worker only fetches from this app's own origin:

- model files from `/models/onnx-community/whisper-<size>/` (`env.allowRemoteModels = false`), and
- the ONNX runtime's WASM from `/ort/` (otherwise the library would use cdn.jsdelivr.net).

The transcribed **text** is sent only when the user presses send, like typed text (see "How the AI Tax
Consultant Works" in `lib/privacyPolicy.ts`).

## Setup (once per machine or server)

```
npm install                                  # also copies the WASM runtime into public/ort (postinstall)
npm run voice:models                         # whisper-base into public/models/onnx-community/ (~80 MB)
npm run voice:models -- tiny base small      # all three, for the size test
```

Model files and `public/ort` are in `.gitignore`; a deployment must run both steps.

## Mounting it (for the chat input, a few lines)

```tsx
import VoiceButton from '@/components/VoiceButton';
import { mergeIntoInput } from '@/lib/voice/audio';

// inside Sahara's input bar, to the right of the text box:
<VoiceButton onText={(t) => setInput((cur) => mergeIntoInput(cur, t))} disabled={sending} />
```

`onText` only fills the box; sending stays with the existing send button. Leave about one line of space above
the input bar: the button's status text ("Listening 0:04", errors, the Urdu note) is drawn just above it.

## Files

| File | What |
|---|---|
| `lib/voice/audio.ts` | pure helpers: task per language, silence check, text clean-up, merge into the box, error texts |
| `lib/voice/recorder.ts` | microphone -> 16 kHz mono (MediaRecorder + AudioContext); stops itself at 30 s |
| `lib/voice/whisper.worker.ts` | Whisper in a worker, local files only |
| `lib/voice/whisperClient.ts` | one shared worker; `loadModel`, `transcribe`, progress |
| `lib/voice/useVoiceInput.ts` | idle -> recording -> transcribing -> idle / error |
| `components/VoiceButton.tsx` (+ `.module.css`) | the button, EN / اردو switch, status line; app theme tokens only |
| `app/dashboard/voice-test/` | the model-size test: 30 spoken answers x tiny / base / small, CSV export |
| `lib/voice/score.ts` | the 30 answers and word error rate |
| `scripts/copy-voice-runtime.mjs`, `scripts/fetch-whisper-models.mjs` | setup |
| `tests/voice.test.mjs` | unit tests (helpers, scoring, worker client with a fake worker) |

## Model size

`VOICE_MODEL_SIZE` in `audio.ts` is **base, provisionally**. It is decided by the 30-answer test on
`/dashboard/voice-test`, run on a real microphone. If tiny and base are poor for Urdu, the choice between `small`
(~250 MB download, slower) and English-only is made before anything ships.

## Known limits

- Runs on the CPU (WASM), single-threaded unless the page is cross-origin isolated (that would need COOP/COEP
  headers in `next.config.ts`, which affects the whole app, so it is not done). WebGPU could be added if speed needs it.
- Translation can change wording; amounts and dates must be checked by the user (the note says so).
- Up to 30 seconds per recording: one Sahara answer, not a long dictation.
