// FILE: frontend/lib/voice/whisper.worker.ts | VOICE INPUT: WHISPER IN A BACKGROUND WORKER (audio never leaves the browser)
//
// Messages in:  { type: 'load', size }                         -> load the model (progress messages while files arrive)
//               { type: 'run', id, size, lang, audio }           -> 16 kHz mono Float32Array -> text (transcribed, never translated)
// Messages out: { type: 'progress', size, loaded, total }       (bytes, summed over the model files)
//               { type: 'ready', size, device }
//               { type: 'result', id, text, seconds, device }
//               { type: 'error', id?, kind, message }            kind: 'model-missing' | 'no-webgpu' | 'failed'
//
// Privacy: remote models are switched off and the ONNX runtime's WASM files are served from /ort/, so the worker
// only ever fetches from this app's own origin. Without these two settings Transformers.js would download from
// huggingface.co and cdn.jsdelivr.net.

import { env, pipeline, type AutomaticSpeechRecognitionPipeline } from '@huggingface/transformers';
import { MAX_NEW_TOKENS, MODEL_SPEC, modelId, whisperTask, type VoiceLang, type WhisperSize } from './audio';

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

const loaded = new Map<WhisperSize, Promise<AutomaticSpeechRecognitionPipeline>>();

class NoWebGPU extends Error {}

/** large-v3-turbo needs a WebGPU adapter, and a half-precision encoder needs the adapter's 'shader-f16' feature. */
async function checkWebGPU(size: WhisperSize): Promise<void> {
  const spec = MODEL_SPEC[size];
  if (spec.device !== 'webgpu') return;
  const gpu = (self.navigator as Navigator & { gpu?: { requestAdapter(): Promise<{ features: Set<string> } | null> } }).gpu;
  const adapter = gpu ? await gpu.requestAdapter() : null;
  if (!adapter) throw new NoWebGPU('WebGPU is not available in this browser or on this graphics card.');
  const needsF16 = typeof spec.dtype === 'object' && spec.dtype.encoder_model === 'fp16';
  if (needsF16 && !adapter.features.has('shader-f16')) {
    throw new NoWebGPU("This graphics card does not offer 'shader-f16', which the half-precision model needs.");
  }
}

function load(size: WhisperSize): Promise<AutomaticSpeechRecognitionPipeline> {
  let p = loaded.get(size);
  if (!p) {
    const files = new Map<string, { loaded: number; total: number }>();
    const spec = MODEL_SPEC[size];
    p = checkWebGPU(size).then(() => pipeline('automatic-speech-recognition', modelId(size), {
      device: spec.device,
      dtype: spec.dtype,
      progress_callback: (info: { status?: string; file?: string; loaded?: number; total?: number }) => {
        if (info.status !== 'progress' || !info.file) return;
        files.set(info.file, { loaded: info.loaded ?? 0, total: info.total ?? 0 });
        let l = 0, t = 0;
        for (const f of files.values()) { l += f.loaded; t += f.total; }
        self.postMessage({ type: 'progress', size, loaded: l, total: t });
      },
    }) as Promise<AutomaticSpeechRecognitionPipeline>);
    p.catch(() => loaded.delete(size));        // a failed load can be retried
    loaded.set(size, p);
  }
  return p;
}

function kindOf(err: unknown): 'model-missing' | 'no-webgpu' | 'failed' {
  if (err instanceof NoWebGPU) return 'no-webgpu';
  const m = String((err as Error)?.message ?? err);
  return /not found locally|allowRemoteModels|404|Could not locate file/i.test(m) ? 'model-missing' : 'failed';
}

self.onmessage = async (e: MessageEvent<InMsg>) => {
  const msg = e.data;
  if (msg.type === 'load') {
    try {
      await load(msg.size);
      self.postMessage({ type: 'ready', size: msg.size, device: MODEL_SPEC[msg.size].device });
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
      self.postMessage({ type: 'result', id: msg.id, text, seconds: (performance.now() - t0) / 1000, device: MODEL_SPEC[msg.size].device });
    } catch (err) {
      self.postMessage({ type: 'error', id: msg.id, kind: kindOf(err), message: String((err as Error)?.message ?? err) });
    }
  }
};
