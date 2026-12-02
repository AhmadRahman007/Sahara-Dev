// FILE: frontend/lib/voice/speak/supertonic.ts | SAHARA READ-ALOUD: SUPERTONIC 3 (ENGLISH CANDIDATE), ON THE DEVICE
//
// A TypeScript port of web/helper.js from https://github.com/supertone-inc/supertonic
// (MIT licence, Copyright (c) 2025 Supertone Inc.). Changes from the original: typed arrays instead of nested
// arrays, one text at a time, English only, and chunking left to prepare.ts (englishSentences).
// The model weights are under the BigScience OpenRAIL-M licence (use-based restrictions apply; the licence file is
// downloaded with the weights by scripts/fetch-tts-models.mjs). Runs in a worker (supertonic.worker.ts).

import * as ort from 'onnxruntime-web/webgpu';   // the WebGPU build also runs on the CPU (WASM)
import { supertonicIds, supertonicText } from './supertonicText';

export const SUPERTONIC_DIR = '/models/supertone-oss-archive/supertonic-3/';
export const SUPERTONIC_VOICES = ['F1', 'F2', 'F3', 'F4', 'F5', 'M1', 'M2', 'M3', 'M4', 'M5'] as const;
export type SupertonicVoice = (typeof SUPERTONIC_VOICES)[number];
export const SUPERTONIC_STEPS = 8;      // the upstream demo's default
export const SUPERTONIC_SPEED = 1.05;   // the upstream demo's default
export type SupertonicDevice = 'webgpu' | 'wasm';

type Cfgs = { ae: { sample_rate: number; base_chunk_size: number }; ttl: { chunk_compress_factor: number; latent_dim: number } };
type Style = { ttl: ort.Tensor; dp: ort.Tensor };

export const SUPERTONIC_APPROX_BYTES = 398e6;   // the four model files (about 400 MB)
const CACHE = 'sahara-voices';

/** A model file from Cache Storage, or fetched from this app (with progress) and then cached. */
async function cachedBytes(url: string, onBytes: (loaded: number, total: number) => void): Promise<Uint8Array> {
  const cache = typeof caches === 'undefined' ? null : await caches.open(CACHE).catch(() => null);
  const hit = await cache?.match(url);
  if (hit) {
    const b = new Uint8Array(await hit.arrayBuffer());
    onBytes(b.length, b.length);
    return b;
  }
  const r = await fetch(url);
  if (!r.ok || !r.body) throw new Error(`missing ${url.split('/').slice(-2).join('/')} (HTTP ${r.status})`);
  const total = Number(r.headers.get('content-length')) || 0;
  const reader = r.body.getReader();
  const parts: Uint8Array[] = [];
  let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    got += value.length;
    onBytes(got, Math.max(total, got));
  }
  const bytes = new Uint8Array(got);
  let at = 0;
  for (const p of parts) { bytes.set(p, at); at += p.length; }
  await cache?.put(url, new Response(bytes, { headers: { 'content-type': 'application/octet-stream' } })).catch(() => {});
  return bytes;
}

function gaussian(): number {
  const u1 = Math.max(0.0001, Math.random());
  return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * Math.random());
}

export class Supertonic {
  private constructor(
    private cfgs: Cfgs, private indexer: number[],
    private dp: ort.InferenceSession, private enc: ort.InferenceSession,
    private est: ort.InferenceSession, private voc: ort.InferenceSession,
  ) {}

  get sampleRate() { return this.cfgs.ae.sample_rate; }

  /** onProgress(loaded, total) in bytes while the model files are fetched (only the first time: after that they
   *  come from the browser's Cache Storage, "sahara-voices"). */
  static async load(device: SupertonicDevice = 'wasm', onProgress?: (loaded: number, total: number) => void, dir = SUPERTONIC_DIR): Promise<Supertonic> {
    const json = async <T,>(f: string): Promise<T> => {
      const r = await fetch(`${dir}${f}`);
      if (!r.ok) throw new Error(`missing ${f} (HTTP ${r.status})`);
      return r.json() as Promise<T>;
    };
    const files = ['duration_predictor.onnx', 'text_encoder.onnx', 'vector_estimator.onnx', 'vocoder.onnx'];
    const loaded = new Map<string, number>(), totals = new Map<string, number>();
    const report = () => {
      const sum = (m: Map<string, number>) => [...m.values()].reduce((a, b) => a + b, 0);
      onProgress?.(sum(loaded), Math.max(sum(totals), SUPERTONIC_APPROX_BYTES));
    };
    const cfgs = await json<Cfgs>('onnx/tts.json');
    const indexer = await json<number[]>('onnx/unicode_indexer.json');
    const sessions: ort.InferenceSession[] = [];
    for (const f of files) {
      const bytes = await cachedBytes(`${dir}onnx/${f}`, (l, t) => { loaded.set(f, l); totals.set(f, t); report(); });
      sessions.push(await ort.InferenceSession.create(bytes, { executionProviders: [device] }));
    }
    const [dp, enc, est, voc] = sessions;
    return new Supertonic(cfgs, indexer, dp, enc, est, voc);
  }

  static async loadStyle(name: SupertonicVoice, dir = SUPERTONIC_DIR): Promise<Style> {
    const r = await fetch(`${dir}voice_styles/${name}.json`);
    if (!r.ok) throw new Error(`missing voice_styles/${name}.json (HTTP ${r.status})`);
    const s = await r.json() as { style_ttl: { dims: number[]; data: unknown[] }; style_dp: { dims: number[]; data: unknown[] } };
    const t = (x: { dims: number[]; data: unknown[] }) =>
      new ort.Tensor('float32', Float32Array.from((x.data as number[]).flat(Infinity) as number[]), [1, x.dims[1], x.dims[2]]);
    return { ttl: t(s.style_ttl), dp: t(s.style_dp) };
  }

  /** One sentence -> audio (port of TextToSpeech._infer for a single text). */
  async synth(sentence: string, style: Style, steps = SUPERTONIC_STEPS, speed = SUPERTONIC_SPEED): Promise<Float32Array> {
    const ids = supertonicIds(supertonicText(sentence, 'en'), this.indexer);
    const n = ids.length;
    const textIds = new ort.Tensor('int64', BigInt64Array.from(ids.map(BigInt)), [1, n]);
    const textMask = new ort.Tensor('float32', new Float32Array(n).fill(1), [1, 1, n]);

    const dpOut = await this.dp.run({ text_ids: textIds, style_dp: style.dp, text_mask: textMask });
    const duration = (dpOut.duration.data as Float32Array)[0] / speed;
    const encOut = await this.enc.run({ text_ids: textIds, style_ttl: style.ttl, text_mask: textMask });

    const sr = this.cfgs.ae.sample_rate;
    const chunk = this.cfgs.ae.base_chunk_size * this.cfgs.ttl.chunk_compress_factor;
    const latentLen = Math.floor((Math.floor(duration * sr) + chunk - 1) / chunk);
    const latentDim = this.cfgs.ttl.latent_dim * this.cfgs.ttl.chunk_compress_factor;
    let xt = new Float32Array(latentDim * latentLen);
    for (let i = 0; i < xt.length; i++) xt[i] = gaussian();     // the mask is all ones for a single text
    const latentMask = new ort.Tensor('float32', new Float32Array(latentLen).fill(1), [1, 1, latentLen]);
    const total = new ort.Tensor('float32', Float32Array.of(steps), [1]);

    for (let step = 0; step < steps; step++) {
      const out = await this.est.run({
        noisy_latent: new ort.Tensor('float32', xt, [1, latentDim, latentLen]), text_emb: encOut.text_emb,
        style_ttl: style.ttl, latent_mask: latentMask, text_mask: textMask,
        current_step: new ort.Tensor('float32', Float32Array.of(step), [1]), total_step: total,
      });
      xt = Float32Array.from(out.denoised_latent.data as Float32Array);
    }
    const vocOut = await this.voc.run({ latent: new ort.Tensor('float32', xt, [1, latentDim, latentLen]) });
    return Float32Array.from(vocOut.wav_tts.data as Float32Array, (v) => Math.max(-1, Math.min(1, v)));
  }
}
