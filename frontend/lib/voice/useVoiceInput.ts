// FILE: frontend/lib/voice/useVoiceInput.ts | SAHARA VOICE: RECORD -> TEXT -> (ANSWER OR QUESTION) -> CONFIRM
//
//   idle --tap--> recording --tap (or 30 s)--> transcribing --> confirm --"Use this answer"--> idle (onConfirm)
//                     |                              |            |--"Ask Sahara this"--> idle (onAsk)
//                     |                              |            |--"Say it again"----> recording
//                     +--------- error <-------------+            +--"Type instead"-----> idle (onTypeInstead)
//
// "confirm" shows the words that were heard in an editable box. If they hold a clear answer to the current question
// (yes / no or taxpayer type only), that answer is shown too, read again whenever the words are edited. Nothing is
// filled in or sent until the user presses "Use this answer" or "Ask Sahara this".

'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { chooseModel, cleanTranscript, rms, SAMPLE_RATE, SILENCE_RMS, hintOn, VOICE_MODEL_SIZE, wrongScript, type VoiceErrorKind, type VoiceLang, type WhisperSize } from './audio';
import { extractAnswer, looksLikeQuestion, type Extracted, type VoiceKind } from './extract';
import { RecorderError, startRecording, voiceSupported, type Recording } from './recorder';
import { loadModel, onProgress, transcribe, WhisperError } from './whisperClient';

// The model for this device, chosen once per page load: large-v3-turbo if the graphics card can run it, else small.
// If turbo then fails (not installed on the server, out of graphics memory), the page switches to small for good.
let chosen: Promise<WhisperSize> | null = null;
let turboFailed = false;
function deviceModel(): Promise<WhisperSize> {
  if (turboFailed) return Promise.resolve(VOICE_MODEL_SIZE);
  chosen ??= chooseModel();
  return chosen;
}

export type VoicePhase = 'idle' | 'starting' | 'recording' | 'transcribing' | 'confirm' | 'error';
export type ConfirmedAnswer = Extract<Extracted, { status: 'ok' }>;
type Clip = { seconds: number; silent: boolean };

export function useVoiceInput({ lang, kind, onConfirm, onAsk, onTypeInstead, size }: {
  lang: VoiceLang;
  /** set for questions that can be answered by voice; left out, the mic is for asking only */
  kind?: VoiceKind;
  onConfirm?: (answer: ConfirmedAnswer) => void;
  onAsk: (question: string, lang: VoiceLang) => void;
  onTypeInstead?: () => void;
  /** a fixed model; left out, the best one this device can run */
  size?: WhisperSize;
}) {
  const [phase, setPhase] = useState<VoicePhase>('idle');
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<VoiceErrorKind | null>(null);
  const [heard, setHeard] = useState('');       // what Whisper wrote
  const [text, setText] = useState('');         // the same words, as the user may have corrected them
  const [clip, setClip] = useState<Clip | null>(null);
  // first use only: share of the model downloaded from this app (0..1), null when not downloading
  const [modelProgress, setModelProgress] = useState<number | null>(null);
  const [activeSize, setActiveSize] = useState<WhisperSize | null>(size ?? null);   // the model in use, once known
  const active = useRef<WhisperSize | null>(size ?? null);
  const recording = useRef<Recording | null>(null);
  const tick = useRef<number | null>(null);
  const busy = useRef(false);

  useEffect(() => onProgress((p) => {
    if (p.size === active.current && p.total > 0) setModelProgress(p.loaded >= p.total ? null : p.loaded / p.total);
  }), []);

  const pickModel = useCallback(async () => {
    const m = size ?? await deviceModel();
    active.current = m;
    setActiveSize(m);
    return m;
  }, [size]);

  const stopTimer = useCallback(() => { if (tick.current) window.clearInterval(tick.current); tick.current = null; }, []);

  // release the microphone if the page is left mid-recording
  useEffect(() => () => { stopTimer(); recording.current?.cancel(); }, [stopTimer]);

  const fail = useCallback((kindOfError: VoiceErrorKind) => {
    stopTimer(); setError(kindOfError); setPhase('error'); setModelProgress(null);
  }, [stopTimer]);

  /** The answer read from the (possibly corrected) words; null when this question is not answered by voice. */
  const result: Extracted | null = useMemo(() => {
    if (phase !== 'confirm' || !clip) return null;
    if (!kind) return text.trim() ? null : { status: 'no_answer', kind: 'yes_no', heard: '' };
    return extractAnswer(kind, text, clip);
  }, [phase, clip, kind, text]);
  const question = phase === 'confirm' && looksLikeQuestion(text, lang);

  const finish = useCallback(async () => {
    const rec = recording.current;
    if (!rec || busy.current) return;
    busy.current = true;
    recording.current = null;
    stopTimer();
    setPhase('transcribing');
    try {
      const audio = await rec.stop();
      const c = { seconds: audio.length / SAMPLE_RATE, silent: rms(audio) < SILENCE_RMS };
      // silence is not sent to Whisper at all (it invents words on silence)
      let words = '';
      if (!c.silent) {
        const m = await pickModel();
        const small = async () => cleanTranscript((await transcribe(audio, lang, VOICE_MODEL_SIZE)).text);
        try {
          words = cleanTranscript((await transcribe(audio, lang, m, { hint: hintOn(m) })).text);
          // nothing usable came back with the hint (a loop, thrown away): redo without it
          if (!words && hintOn(m)) words = cleanTranscript((await transcribe(audio, lang, m)).text);
          // turbo wrote an Urdu answer in the wrong alphabet: redo this recording with small
          if (!size && m !== VOICE_MODEL_SIZE && wrongScript(words, lang)) words = await small();
        } catch (err) {
          // turbo could not run on this device after all: use small from now on, for this recording too
          if (size || m === VOICE_MODEL_SIZE || !(err instanceof WhisperError)) throw err;
          turboFailed = true;
          await pickModel();
          words = await small();
        }
      }
      setClip(c);
      setHeard(words);
      setText(words);
      setPhase('confirm');
    } catch (err) {
      fail(err instanceof RecorderError || err instanceof WhisperError ? err.kind : 'failed');
    } finally {
      busy.current = false;
      setModelProgress(null);
    }
  }, [lang, size, fail, stopTimer, pickModel]);

  const reset = useCallback(() => { setHeard(''); setText(''); setClip(null); }, []);

  const start = useCallback(async () => {
    if (!voiceSupported()) return fail('unsupported');
    setError(null);
    reset();
    setSeconds(0);
    setPhase('starting');
    try {
      recording.current = await startRecording(() => { void finish(); });
    } catch (err) {
      return fail(err instanceof RecorderError ? err.kind : 'failed');
    }
    setPhase('recording');
    const t0 = Date.now();
    tick.current = window.setInterval(() => setSeconds((Date.now() - t0) / 1000), 250);
    // warm the model while the user is still speaking; errors surface when transcribing
    pickModel().then((m) => loadModel(m)).catch(() => {});
  }, [finish, fail, reset, pickModel]);

  /** The mic button: start when idle (or after an error), stop when recording. Ignored while busy or confirming. */
  const toggle = useCallback(() => {
    if (phase === 'recording') void finish();
    else if (phase === 'idle' || phase === 'error') void start();
  }, [phase, finish, start]);

  /** "Use this answer": hands the answer read from the current words to the page. */
  const accept = useCallback(() => {
    if (phase !== 'confirm' || result?.status !== 'ok' || !onConfirm) return;
    const answer = result;
    reset();
    setPhase('idle');
    onConfirm(answer);
  }, [phase, result, onConfirm, reset]);

  /** "Ask Sahara this": hands the (corrected) words to the page as a question. */
  const ask = useCallback(() => {
    const q = text.trim();
    if (phase !== 'confirm' || !q) return;
    reset();
    setPhase('idle');
    onAsk(q, lang);
  }, [phase, text, lang, onAsk, reset]);

  /** "Say it again". */
  const retry = useCallback(() => { reset(); void start(); }, [start, reset]);

  /** "Type instead": close the voice step and let the page focus its text box. */
  const typeInstead = useCallback(() => {
    recording.current?.cancel();
    recording.current = null;
    stopTimer();
    reset();
    setError(null);
    setPhase('idle');
    onTypeInstead?.();
  }, [onTypeInstead, stopTimer, reset]);

  /** Esc while recording: throw the recording away. */
  const cancel = useCallback(() => {
    recording.current?.cancel();
    recording.current = null;
    stopTimer();
    setPhase('idle');
    setError(null);
  }, [stopTimer]);

  return { phase, seconds, error, heard, text, setText, result, question, modelProgress, activeSize, toggle, accept, ask, retry, typeInstead, cancel };
}
