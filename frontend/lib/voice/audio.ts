// FILE: frontend/lib/voice/audio.ts | VOICE INPUT: PURE HELPERS (no React, no microphone; unit-tested)
//
// Everything here runs in the browser and nothing here sends audio anywhere.
// Whisper wants 16 kHz mono floats. English is written down as English and Urdu as Urdu (never translated): the
// answer is then read out of the text by plain code (extract.ts) and confirmed by the user before it is used.

export const SAMPLE_RATE = 16000;
/** Whisper reads 30-second windows; recording stops itself at this length so one pass is enough. */
export const MAX_SECONDS = 30;

export type VoiceLang = 'en' | 'ur';
export type WhisperSize = 'tiny' | 'base' | 'small';
/** The size the chat uses. Provisional: decided by the 30-phrase test on /dashboard/voice-test. */
export const VOICE_MODEL_SIZE: WhisperSize = 'small';   // 2026-11-28 question-set test: base left 3 of 8 Urdu yes/no answers unclear

/** Model folder under public/models/ (served by the app itself; see scripts/fetch-whisper-models.mjs). */
export function modelId(size: WhisperSize): string {
  return `onnx-community/whisper-${size}`;
}

/** Both languages are transcribed, never translated (decided 2026-11-28 after the translation test: Urdu answers
 *  lost their meaning in translation, and an Urdu speaker cannot check an English translation). */
export function whisperTask(lang: VoiceLang): { language: string; task: 'transcribe' } {
  return lang === 'ur' ? { language: 'urdu', task: 'transcribe' } : { language: 'english', task: 'transcribe' };
}

/** A spoken answer to one of Sahara's questions is short: anything longer is a runaway output. */
export const MAX_NEW_TOKENS = 64;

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

/** Whisper sometimes loops ("1.5.5.5.5..." or the same word again and again). Such output is dropped. */
export function isDegenerate(text: string): boolean {
  if (/(.{1,4})\1{7,}/.test(text.replace(/\s+/g, ''))) return true;          // a short pattern repeated 8+ times
  const words = text.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
  // the same 1 to 4 word phrase 4 or more times in a row ("good health and good health and ...")
  for (let n = 1; n <= 4; n++) {
    for (let i = 0; i + 4 * n <= words.length; i++) {
      const phrase = words.slice(i, i + n).join(' ');
      let k = 1;
      while (i + (k + 1) * n <= words.length && words.slice(i + k * n, i + (k + 1) * n).join(' ') === phrase) k++;
      if (k >= 4) return true;
    }
  }
  return false;
}

/** Tidy Whisper's text: trim, collapse spaces, drop a noise-only annotation or a runaway loop. '' = nothing usable. */
export function cleanTranscript(text: string): string {
  const t = text.replace(/\s+/g, ' ').trim();
  return NOISE_ONLY.test(t) || isDegenerate(t) ? '' : t;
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

export type VoiceErrorKind = 'unsupported' | 'denied' | 'no-mic' | 'model-missing' | 'silence' | 'failed';

/** Short, plain messages shown under the button. */
export const ERROR_TEXT: Record<VoiceErrorKind, string> = {
  unsupported: 'Voice input is not supported in this browser.',
  denied: 'Microphone access was blocked. Allow it in the browser’s site settings, then try again.',
  'no-mic': 'No microphone was found.',
  'model-missing': 'The speech model is not installed on this server yet.',
  silence: 'No answer heard. Try again a little closer to the microphone, or type your answer.',
  failed: 'Could not turn the recording into text. Please type your answer instead.',
};

/** The same messages in Urdu, shown when the user has chosen Urdu. */
export const ERROR_TEXT_UR: Record<VoiceErrorKind, string> = {
  unsupported: 'اس براؤزر میں آواز سے جواب دینا ممکن نہیں۔ براہ کرم جواب لکھیں۔',
  denied: 'مائیکروفون کی اجازت نہیں ملی۔ براؤزر کی سیٹنگ میں اجازت دیں، پھر دوبارہ کوشش کریں۔',
  'no-mic': 'کوئی مائیکروفون نہیں ملا۔',
  'model-missing': 'آواز کا ماڈل ابھی سرور پر موجود نہیں۔ براہ کرم جواب لکھیں۔',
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
