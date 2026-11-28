// FILE: frontend/lib/voice/whisper.worker.ts | VOICE INPUT: WHISPER IN A BACKGROUND WORKER (audio never leaves the browser)
//
// Messages in:  { type: 'load', size }                         -> load the model (progress messages while files arrive)
//               { type: 'run', id, size, lang, audio }           -> 16 kHz mono Float32Array -> text (transcribed, never translated)
// Messages out: { type: 'progress', size, loaded, total }       (bytes, summed over the model files)
//               { type: 'ready', size, device }
//               { type: 'result', id, text, seconds, device }
//               { type: 'error', id?, kind, message }            kind: 'model-missing' | 'failed'
//
// Privacy: remote models are switched off and the ONNX runtime's WASM files are served from /ort/, so the worker
// only ever fetches from this app's own origin. Without these two settings Transformers.js would download from
// huggingface.co and cdn.jsdelivr.net.

import { env, pipeline, type AutomaticSpeechRecognitionPipeline } from '@huggingface/transformers';
import { MAX_NEW_TOKENS, modelId, whisperTask, type VoiceLang, type WhisperSize } from './audio';

env.allowRemoteModels = false;
env.allowLocalModels = true;
env.localModelPath = '/models/';
const wasm = env.backends.onnx?.wasm;
if (wasm) {
  wasm.wasmPaths = {
    mjs: '/ort/ort-wasm-simd-threaded.asyncify.mjs',
    wasm: '/ort/ort-wasm-simd-threaded.asyncify.wasm',
  };
}

type InMsg =
  | { type: 'load'; size: WhisperSize }
  | { type: 'run'; id: number; size: WhisperSize; lang: VoiceLang; audio: Float32Array };

const DEVICE = 'wasm' as const;  // CPU, 8-bit weights: works in every browser; WebGPU can be added if speed needs it
const loaded = new Map<WhisperSize, Promise<AutomaticSpeechRecognitionPipeline>>();

function load(size: WhisperSize): Promise<AutomaticSpeechRecognitionPipeline> {
  let p = loaded.get(size);
  if (!p) {
    const files = new Map<string, { loaded: number; total: number }>();
    p = pipeline('automatic-speech-recognition', modelId(size), {
      device: DEVICE,
      dtype: 'q8',
      progress_callback: (info: { status?: string; file?: string; loaded?: number; total?: number }) => {
        if (info.status !== 'progress' || !info.file) return;
        files.set(info.file, { loaded: info.loaded ?? 0, total: info.total ?? 0 });
        let l = 0, t = 0;
        for (const f of files.values()) { l += f.loaded; t += f.total; }
        self.postMessage({ type: 'progress', size, loaded: l, total: t });
      },
    }) as Promise<AutomaticSpeechRecognitionPipeline>;
    p.catch(() => loaded.delete(size));        // a failed load can be retried
    loaded.set(size, p);
  }
  return p;
}

function kindOf(err: unknown): 'model-missing' | 'failed' {
  const m = String((err as Error)?.message ?? err);
  return /not found locally|allowRemoteModels|404|Could not locate file/i.test(m) ? 'model-missing' : 'failed';
}

self.onmessage = async (e: MessageEvent<InMsg>) => {
  const msg = e.data;
  if (msg.type === 'load') {
    try {
      await load(msg.size);
      self.postMessage({ type: 'ready', size: msg.size, device: DEVICE });
    } catch (err) {
      self.postMessage({ type: 'error', kind: kindOf(err), message: String((err as Error)?.message ?? err) });
    }
    return;
  }
  if (msg.type === 'run') {
    try {
      const asr = await load(msg.size);
      const t0 = performance.now();
      const out = await asr(msg.audio, { ...whisperTask(msg.lang), return_timestamps: false, max_new_tokens: MAX_NEW_TOKENS });
      const text = Array.isArray(out) ? out.map((o) => o.text).join(' ') : out.text;
      self.postMessage({ type: 'result', id: msg.id, text, seconds: (performance.now() - t0) / 1000, device: DEVICE });
    } catch (err) {
      self.postMessage({ type: 'error', id: msg.id, kind: kindOf(err), message: String((err as Error)?.message ?? err) });
    }
  }
};
