// FILE: frontend/lib/voice/speak/browserVoice.ts | SAHARA READ-ALOUD: THE BROWSER'S OWN ON-DEVICE VOICES (ENGLISH)
//
// Only voices with localService === true are used: they run on the device. Online voices (for example Chrome's
// "Google ..." voices or Edge's "... Online (Natural)") send the text to a company's server, so they are never used.

export type VoiceInfo = { name: string; lang: string; onDevice: boolean; isDefault: boolean };

export function speechSupported(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window && typeof SpeechSynthesisUtterance !== 'undefined';
}

/** All voices the browser lists (they can arrive a moment after the page loads). */
export function listVoices(timeoutMs = 1500): Promise<VoiceInfo[]> {
  if (!speechSupported()) return Promise.resolve([]);
  const map = () => speechSynthesis.getVoices().map((v) => ({ name: v.name, lang: v.lang, onDevice: v.localService, isDefault: v.default }));
  const now = map();
  if (now.length) return Promise.resolve(now);
  return new Promise((resolve) => {
    const done = () => { speechSynthesis.removeEventListener('voiceschanged', done); resolve(map()); };
    speechSynthesis.addEventListener('voiceschanged', done);
    setTimeout(done, timeoutMs);
  });
}

/** The on-device voice for a language ("en", "ur"): the browser's default if it fits, else the first one. */
export function pickVoice(lang: string, preferred?: string): SpeechSynthesisVoice | null {
  if (!speechSupported()) return null;
  const fits = speechSynthesis.getVoices().filter((v) => v.localService && v.lang.toLowerCase().startsWith(lang));
  return fits.find((v) => v.name === preferred) ?? fits.find((v) => v.default) ?? fits[0] ?? null;
}

/** Speak with an on-device voice. Resolves when finished or stopped; rejects if there is no on-device voice. */
export function speakWithBrowser(text: string, lang: string, onStart?: () => void, preferred?: string): { done: Promise<void>; stop: () => void } {
  const voice = pickVoice(lang, preferred);
  if (!voice) return { done: Promise.reject(new Error(`no on-device ${lang} voice on this device`)), stop: () => {} };
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.voice = voice;
  u.lang = voice.lang;
  const done = new Promise<void>((resolve, reject) => {
    u.onstart = () => onStart?.();
    u.onend = () => resolve();
    u.onerror = (e) => (e.error === 'canceled' || e.error === 'interrupted' ? resolve() : reject(new Error(e.error)));
  });
  speechSynthesis.speak(u);
  return { done, stop: () => speechSynthesis.cancel() };
}

/** Speak sentences one after another with an on-device voice (one long utterance can stop early in some browsers). */
export function speakSentences(sentences: string[], lang: string, onStart?: () => void): { done: Promise<void>; stop: () => void } {
  let stopped = false;
  let currentStop = () => {};
  const done = (async () => {
    for (const s of sentences) {
      if (stopped) return;
      const one = speakWithBrowser(s, lang, onStart);
      currentStop = one.stop;
      await one.done;
    }
  })();
  return { done, stop: () => { stopped = true; currentStop(); } };
}
