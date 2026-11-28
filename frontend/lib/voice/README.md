# Sahara voice answers

Voice answers for **Sahara's intake questions only** (`app/dashboard/chat`), and within those only for **yes / no and
taxpayer-type questions**. Amounts, months and counts are typed (months may use a dropdown or buttons). Not used by
Vakil or Nisaab, and there is no spoken output. The user taps the mic, answers Sahara's question in English or Urdu, taps again, and sees what
was understood. Nothing is filled in until they press **Use this answer**, and nothing is ever sent by the button.
**Type instead** is offered on every question, and the text box always stays usable.

## How it works

1. **Speech to text, on the device.** Whisper runs in a Web Worker in the browser. English is written down as
   English and Urdu as Urdu. Nothing is translated: in the November 2026 translation test most Urdu answers lost
   their meaning, and an Urdu speaker cannot check an English translation.
2. **Answer from text, by plain code** (`extract.ts`, `numbers.ts`; no model). Word lists in English, Urdu script
   and Roman Urdu, Urdu digits included. The chat uses the first two; the others stay for the test page:
   - `yes_no`: haan, ji, جی ہاں, yes / nahi, ji nahi, جی نہیں, no ...
   - `taxpayer_type`: salary, naukri, ملازمت / business, dukaan, کاروبار / both, دونوں (negations such as
     "mera koi business nahi" are respected)
   - `amount`: "do lakh pachaas hazar", "دو لاکھ پچاس ہزار", "1,50,000", "۱۵۰۰۰۰", "derh lakh", "sawa lakh", "50k"
   - `month`: March, مارچ ...; `count`: "teen bachay", "two children" (up to 30)
   - Unclear, contradictory or two different values: **not sure**, never a guess.
   - A silent or very short clip with no match: **no answer heard** (silence is never sent to Whisper).
3. **Confirmation.** Text buttons only: *Use this answer*, *Say it again*, *Type instead* (Urdu labels when Urdu is
   chosen). The value is shown in English and Urdu, and amounts as digits and words:
   `Rs 250,000 (two lakh fifty thousand rupees)` / `دو لاکھ پچاس ہزار روپے`. What Whisper heard is shown too.

## Privacy

The audio never leaves the browser. The worker only fetches from this app's own origin: model files from
`/models/onnx-community/whisper-<size>/` (`env.allowRemoteModels = false`) and the ONNX runtime's WASM from `/ort/`
(otherwise the library would use cdn.jsdelivr.net). The confirmed answer is sent only when the user presses send,
like typed text (see "How the AI Tax Consultant Works" in `lib/privacyPolicy.ts`).

## Setup (once per machine or server)

```
npm install                                  # also copies the WASM runtime into public/ort (postinstall)
npm run voice:models                         # whisper-small into public/models/onnx-community/ (~237 MB)
npm run voice:models -- tiny base small      # all three, for the size test
```

Model files and `public/ort` are in `.gitignore`; a deployment must run both steps.

## Mounting it (one per Sahara question)

```tsx
import VoiceButton from '@/components/VoiceButton';

// inside Sahara's answer bar, to the right of the text box; kind matches the question being asked
<VoiceButton
  kind="yes_no"                                   // or 'taxpayer_type'; nothing else is offered by voice
  onConfirm={(a) => setInput(a.fillText)}          // "Yes" / "No" / "Salaried" / "Business" / "Both salary and business"
  onTypeInstead={() => inputRef.current?.focus()}
  disabled={sending}
/>
```

For every other question (amounts, months, counts, free text), do not mount it: typing only. If it is mounted
with another kind, it shows nothing. Leave room above the input bar,
because the confirmation card and status line are drawn just above the button.

## Files

| File | What |
|---|---|
| `lib/voice/extract.ts` | the answer from the text: yes/no, taxpayer type, amount, month, count; not sure / no answer |
| `lib/voice/numbers.ts` | number words 1 to 99 (Urdu script and Roman Urdu), lakh, crore, fractions; values back to words |
| `lib/voice/audio.ts` | language setting, silence check, runaway-output guard, error texts (English and Urdu) |
| `lib/voice/recorder.ts` | microphone to 16 kHz mono (MediaRecorder + AudioContext); stops itself at 30 s |
| `lib/voice/whisper.worker.ts` | Whisper in a worker, local files only, output capped at 64 tokens |
| `lib/voice/whisperClient.ts` | one shared worker; `loadModel`, `transcribe`, progress |
| `lib/voice/useVoiceInput.ts` | idle, recording, transcribing, confirm (or error) |
| `components/VoiceButton.tsx` (+ `.module.css`) | mic, EN / اردو switch, confirmation card; app theme tokens only |
| `app/dashboard/voice-test/` + `lib/voice/score.ts` | the test on Sahara's question set, per model size, CSV export |
| `scripts/copy-voice-runtime.mjs`, `scripts/fetch-whisper-models.mjs` | setup |
| `tests/voice.test.mjs`, `tests/voiceExtract.test.mjs` | unit tests (no microphone, no model) |

## Decisions and open points

- 2026-11-28: after the translation test (tiny/base/small), English was fine with base, but Urdu translation was
  not usable at any size. Changed to: Urdu transcribed, answer extracted by code, always confirmed.
- 2026-11-28: question-set test (34 answers, Laiba's laptop, CPU): on yes / no and taxpayer type, base gave no wrong
  answers but left 4 of 19 unclear (3 of the 8 spoken in Urdu script); small got 19 of 19. Amounts were unreliable at
  every size (small 6 of 9 after the extraction fixes). Decision: voice for yes / no and taxpayer type only, with
  `VOICE_MODEL_SIZE = 'small'` and a "Working on your answer" message. Results: `sahara_voice_test.csv`.
- The taxpayer-type question ("Are you salaried, do you run a business, or both?") is not in form.py yet; its
  wording is still to be agreed.
- A native speaker should check the Urdu number words in `numbers.ts`, line by line.

## Known limits and future work

- Runs on the CPU (WASM), single-threaded unless the page is cross-origin isolated (COOP/COEP headers in
  `next.config.ts`, which would affect the whole app, so not done). Whisper-small took a median of 11 s per answer
  (slowest 15 s) on Laiba's laptop in the question-set test; slower devices will take longer.
- Future work: run Whisper on the graphics card through WebGPU (Transformers.js `device: 'webgpu'`, with WASM as the
  fallback) to cut the wait. Not done yet; it needs its own speed and accuracy check on real devices.
- The first use downloads about 237 MB of model files from this app's own server.
- Free-text answers (for example describing assets) are not covered, so those questions stay typing only.
- Word lists cover common spellings. An unusual spelling from Whisper gives "not sure", which asks the user to
  say it again or type.
- Up to 30 seconds per recording: one answer, not a long dictation.
