// FILE: frontend/lib/voice/speak/readAloud.ts | SAHARA READ-ALOUD: ONE REPLY AT A TIME, IN ITS OWN LANGUAGE
//
// English: the browser's default on-device voice (2026-11-30 test: Microsoft David, 2 clear and 4 mostly clear of 6).
// Urdu script: Nawa-TTS female (4 clear and 2 mostly clear of 6; the male voice 2 and 4). Roman Urdu: no voice;
// Sahara answers Roman Urdu messages in Urdu script (decided 2026-11-30), so this should be rare.
// Starting one reply stops any other that is playing. Nothing is sent anywhere.
'use client';

import { listVoices, pickVoice, speakSentences, speechSupported } from './browserVoice';
import { NAWA_SAMPLE_RATE, NawaError, speakUrdu } from './nawaClient';
import { PcmPlayer } from './player';
import { englishSentences, plainForSpeech, prepareEnglish, replyLang } from './prepare';

export type ReadState = 'idle' | 'preparing' | 'playing';
export type ReadError = 'no-voice' | 'model-missing' | 'failed';
export const URDU_SPEAKER = 'female' as const;

/** The language a reply would be read in, or null when there is no voice for it (Roman Urdu). */
export function readableLang(text: string): 'en' | 'ur' | null {
  const lang = replyLang(plainForSpeech(text));
  return lang === 'roman' ? null : lang;
}

let current: { stop: () => void } | null = null;

export function readAloud(text: string, { onState, onError }: {
  onState: (s: ReadState) => void;
  onError: (e: ReadError) => void;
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

  if (lang === 'en') {
    // the browser's voice list can arrive a moment after the page loads
    void (speechSupported() ? listVoices() : Promise.resolve([])).then(() => {
      if (stopped) return;
      if (!speechSupported() || !pickVoice('en')) { onError('no-voice'); finish(); return; }
      const s = speakSentences(englishSentences(prepareEnglish(plain)), 'en', () => { if (!stopped) onState('playing'); });
      stopInner = s.stop;
      s.done.then(finish, () => { if (!stopped) onError('failed'); finish(); });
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
