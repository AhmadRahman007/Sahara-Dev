// FILE: frontend/lib/voice/audio.ts | VOICE INPUT: PURE HELPERS (no React, no microphone; unit-tested)
//
// Everything here runs in the browser and nothing here sends audio anywhere.
// Whisper wants 16 kHz mono floats. English is written down as English and Urdu as Urdu (never translated): the
// answer is then read out of the text by plain code (extract.ts) and confirmed by the user before it is used.

export const SAMPLE_RATE = 16000;
/** Whisper reads 30-second windows; recording stops itself at this length so one pass is enough. */
export const MAX_SECONDS = 30;

export type VoiceLang = 'en' | 'ur';
export type WhisperSize = 'tiny' | 'base' | 'small' | 'large-v3-turbo' | 'large-v3-turbo-q4';
/** The size the chat uses (decided by the tests on /dashboard/voice-test). */
export const VOICE_MODEL_SIZE: WhisperSize = 'small';   // 2026-11-28 question-set test: base left 3 of 8 Urdu yes/no answers unclear

/** Model folder under public/models/ (served by the app itself; see scripts/fetch-whisper-models.mjs). */
export function modelId(size: WhisperSize): string {
  return `onnx-community/whisper-${size.replace(/-q4$/, '')}`;     // both turbo variants share one folder
}

/** How each size runs. tiny/base/small: CPU (WASM), 8-bit, any browser. large-v3-turbo (809M parameters) is far
 *  too slow on the CPU, so it runs only on the graphics card through WebGPU, with a 4-bit decoder and either a
 *  half-precision encoder (about 1.3 GB, best accuracy) or a 4-bit encoder ("-q4", a much smaller download).
 *  `files` are the weight files scripts/fetch-whisper-models.mjs downloads (name prefixes, so ".onnx_data"
 *  external-data files come too). */
export const MODEL_SPEC: Record<WhisperSize, {
  device: 'wasm' | 'webgpu';
  dtype: 'q8' | { encoder_model: 'fp16' | 'q4'; decoder_model_merged: 'q4' };
  files: string[];
  approxMB: number;
}> = {
  tiny: { device: 'wasm', dtype: 'q8', files: ['onnx/encoder_model_quantized', 'onnx/decoder_model_merged_quantized'], approxMB: 39 },
  base: { device: 'wasm', dtype: 'q8', files: ['onnx/encoder_model_quantized', 'onnx/decoder_model_merged_quantized'], approxMB: 73 },
  small: { device: 'wasm', dtype: 'q8', files: ['onnx/encoder_model_quantized', 'onnx/decoder_model_merged_quantized'], approxMB: 237 },
  'large-v3-turbo': {
    device: 'webgpu', dtype: { encoder_model: 'fp16', decoder_model_merged: 'q4' },
    files: ['onnx/encoder_model_fp16', 'onnx/decoder_model_merged_q4'], approxMB: 1450,
  },
  'large-v3-turbo-q4': {
    device: 'webgpu', dtype: { encoder_model: 'q4', decoder_model_merged: 'q4' },
    files: ['onnx/encoder_model_q4', 'onnx/decoder_model_merged_q4'], approxMB: 550,
  },
};

/** True when this browser offers WebGPU (needed for large-v3-turbo). The adapter check happens in the worker. */
export function webgpuOffered(nav: object | undefined = typeof navigator === 'undefined' ? undefined : navigator): boolean {
  return !!nav && 'gpu' in nav && !!(nav as { gpu?: unknown }).gpu;
}

/** Both languages are transcribed, never translated (decided 2026-11-28 after the translation test: Urdu answers
 *  lost their meaning in translation, and an Urdu speaker cannot check an English translation). */
export function whisperTask(lang: VoiceLang): { language: string; task: 'transcribe' } {
  return lang === 'ur' ? { language: 'urdu', task: 'transcribe' } : { language: 'english', task: 'transcribe' };
}

/** Enough for a spoken question of up to 30 seconds (Urdu takes several tokens a word). Runaway loops are caught
 *  by isDegenerate(), so the cap only limits how long a loop can run. */
export const MAX_NEW_TOKENS = 160;

/** First recording format the browser supports (Chrome/Edge/Firefox: webm/opus; Safari: mp4). */
export function pickMimeType(isSupported: (type: string) => boolean): string | undefined {
  return ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'].find((t) => {
    try {
      return isSupported(t);
    } catch {
      return false;
    }
  });
}

/** Average the channels into one (decodeAudioData may return stereo). */
export function toMono(channels: Float32Array[]): Float32Array {
  if (channels.length === 0) return new Float32Array(0);
  if (channels.length === 1) return channels[0];
  const out = new Float32Array(channels[0].length);
  for (const ch of channels) for (let i = 0; i < out.length; i++) out[i] += ch[i] / channels.length;
  return out;
}

/** Root-mean-square level: below this the clip is treated as silence and Whisper is not run
 *  (Whisper invents text such as "Thank you." on silent audio). */
export const SILENCE_RMS = 0.004;
export function rms(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  return Math.sqrt(sum / samples.length);
}

// Whole-output annotations Whisper produces on noise or silence. Only an output that is entirely one of these is dropped.
const NOISE_ONLY = /^\s*[[(]\s*(blank_audio|music|silence|noise|inaudible|applause|laughter)\s*[\])]\s*$/i;
// Whisper's usual invention on near-silence in Urdu ("music"), seen in the 2026-11-29 test
const NOISE_ONLY_UR = /^\s*[[(]?\s*(موسیقی|میوزک)\s*[\])]?\s*[.۔]?\s*$/;

/** Whisper sometimes loops ("1.5.5.5.5..." or the same word again and again). Such output is dropped. */
export function isDegenerate(text: string): boolean {
  if (/(.{1,4})\1{7,}/.test(text.replace(/\s+/g, ''))) return true;          // a short pattern repeated 8+ times
  const words = text.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
  // the same 1 to 4 word phrase 4 or more times in a row ("good health and good health and ..."),
  // or a 5 to 8 word phrase 3 or more times ("بی آر این سوالات پرائز بی آر این سوالات پرائز ...")
  for (let n = 1; n <= 8; n++) {
    const need = n <= 4 ? 4 : 3;
    for (let i = 0; i + need * n <= words.length; i++) {
      const phrase = words.slice(i, i + n).join(' ');
      let k = 1;
      while (i + (k + 1) * n <= words.length && words.slice(i + k * n, i + (k + 1) * n).join(' ') === phrase) k++;
      if (k >= need) return true;
    }
  }
  return false;
}

/** Tidy Whisper's text: trim, collapse spaces, drop a noise-only annotation or a runaway loop. '' = nothing usable. */
export function cleanTranscript(text: string): string {
  const t = text.replace(/\s+/g, ' ').trim();
  return NOISE_ONLY.test(t) || NOISE_ONLY_UR.test(t) || isDegenerate(t) ? '' : t;
}

/** Put the new text into the message box: appended after what is already typed, never replacing it. */
export function mergeIntoInput(current: string, addition: string): string {
  const add = addition.trim();
  if (!add) return current;
  if (!current.trim()) return add;
  return /\s$/.test(current) ? current + add : `${current} ${add}`;
}

/** mm:ss for the recording timer. */
export function formatSeconds(total: number): string {
  const s = Math.max(0, Math.floor(total));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export type VoiceErrorKind = 'unsupported' | 'denied' | 'no-mic' | 'model-missing' | 'no-webgpu' | 'silence' | 'failed';

/** Short, plain messages shown under the button. */
export const ERROR_TEXT: Record<VoiceErrorKind, string> = {
  unsupported: 'Voice input is not supported in this browser.',
  denied: 'Microphone access was blocked. Allow it in the browser’s site settings, then try again.',
  'no-mic': 'No microphone was found.',
  'model-missing': 'The speech model is not installed on this server yet.',
  'no-webgpu': 'This speech model needs a graphics card the browser can use (WebGPU). Please type instead.',
  silence: 'No answer heard. Try again a little closer to the microphone, or type your answer.',
  failed: 'Could not turn the recording into text. Please type your answer instead.',
};

/** The same messages in Urdu, shown when the user has chosen Urdu. */
export const ERROR_TEXT_UR: Record<VoiceErrorKind, string> = {
  unsupported: 'اس براؤزر میں آواز سے جواب دینا ممکن نہیں۔ براہ کرم جواب لکھیں۔',
  denied: 'مائیکروفون کی اجازت نہیں ملی۔ براؤزر کی سیٹنگ میں اجازت دیں، پھر دوبارہ کوشش کریں۔',
  'no-mic': 'کوئی مائیکروفون نہیں ملا۔',
  'model-missing': 'آواز کا ماڈل ابھی سرور پر موجود نہیں۔ براہ کرم جواب لکھیں۔',
  'no-webgpu': 'یہ آواز کا ماڈل اس براؤزر میں نہیں چل سکتا (WebGPU درکار ہے)۔ براہ کرم لکھیں۔',
  silence: 'کوئی جواب سنائی نہیں دیا۔ مائیکروفون کے قریب ہو کر دوبارہ بولیں، یا جواب لکھیں۔',
  failed: 'ریکارڈنگ کو متن میں نہیں بدلا جا سکا۔ براہ کرم جواب لکھیں۔',
};

/** Map a getUserMedia error to one of the kinds above. */
export function micErrorKind(err: unknown): VoiceErrorKind {
  const name = (err as { name?: string })?.name ?? '';
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'denied';
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'no-mic';
  return 'failed';
}

// ------------------------------------------------------------------ which model on this device
/** The model the chat prefers (2026-11-29 spoken-question test: half the word errors of small, about as fast on
 *  Laiba's laptop). It needs WebGPU with half-precision shaders; every other device uses VOICE_MODEL_SIZE (small). */
export const VOICE_MODEL_PREFERRED: WhisperSize = 'large-v3-turbo';

type GpuProbe = { requestAdapter(): Promise<{ features: { has(f: string): boolean } } | null> };

/** large-v3-turbo when the graphics card can run it, otherwise small. Never throws. */
export async function chooseModel(gpu: GpuProbe | undefined = typeof navigator === 'undefined'
  ? undefined : (navigator as Navigator & { gpu?: GpuProbe }).gpu): Promise<WhisperSize> {
  try {
    const adapter = gpu ? await gpu.requestAdapter() : null;
    return adapter?.features.has('shader-f16') ? VOICE_MODEL_PREFERRED : VOICE_MODEL_SIZE;
  } catch {
    return VOICE_MODEL_SIZE;
  }
}

/** With Urdu chosen, large-v3-turbo sometimes writes a short answer in the wrong alphabet ("Nei", "Vínahý",
 *  "Marge" for نہیں / جی نہیں / مارچ in the 2026-11-29 test; small never did). Such text is redone with small:
 *  accented Latin letters, or no Urdu letter at all. (An answer said in English with Urdu chosen is redone too,
 *  which only costs time.) */
export function wrongScript(text: string, lang: VoiceLang): boolean {
  const t = text.trim();
  if (lang !== 'ur' || !t) return false;
  return /[\u00C0-\u024F]/.test(t) || !/[\u0600-\u06FF]/.test(t);
}

// ------------------------------------------------------------------ tax-word hint
/** Whisper can be given "previous text" to steer it towards words it would otherwise mishear (the test heard
 *  "wife's gold" as "wife's school" and "Zakat" as "car"). 2026-11-29 test: with turbo it fixed both; with small it
 *  leaked hint words into the text ("سوالات" in an amount, the whole hint looping on silence). So: turbo only, and
 *  only the tax words (the word "questions" / "سوالات" leaked, so it is gone). Second question test: turbo with the
 *  hint kept 16 of 18 against 15 without it (gold right only with the hint), and its only loss came back empty, so
 *  an empty hinted result is redone without the hint (useVoiceInput). On for turbo. */
export const VOICE_USE_HINT = true;
export const HINT_MODELS: WhisperSize[] = ['large-v3-turbo', 'large-v3-turbo-q4'];
export const hintOn = (size: WhisperSize) => VOICE_USE_HINT && HINT_MODELS.includes(size);
export const HINT_TEXT: Record<VoiceLang, string> = {
  en: 'Zakat, gold, prize bonds, wealth statement, FBR, NTN, salary, bonus, pension, rent, tax return.',
  ur: 'زکوٰۃ، سونا، پرائز بانڈ، ویلتھ اسٹیٹمنٹ، ایف بی آر، این ٹی این، تنخواہ، بونس، پنشن، کرایہ، ٹیکس ریٹرن۔',
};

/** The decoder's first tokens: <|startofprev|> hint <|startoftranscript|> <|lang|> <|transcribe|> <|notimestamps|>.
 *  `encode` is the tokenizer's encode without special tokens added. */
export function hintedPrefix(encode: (text: string) => number[], lang: VoiceLang, hint = HINT_TEXT[lang]): number[] {
  const one = (t: string) => {
    const ids = encode(t);
    if (ids.length !== 1) throw new Error(`the tokenizer does not know ${t} as one token`);
    return ids[0];
  };
  return [one('<|startofprev|>'), ...encode(` ${hint.trim()}`),
    one('<|startoftranscript|>'), one(lang === 'ur' ? '<|ur|>' : '<|en|>'), one('<|transcribe|>'), one('<|notimestamps|>')];
}

/** The generated output repeats the prefix; keep only what came after it. */
export function afterPrefix(sequence: number[], prefix: number[]): number[] {
  for (let i = 0; i < prefix.length; i++) {
    if (sequence[i] !== prefix[i]) throw new Error('the output does not start with the hint prefix');
  }
  return sequence.slice(prefix.length);
}
