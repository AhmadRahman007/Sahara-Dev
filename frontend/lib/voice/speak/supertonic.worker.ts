// FILE: frontend/lib/voice/speak/supertonic.worker.ts | SAHARA READ-ALOUD: SUPERTONIC IN A WORKER
//
// In:  { type: 'speak', id, sentences: string[], voice, steps?, speed? }   sentences: already prepared English
// Out: { type: 'chunk', id, index, audio: Float32Array, sampleRate, seconds } per sentence, in order
//      { type: 'done', id } | { type: 'error', id, kind: 'model-missing' | 'failed', message }
// Files come from this app only (/models/supertone-oss-archive/supertonic-3/, /ort/). No text leaves the device.

import * as ort from 'onnxruntime-web/wasm';
import { Supertonic, type SupertonicVoice } from './supertonic';

ort.env.wasm.wasmPaths = '/ort/';
ort.env.wasm.numThreads = 1;

let model: Promise<Supertonic> | null = null;
const styles = new Map<SupertonicVoice, ReturnType<typeof Supertonic.loadStyle>>();

self.onmessage = async (e: MessageEvent<{ type: 'speak'; id: number; sentences: string[]; voice: SupertonicVoice; steps?: number; speed?: number }>) => {
  const msg = e.data;
  if (msg.type !== 'speak') return;
  try {
    model ??= Supertonic.load();
    model.catch(() => { model = null; });
    if (!styles.has(msg.voice)) {
      const s = Supertonic.loadStyle(msg.voice);
      styles.set(msg.voice, s);
      s.catch(() => styles.delete(msg.voice));
    }
    const [tts, style] = [await model, await styles.get(msg.voice)!];
    for (let i = 0; i < msg.sentences.length; i++) {
      const t0 = performance.now();
      const audio = await tts.synth(msg.sentences[i], style, msg.steps, msg.speed);
      self.postMessage({ type: 'chunk', id: msg.id, index: i, audio, sampleRate: tts.sampleRate, seconds: (performance.now() - t0) / 1000 },
        { transfer: [audio.buffer] });
    }
    self.postMessage({ type: 'done', id: msg.id });
  } catch (err) {
    const message = String((err as Error)?.message ?? err);
    self.postMessage({ type: 'error', id: msg.id, kind: message.startsWith('missing ') ? 'model-missing' : 'failed', message });
  }
};
