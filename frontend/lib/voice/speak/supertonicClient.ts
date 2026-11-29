// FILE: frontend/lib/voice/speak/supertonicClient.ts | SAHARA READ-ALOUD: TALK TO THE SUPERTONIC WORKER
'use client';

import { englishSentences, prepareEnglish } from './prepare';
import type { SupertonicVoice } from './supertonic';

export type SupertonicChunk = { index: number; audio: Float32Array; sampleRate: number; seconds: number };

let worker: Worker | null = null;
let nextId = 1;

export class SupertonicError extends Error {
  constructor(public kind: 'model-missing' | 'failed', message: string) { super(message); }
}

/** English text -> audio, one sentence at a time, handed to onChunk as each is ready. */
export function speakEnglishSupertonic(text: string, { voice = 'F1', onChunk }: {
  voice?: SupertonicVoice; onChunk: (c: SupertonicChunk) => void;
}): Promise<void> {
  const sentences = englishSentences(prepareEnglish(text), 280);
  if (!sentences.length) return Promise.resolve();
  worker ??= new Worker(new URL('./supertonic.worker.ts', import.meta.url), { type: 'module' });
  const w = worker;
  const id = nextId++;
  return new Promise((resolve, reject) => {
    const onMsg = (e: MessageEvent) => {
      const m = e.data;
      if (m.id !== id) return;
      if (m.type === 'chunk') onChunk({ index: m.index, audio: m.audio, sampleRate: m.sampleRate, seconds: m.seconds });
      else {
        w.removeEventListener('message', onMsg);
        if (m.type === 'done') resolve(); else reject(new SupertonicError(m.kind, m.message));
      }
    };
    w.addEventListener('message', onMsg);
    w.postMessage({ type: 'speak', id, sentences, voice });
  });
}
