// FILE: frontend/lib/voice/speak/readAloud.ts | SAHARA READ-ALOUD: ONE REPLY AT A TIME, IN ITS OWN LANGUAGE
//
// English: Supertonic 3 (voice M1, 8 steps) on devices with a WebGPU graphics card: 2026-11-30 tests, clear on all 6
// English samples in two rounds, first sound after 2.3 to 2.9 s on Laiba's laptop; about 400 MB, downloaded the first
// time it is used and then kept in the browser. Everywhere else, and if Supertonic fails, the browser's default
// on-device voice (Microsoft David on Windows: mostly clear on all 6, first sound almost at once).
// Urdu script: Nawa-TTS female (4 clear and 2 mostly clear of 6; the male voice 2 and 4). Roman Urdu: no voice;
// Sahara answers Roman Urdu messages in Urdu script (decided 2026-11-30), so this should be rare.
// Starting one reply stops any other that is playing. Nothing is sent anywhere.
'use client';

import { listVoices, pickVoice, speakSentences, speechSupported } from './browserVoice';
import { NAWA_SAMPLE_RATE, NawaError, speakUrdu } from './nawaClient';
import { PcmPlayer } from './player';
import { SupertonicError, speakEnglishSupertonic } from './supertonicClient';
import { englishSentences, plainForSpeech, prepareEnglish, replyLang } from './prepare';

export type ReadState = 'idle' | 'preparing' | 'playing';
export type ReadError = 'no-voice' | 'model-missing' | 'failed';
export const URDU_SPEAKER = 'female' as const;
/** Set to false to read English with the on-device voice only. */
export const ENGLISH_BUNDLED_VOICE = true;
export const ENGLISH_VOICE = { voice: 'M1', steps: 8 } as const;

// Supertonic for English only where WebGPU works; once it fails on this page, the on-device voice from then on.
let supertonicFailed = false;
async function englishEngine(): Promise<'supertonic' | 'browser'> {
  if (!ENGLISH_BUNDLED_VOICE || supertonicFailed) return 'browser';
  try {
    const gpu = (navigator as Navigator & { gpu?: { requestAdapter(): Promise<unknown> } }).gpu;
    return gpu && (await gpu.requestAdapter()) ? 'supertonic' : 'browser';
  } catch {
    return 'browser';
  }
}

/** The language a reply would be read in, or null when there is no voice for it (Roman Urdu). */
export function readableLang(text: string): 'en' | 'ur' | null {
  const lang = replyLang(plainForSpeech(text));
  return lang === 'roman' ? null : lang;
}

let current: { stop: () => void } | null = null;

export function readAloud(text: string, { onState, onError, onProgress }: {
  onState: (s: ReadState) => void;
  onError: (e: ReadError) => void;
  /** share of a voice model downloaded (0..1), first time only; null when done */
  onProgress?: (share: number | null) => void;
}): { stop: () => void } {
  current?.stop();
  const plain = plainForSpeech(text);
  const lang = readableLang(text);
  let stopped = false;
  let stopInner = () => {};
  const handle = {
    stop: () => {
      if (stopped) return;
      stopped = true;
      stopInner();
      if (current === handle) current = null;
      onState('idle');
    },
  };
  current = handle;
  const finish = () => { if (!stopped) handle.stop(); };
  onState('preparing');

  const withBrowserVoice = () => {
    // the browser's voice list can arrive a moment after the page loads
    void (speechSupported() ? listVoices() : Promise.resolve([])).then(() => {
      if (stopped) return;
      if (!speechSupported() || !pickVoice('en')) { onError('no-voice'); finish(); return; }
      const s = speakSentences(englishSentences(prepareEnglish(plain)), 'en', () => { if (!stopped) onState('playing'); });
      stopInner = s.stop;
      s.done.then(finish, () => { if (!stopped) onError('failed'); finish(); });
    });
  };

  if (lang === 'en') {
    void englishEngine().then((engine) => {
      if (stopped) return;
      if (engine === 'browser') return withBrowserVoice();
      let player: PcmPlayer | null = null;
      stopInner = () => player?.stop();
      const plays: Promise<void>[] = [];
      speakEnglishSupertonic(plain, {
        ...ENGLISH_VOICE, device: 'webgpu',
        onProgress: (p) => { if (!stopped) onProgress?.(p >= 1 ? null : p); },
        onChunk: (c) => {
          if (stopped) return;
          onProgress?.(null);
          player ??= new PcmPlayer(c.sampleRate);
          onState('playing');
          plays.push(player.play(c.audio));
        },
      }).then(() => Promise.all(plays)).then(finish, (e) => {
        // Supertonic could not run here (not installed, no graphics memory ...): this reply, and every later one, with
        // the on-device voice
        onProgress?.(null);
        supertonicFailed = true;
        if (stopped) return;
        if (!(e instanceof SupertonicError) && plays.length) { onError('failed'); finish(); return; }
        player?.stop();
        withBrowserVoice();
      });
    });
  } else if (lang === 'ur') {
    const player = new PcmPlayer(NAWA_SAMPLE_RATE);
    stopInner = () => player.stop();
    const plays: Promise<void>[] = [];
    speakUrdu(plain, {
      speaker: URDU_SPEAKER,
      onChunk: (c) => { if (stopped) return; onState('playing'); plays.push(player.play(c.audio)); },
    }).then(() => Promise.all(plays)).then(finish, (e) => {
      if (!stopped) onError(e instanceof NawaError && e.kind === 'model-missing' ? 'model-missing' : 'failed');
      finish();
    });
  } else {
    onError('no-voice');
    finish();
  }
  return handle;
}
