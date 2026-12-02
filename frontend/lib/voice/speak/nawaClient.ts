// FILE: frontend/lib/voice/speak/nawaClient.ts | SAHARA READ-ALOUD: TALK TO THE NAWA WORKER
'use client';

import { nawaNormalize, prepareUrdu, urduChunks } from './prepare';

export const NAWA_SAMPLE_RATE = 22050;
export type NawaChunk = { index: number; audio: Float32Array; seconds: number };

let worker: Worker | null = null;
let nextId = 1;

function getWorker(): Worker {
  worker ??= new Worker(new URL('./nawa.worker.ts', import.meta.url), { type: 'module' });
  return worker;
}

export class NawaError extends Error {
  constructor(public kind: 'model-missing' | 'failed', message: string) { super(message); }
}

/** Urdu text -> audio pieces, one per sentence, handed to onChunk as soon as each is ready. */
export function speakUrdu(text: string, { speaker = 'female', pace = 1, onChunk }: {
  speaker?: 'female' | 'male'; pace?: number; onChunk: (c: NawaChunk) => void;
}): Promise<void> {
  const chunks = urduChunks(nawaNormalize(prepareUrdu(text)));
  if (!chunks.length) return Promise.resolve();
  const w = getWorker();
  const id = nextId++;
  return new Promise((resolve, reject) => {
    const onMsg = (e: MessageEvent) => {
      const m = e.data;
      if (m.id !== id) return;
      if (m.type === 'chunk') onChunk({ index: m.index, audio: m.audio, seconds: m.seconds });
      else {
        w.removeEventListener('message', onMsg);
        if (m.type === 'done') resolve(); else reject(new NawaError(m.kind, m.message));
      }
    };
    w.addEventListener('message', onMsg);
    w.postMessage({ type: 'speak', id, chunks, speaker, pace });
  });
}
