// FILE: frontend/lib/voice/whisperClient.ts | VOICE INPUT: ONE SHARED WHISPER WORKER FOR THE WHOLE APP
// Browser-only. The worker is started on first use, so pages that never use voice never download the model.

import type { VoiceErrorKind, VoiceLang, WhisperSize } from './audio';

export type Progress = { size: WhisperSize; loaded: number; total: number };
export type Transcript = { text: string; seconds: number; device: string };
export class WhisperError extends Error {
  constructor(public kind: VoiceErrorKind, message: string) { super(message); }
}

let worker: Worker | null = null;
let nextId = 1;
const pending = new Map<number, { resolve: (t: Transcript) => void; reject: (e: WhisperError) => void }>();
const loads = new Map<WhisperSize, { resolve: () => void; reject: (e: WhisperError) => void }[]>();
const progressListeners = new Set<(p: Progress) => void>();

function getWorker(): Worker {
  if (worker) return worker;
  worker = new Worker(new URL('./whisper.worker.ts', import.meta.url), { type: 'module' });
  worker.onmessage = (e: MessageEvent) => {
    const m = e.data;
    if (m.type === 'progress') {
      progressListeners.forEach((fn) => fn({ size: m.size, loaded: m.loaded, total: m.total }));
    } else if (m.type === 'ready') {
      (loads.get(m.size) ?? []).forEach((w) => w.resolve());
      loads.delete(m.size);
    } else if (m.type === 'result') {
      pending.get(m.id)?.resolve({ text: m.text, seconds: m.seconds, device: m.device });
      pending.delete(m.id);
    } else if (m.type === 'error') {
      const err = new WhisperError(m.kind, m.message);
      if (m.id != null) {
        pending.get(m.id)?.reject(err);
        pending.delete(m.id);
      } else {
        loads.forEach((waiters) => waiters.forEach((w) => w.reject(err)));
        loads.clear();
      }
    }
  };
  worker.onerror = (e) => {
    const err = new WhisperError('failed', e.message || 'The speech worker stopped.');
    pending.forEach((p) => p.reject(err));
    pending.clear();
    loads.forEach((waiters) => waiters.forEach((w) => w.reject(err)));
    loads.clear();
    worker = null;
  };
  return worker;
}

export function onProgress(fn: (p: Progress) => void): () => void {
  progressListeners.add(fn);
  return () => progressListeners.delete(fn);
}

/** Load (or confirm loaded) a model size. Safe to call many times. */
export function loadModel(size: WhisperSize): Promise<void> {
  const w = getWorker();
  return new Promise((resolve, reject) => {
    const waiters = loads.get(size) ?? [];
    waiters.push({ resolve, reject });
    loads.set(size, waiters);
    if (waiters.length === 1) w.postMessage({ type: 'load', size });
  });
}

/** 16 kHz mono audio -> text, written down in the language spoken (English or Urdu), never translated. */
export function transcribe(audio: Float32Array, lang: VoiceLang, size: WhisperSize, { hint = false } = {}): Promise<Transcript> {
  const w = getWorker();
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    const copy = audio.slice();          // the caller keeps its own audio (the test page runs one clip on 3 models)
    w.postMessage({ type: 'run', id, size, lang, audio: copy, hint }, [copy.buffer]);
  });
}
