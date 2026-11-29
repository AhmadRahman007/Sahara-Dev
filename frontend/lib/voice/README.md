# Sahara voice

Voice for **Sahara's chat only** (`app/dashboard/chat`), not Vakil or Nisaab. The mic is on **every intake
question**, for two things:

- **Answering** by voice, but only on **yes / no and taxpayer-type** questions. Amounts, months and counts are typed
  (months may use a dropdown or buttons).
- **Asking a question instead** ("What counts as business income?"). Sahara answers it, then asks its intake question
  again. That part is Sahara's chat logic; this module only hands the chat the question.

The user taps the mic, speaks in English or Urdu, taps again, and sees the words that were heard in a box they can
correct. Nothing is filled in or sent until they press **Use this answer** or **Ask Sahara this**. **Type instead** is
always offered, and the text box always stays usable.

Read-aloud (a speaker button on every Sahara reply) is the next step and not built yet; see the plan at the end.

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
3. **The card.** Text buttons only (Urdu labels when Urdu is chosen):
   - The words heard, editable. A corrected answer is read again from the corrected words.
   - A clear answer is shown in English and Urdu (`Yes` / `جی ہاں`), with **Use this answer** first.
   - When the words sound like a question (`looksLikeQuestion`: "?", "kya mujhe ...", "kaise", "کیوں", "Is my ...")
     or hold no clear answer, **Ask Sahara this** comes first. The user always chooses; this check only orders the
     buttons.
   - **Say it again** and **Type instead** are always there.

## Privacy

The audio never leaves the browser. The worker only fetches from this app's own origin: model files from
`/models/onnx-community/whisper-<size>/` (`env.allowRemoteModels = false`) and the ONNX runtime's WASM from `/ort/`
(otherwise the library would use cdn.jsdelivr.net). A confirmed answer or question goes to Sahara only when the user
presses **Use this answer** or **Ask Sahara this**, like typed text (see "How the AI Tax Consultant Works" in
`lib/privacyPolicy.ts`).

**Fallback, not built:** if the on-device test shows the questions are not heard well enough, audio may be sent to
Sahara's own server instead (never a third-party service), only if all of these hold:
- the privacy policy says so;
- the screen tells the user each time their recording is sent;
- the server transcribes in memory and keeps no recording afterwards (not on disk, not in logs).

## Setup (once per machine or server)

```
npm install                                  # also copies the WASM runtime into public/ort (postinstall)
npm run voice:models                         # small + large-v3-turbo into public/models/onnx-community/ (~1.7 GB)
npm run voice:models -- small large-v3-turbo large-v3-turbo-q4   # every candidate, for the test pages
```

Model files and `public/ort` are in `.gitignore`; a deployment must run both steps. The script prints each file's
real size.

## Mounting it (one per Sahara intake question)

```tsx
import VoiceButton from '@/components/VoiceButton';

// inside Sahara's answer bar, to the right of the text box

// a yes / no or taxpayer-type question: answer or ask
<VoiceButton
  kind="yes_no"                                    // or 'taxpayer_type'
  onConfirm={(a) => setInput(a.fillText)}          // "Yes" / "No" / "Salaried" / "Business" / "Both salary and business"
  onAsk={(question, lang) => askSahara(question)}  // the user pressed "Ask Sahara this"
  onTypeInstead={() => inputRef.current?.focus()}
  disabled={sending}
/>

// any other intake question (amounts, months, counts, free text): ask only
<VoiceButton onAsk={(question) => askSahara(question)} onTypeInstead={() => inputRef.current?.focus()} />
```

`onAsk` gets the words exactly as the user left them in the box. Sahara should answer in the language the question
was written in, then repeat the intake question it was on. Leave room above the input bar: the card and status line
are drawn just above the button.

## Models

| Model | Runs on | Download | Use |
|---|---|---|---|
| `large-v3-turbo` | graphics card (WebGPU) | ~1.4 GB | the chat, when the device can run it |
| `small` | CPU (WASM), any browser | ~240 MB | the chat on every other device, and if turbo fails |
| `large-v3-turbo-q4` | graphics card (WebGPU) | ~0.5 GB | test page only: as accurate, but slower (26 s) |
| `tiny`, `base` | CPU | 40 / 75 MB | test page only |

The chat picks the model once per page (`chooseModel` in `audio.ts`). It uses large-v3-turbo when the browser
offers WebGPU and the graphics card has `shader-f16`, and small otherwise. If turbo fails anyway (not installed on
the server, out of graphics memory), that recording is redone with small, and small is used from then on.
With Urdu chosen, turbo sometimes writes a short answer in the wrong alphabet ("Nei" for نہیں); `wrongScript`
catches that (accented Latin letters, or no Urdu letter at all) and the recording is redone with small.
Downloaded model files stay in the browser's Cache Storage (`transformers-cache`), so the 1.4 GB comes only once per
browser.

**Tax-word hint** (`VOICE_USE_HINT`, on; turbo only): Whisper is given a short "previous text" listing the tax words
it misheard in the test (Zakat, gold, prize bond, wealth statement ...). The pipeline would print that text as part of the
transcript, so the worker calls the model directly and keeps only what follows the hint. The test pages run each
model with and without it. It goes on only if it fixes words without making any up (on short answers especially). Urdu fine-tuned models are
not included yet:
- Urdu Sukhan ASR (fine-tuned large-v3-turbo) reports a lower Urdu error rate, but its licence is non-commercial and
  it has no browser build.
- Fine-tuned whisper-small models need converting to ONNX and a licence check.

## Files

| File | What |
|---|---|
| `lib/voice/extract.ts` | the answer from the text: yes/no, taxpayer type, amount, month, count; not sure / no answer; `looksLikeQuestion` |
| `lib/voice/numbers.ts` | number words 1 to 99 (Urdu script and Roman Urdu), lakh, crore, fractions; values back to words |
| `lib/voice/audio.ts` | language setting, model sizes (`MODEL_SPEC`, `chooseModel`), tax-word hint, silence check, runaway-output guard, error texts |
| `lib/voice/recorder.ts` | microphone to 16 kHz mono (MediaRecorder + AudioContext); stops itself at 30 s |
| `lib/voice/whisper.worker.ts` | Whisper in a worker, local files only, CPU or WebGPU per model, optional tax-word hint, output capped at 160 tokens |
| `lib/voice/whisperClient.ts` | one shared worker; `loadModel`, `transcribe`, progress |
| `lib/voice/useVoiceInput.ts` | idle, recording, transcribing, confirm (or error); editable words; accept / ask |
| `components/VoiceButton.tsx` (+ `.module.css`) | mic, EN / اردو switch, the card; app theme tokens only |
| `app/dashboard/voice-test/` + `lib/voice/score.ts` | answer test (34 rows) and question test (`questions/`, 18 rows), any models, CSV export |
| `scripts/copy-voice-runtime.mjs`, `scripts/fetch-whisper-models.mjs` | setup |
| `tests/voice.test.mjs`, `tests/voiceExtract.test.mjs` | unit tests (no microphone, no model) |

## Decisions and open points

- 2026-11-28: after the translation test (tiny/base/small), English was fine with base, but Urdu translation was
  not usable at any size. Changed to: Urdu transcribed, answer extracted by code, always confirmed.
- 2026-11-28: question-set test (34 answers, Laiba's laptop, CPU): on yes / no and taxpayer type, base gave no wrong
  answers but left 4 of 19 unclear (3 of the 8 spoken in Urdu script); small got 19 of 19. Amounts were unreliable at
  every size (small 6 of 9 after the extraction fixes). Decision: voice for yes / no and taxpayer type only, with
  `VOICE_MODEL_SIZE = 'small'` and a "Working on your answer" message. Results: `sahara_voice_test.csv`.
- 2026-11-29: the mic is on every intake question so users can ask instead of answering; on-device first. The
  spoken-question test (`/dashboard/voice-test/questions`) decides the model, and whether the server fallback is
  needed. Sahara replies in the language the user wrote in.
- 2026-11-29: spoken-question test (18 questions, Laiba's laptop): large-v3-turbo median 10% of words wrong against
  25% for small, no Urdu question lost (small lost 1 of 6), 14 s against 16 s. The 4-bit version was as accurate but
  took 26 s. Both English losses were shared by every model ("wife's gold" heard as "school", "Zakat" as "car").
  Decision: turbo where the device can run it, small elsewhere; no server fallback for now; test the tax-word hint.
  Results: `sahara_voice_questions.csv`.
- 2026-11-29: answer and question tests with the hint (sahara_voice_test_1.csv, summary screenshot of the question
  test). Answers: turbo wrote 3 short Urdu answers in the wrong alphabet ("Nei", "Vínahý"), with or without the
  hint; small got 18 of 19 yes/no and taxpayer answers. Replayed with the wrong-alphabet redo: 19 of 19. Questions:
  turbo with the hint kept the meaning of all 6 English questions (gold and Zakat right), 14 of 18 overall. The hint
  leaked into small's text ("سوالات" in an amount, the hint looping on a silent clip), so it is limited to turbo and
  "questions" / "سوالات" was taken out of it. On the silent clip every model invented text ("موسیقی", "music");
  that and longer loops are now dropped.
- 2026-11-29: second question test (sahara_voice_questions_1.csv): meaning kept / partly / lost of 18: small 9/5/4,
  small with hint 10/6/2, turbo 15/2/1, turbo with hint 16/1/1. The hint got "gold" right where every other run heard
  "cold"; with small it turned "bank" into "بانڈ" (bond). Turbo's only loss with the hint came back empty (25 s, a
  loop). Decision: hint on for turbo only; an empty hinted result is redone without the hint. In the chat a
  recording goes: turbo with hint, then turbo without hint if nothing came back, then small if the alphabet is wrong.
- Commercial use is undecided, so only models whose licences allow it go into the chat (non-commercial ones may be
  measured on the test page).
- The taxpayer-type question ("Are you salaried, do you run a business, or both?") is not in form.py yet; its
  wording is still to be agreed.
- A native speaker should check the Urdu strings in `VoiceButton.tsx` and the test questions in `score.ts`.

## Known limits

- `small` runs on the CPU (WASM), single-threaded unless the page is cross-origin isolated (COOP/COEP headers in
  `next.config.ts`, which would affect the whole app, so not done). On Laiba's laptop it took a median of 11 s per
  answer and 16 s per question; slower devices will take longer.
- Phones and laptops without a WebGPU graphics card get small: in the test, about 1 question in 4 lost its meaning.
- No speech model hears Urdu word for word: published fine-tuned results are still around 1 word in 4 or 5 wrong on
  read speech. That is why the words are always shown and editable.
- Up to 30 seconds per recording: one answer or one question, not a long dictation.

## Next: read-aloud (planned, not built)

A speaker button on every Sahara reply; it plays only when tapped and can be stopped. Replies follow the user's
language, so three cases:
- **English:** the browser's own voices, only those marked as running on the device (`localService`). Chrome's
  online "Google" voices send the text to Google, so they are excluded. If no local voice is available, the fallback
  is a small bundled English model.
- **Urdu script:** a bundled on-device Urdu model. Candidates: Nawa-TTS (MIT licence, about 9 to 20 MB; browser use
  not yet verified), and Meta MMS Urdu, which already has a browser build (non-commercial licence, as far as known).
- **Roman Urdu:** the hard case. Candidate: tiny-urdu-tts (Apache-2.0, 21 MB, Roman Urdu only, single voice; its
  own page warns of mispronunciations).

Amounts are read as words, using `numbers.ts`.
