// FILE: frontend/lib/voice/useVoiceInput.ts | SAHARA VOICE: RECORD -> TEXT -> ANSWER -> CONFIRM
//
//   idle --tap--> recording --tap (or 30 s)--> transcribing --> confirm --"Use this answer"--> idle (onConfirm)
//                     |                              |            |--"Say it again"---> recording
//                     +--------- error <-------------+            +--"Type instead"---> idle (onTypeInstead)
//
// "confirm" always shows what was understood (or "not sure" / "no answer heard") first. Nothing is filled in, and
// nothing is ever sent, until the user presses "Use this answer".

'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { cleanTranscript, rms, SAMPLE_RATE, SILENCE_RMS, VOICE_MODEL_SIZE, type VoiceErrorKind, type VoiceLang, type WhisperSize } from './audio';
import { extractAnswer, type AnswerKind, type Extracted } from './extract';
import { RecorderError, startRecording, voiceSupported, type Recording } from './recorder';
import { loadModel, onProgress, transcribe, WhisperError } from './whisperClient';

export type VoicePhase = 'idle' | 'starting' | 'recording' | 'transcribing' | 'confirm' | 'error';
export type ConfirmedAnswer = Extract<Extracted, { status: 'ok' }>;

export function useVoiceInput({ lang, kind, onConfirm, onTypeInstead, size = VOICE_MODEL_SIZE }: {
  lang: VoiceLang;
  kind: AnswerKind;
  onConfirm: (answer: ConfirmedAnswer) => void;
  onTypeInstead?: () => void;
  size?: WhisperSize;
}) {
  const [phase, setPhase] = useState<VoicePhase>('idle');
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<VoiceErrorKind | null>(null);
  const [result, setResult] = useState<Extracted | null>(null);
  // first use only: share of the model downloaded from this app (0..1), null when not downloading
  const [modelProgress, setModelProgress] = useState<number | null>(null);
  const recording = useRef<Recording | null>(null);
  const tick = useRef<number | null>(null);
  const busy = useRef(false);

  useEffect(() => onProgress((p) => {
    if (p.size === size && p.total > 0) setModelProgress(p.loaded >= p.total ? null : p.loaded / p.total);
  }), [size]);

  const stopTimer = useCallback(() => { if (tick.current) window.clearInterval(tick.current); tick.current = null; }, []);

  // release the microphone if the page is left mid-recording
  useEffect(() => () => { stopTimer(); recording.current?.cancel(); }, [stopTimer]);

  const fail = useCallback((kindOfError: VoiceErrorKind) => {
    stopTimer(); setError(kindOfError); setPhase('error'); setModelProgress(null);
  }, [stopTimer]);

  const finish = useCallback(async () => {
    const rec = recording.current;
    if (!rec || busy.current) return;
    busy.current = true;
    recording.current = null;
    stopTimer();
    setPhase('transcribing');
    try {
      const audio = await rec.stop();
      const clip = { seconds: audio.length / SAMPLE_RATE, silent: rms(audio) < SILENCE_RMS };
      // silence is not sent to Whisper at all (it invents words on silence)
      const heard = clip.silent ? '' : cleanTranscript((await transcribe(audio, lang, size)).text);
      setResult(extractAnswer(kind, heard, clip));
      setPhase('confirm');
    } catch (err) {
      fail(err instanceof RecorderError || err instanceof WhisperError ? err.kind : 'failed');
    } finally {
      busy.current = false;
      setModelProgress(null);
    }
  }, [lang, size, kind, fail, stopTimer]);

  const start = useCallback(async () => {
    if (!voiceSupported()) return fail('unsupported');
    setError(null);
    setResult(null);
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
    loadModel(size).catch(() => {});
  }, [finish, size, fail]);

  /** The mic button: start when idle (or after an error), stop when recording. Ignored while busy or confirming. */
  const toggle = useCallback(() => {
    if (phase === 'recording') void finish();
    else if (phase === 'idle' || phase === 'error') void start();
  }, [phase, finish, start]);

  /** "Use this answer": the only path that hands an answer to the page. */
  const accept = useCallback(() => {
    if (phase !== 'confirm' || result?.status !== 'ok') return;
    const answer = result;
    setResult(null);
    setPhase('idle');
    onConfirm(answer);
  }, [phase, result, onConfirm]);

  /** "Say it again". */
  const retry = useCallback(() => { setResult(null); void start(); }, [start]);

  /** "Type instead": close the voice step and let the page focus its text box. */
  const typeInstead = useCallback(() => {
    recording.current?.cancel();
    recording.current = null;
    stopTimer();
    setResult(null);
    setError(null);
    setPhase('idle');
    onTypeInstead?.();
  }, [onTypeInstead, stopTimer]);

  /** Esc while recording: throw the recording away. */
  const cancel = useCallback(() => {
    recording.current?.cancel();
    recording.current = null;
    stopTimer();
    setPhase('idle');
    setError(null);
  }, [stopTimer]);

  return { phase, seconds, error, result, modelProgress, toggle, accept, retry, typeInstead, cancel };
}
