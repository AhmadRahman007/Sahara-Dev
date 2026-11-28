// FILE: frontend/lib/voice/useVoiceInput.ts | VOICE INPUT: THE RECORD -> TEXT STATE MACHINE FOR THE MIC BUTTON
//
//   idle --tap--> recording --tap (or 30 s)--> transcribing --> idle (text handed to onText)
//                     |                              |
//                     +--------- error <-------------+   (mic blocked, no mic, silence, model missing, failure)
//
// The text is only handed to the caller, which puts it in the message box. Nothing is ever sent automatically.

'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { cleanTranscript, rms, SILENCE_RMS, VOICE_MODEL_SIZE, type VoiceErrorKind, type VoiceLang, type WhisperSize } from './audio';
import { RecorderError, startRecording, voiceSupported, type Recording } from './recorder';
import { loadModel, onProgress, transcribe, WhisperError } from './whisperClient';

export type VoicePhase = 'idle' | 'starting' | 'recording' | 'transcribing' | 'error';

export function useVoiceInput({ lang, onText, size = VOICE_MODEL_SIZE }: {
  lang: VoiceLang;
  onText: (text: string) => void;
  size?: WhisperSize;
}) {
  const [phase, setPhase] = useState<VoicePhase>('idle');
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<VoiceErrorKind | null>(null);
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

  const fail = useCallback((kind: VoiceErrorKind) => {
    stopTimer(); setError(kind); setPhase('error'); setModelProgress(null);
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
      if (rms(audio) < SILENCE_RMS) return fail('silence');
      const { text } = await transcribe(audio, lang, size);
      const clean = cleanTranscript(text);
      if (!clean) return fail('silence');
      setPhase('idle');
      onText(clean);
    } catch (err) {
      fail(err instanceof RecorderError || err instanceof WhisperError ? err.kind : 'failed');
    } finally {
      busy.current = false;
      setModelProgress(null);
    }
  }, [lang, size, onText, fail, stopTimer]);

  const start = useCallback(async () => {
    if (!voiceSupported()) return fail('unsupported');
    setError(null);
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

  /** The mic button: start when idle (or after an error), stop when recording. Ignored while busy. */
  const toggle = useCallback(() => {
    if (phase === 'recording') void finish();
    else if (phase === 'idle' || phase === 'error') void start();
  }, [phase, finish, start]);

  const cancel = useCallback(() => {
    recording.current?.cancel();
    recording.current = null;
    stopTimer();
    setPhase('idle');
    setError(null);
  }, [stopTimer]);

  return { phase, seconds, error, modelProgress, toggle, cancel };
}
