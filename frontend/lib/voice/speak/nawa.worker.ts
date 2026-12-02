// FILE: frontend/lib/voice/speak/nawa.worker.ts | SAHARA READ-ALOUD: URDU SPEECH ON THE DEVICE (NAWA-TTS, MIT)
//
// Messages in:  { type: 'speak', id, text, speaker: 'female' | 'male', pace }   text: already normalised and chunked
// Messages out: { type: 'chunk', id, index, audio: Float32Array (22.05 kHz), seconds }  one per chunk, in order
//               { type: 'done', id } | { type: 'error', id, kind: 'model-missing' | 'failed', message }
// Model files are served by this app from /models/mahwizzzz/Nawa-TTS/ (scripts/fetch-tts-models.mjs); the ONNX
// runtime's WASM from /ort/. Nothing is fetched from anywhere else, and no text leaves the device.

import * as ort from 'onnxruntime-web/wasm';
import { nawaEncode } from './prepare';

export const NAWA_DIR = '/models/mahwizzzz/Nawa-TTS/';
export const NAWA_FILE = 'nawa_int8.onnx';
export const NAWA_SPEAKERS = { female: 0, male: 1 } as const;

ort.env.wasm.wasmPaths = '/ort/';
ort.env.wasm.numThreads = 1;

type Tok = { strategy: 'grapheme' | 'aspirate'; symbols: string[] };
let ready: Promise<{ session: ort.InferenceSession; tok: Tok }> | null = null;

class MissingModel extends Error {}

function load() {
  ready ??= (async () => {
    const res = await fetch(`${NAWA_DIR}tokenizer.json`);
    if (!res.ok) throw new MissingModel(`tokenizer.json: HTTP ${res.status}`);
    const tok = (await res.json()) as Tok;
    const model = await fetch(`${NAWA_DIR}${NAWA_FILE}`);
    if (!model.ok) throw new MissingModel(`${NAWA_FILE}: HTTP ${model.status}`);
    const session = await ort.InferenceSession.create(new Uint8Array(await model.arrayBuffer()), { executionProviders: ['wasm'] });
    return { session, tok };
  })();
  ready.catch(() => { ready = null; });
  return ready;
}

self.onmessage = async (e: MessageEvent<{ type: 'speak'; id: number; chunks: string[]; speaker: 'female' | 'male'; pace: number }>) => {
  const msg = e.data;
  if (msg.type !== 'speak') return;
  try {
    const { session, tok } = await load();
    for (let i = 0; i < msg.chunks.length; i++) {
      const ids = nawaEncode(msg.chunks[i], tok);
      if (!ids.length) continue;
      const t0 = performance.now();
      const out = await session.run({
        tokens: new ort.Tensor('int64', BigInt64Array.from(ids.map(BigInt)), [1, ids.length]),
        speaker: new ort.Tensor('int64', BigInt64Array.from([BigInt(NAWA_SPEAKERS[msg.speaker])]), [1]),
        pace: new ort.Tensor('float32', Float32Array.from([msg.pace]), [1]),
      });
      const raw = out[session.outputNames[0]].data as Float32Array;
      const audio = raw.map((v) => Math.max(-1, Math.min(1, v)));
      self.postMessage({ type: 'chunk', id: msg.id, index: i, audio, seconds: (performance.now() - t0) / 1000 }, { transfer: [audio.buffer] });
    }
    self.postMessage({ type: 'done', id: msg.id });
  } catch (err) {
    self.postMessage({ type: 'error', id: msg.id, kind: err instanceof MissingModel ? 'model-missing' : 'failed', message: String((err as Error)?.message ?? err) });
  }
};
