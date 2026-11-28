// FILE: frontend/components/VoiceButton.tsx | SAHARA ONLY: SPEAK AN ANSWER TO SAHARA'S QUESTION (speech -> text in the box, never sent)
//
// Used only in Sahara's answer box (app/dashboard/chat), on the right of the input bar:
//   <VoiceButton onText={(t) => setInput((cur) => mergeIntoInput(cur, t))} disabled={sending} />
// Tap to speak, tap again to stop. The words are put in the box for the user to check and send.
// Not used by Vakil, Nisaab or any other page; there is no spoken output.
// English is transcribed; Urdu (or mixed) speech is translated to English. The audio never leaves the device.

'use client';

import { useSyncExternalStore } from 'react';
import { ERROR_TEXT, formatSeconds, MAX_SECONDS, type VoiceLang } from '@/lib/voice/audio';
import { useVoiceInput } from '@/lib/voice/useVoiceInput';
import styles from './VoiceButton.module.css';

const LANG_KEY = 'sahara.voiceLang';
const langListeners = new Set<() => void>();
let memLang: VoiceLang = 'en';   // used when the browser blocks storage
function subscribeLang(fn: () => void) {
  langListeners.add(fn);
  window.addEventListener('storage', fn);
  return () => { langListeners.delete(fn); window.removeEventListener('storage', fn); };
}
function readLang(): VoiceLang {
  try {
    const saved = window.localStorage.getItem(LANG_KEY);
    return saved === 'ur' || saved === 'en' ? saved : memLang;
  } catch { return memLang; }
}

export default function VoiceButton({ onText, disabled = false }: { onText: (text: string) => void; disabled?: boolean }) {
  // the chosen language is remembered in this browser; the server render (and no storage) means English
  const lang = useSyncExternalStore(subscribeLang, readLang, () => 'en' as VoiceLang);
  const choose = (l: VoiceLang) => {
    memLang = l;
    try { window.localStorage.setItem(LANG_KEY, l); } catch { /* storage unavailable: memLang keeps it */ }
    langListeners.forEach((fn) => fn());
  };

  const { phase, seconds, error, modelProgress, toggle, cancel } = useVoiceInput({ lang, onText });
  const recording = phase === 'recording';
  const busy = phase === 'starting' || phase === 'transcribing';

  let status = '';
  if (phase === 'starting') status = 'Opening the microphone…';
  else if (recording) status = `Listening ${formatSeconds(seconds)} / ${formatSeconds(MAX_SECONDS)} · tap to stop`;
  else if (phase === 'transcribing') {
    status = modelProgress != null
      ? `Preparing the speech model (first time only) · ${Math.round(modelProgress * 100)}%`
      : lang === 'ur' ? 'Translating to English…' : 'Turning speech into text…';
  } else if (phase === 'error' && error) status = ERROR_TEXT[error];

  return (
    <div className={styles.wrap}>
      <div className={styles.status} role="status" aria-live="polite">
        {status && <span className={phase === 'error' ? styles.error : undefined}>{status}</span>}
        {!status && lang === 'ur' && <span className={styles.note}>Urdu speech is translated to English. Check the text, especially amounts and dates, before sending.</span>}
      </div>

      <div className={styles.lang} role="group" aria-label="Speaking language">
        <button type="button" className={lang === 'en' ? styles.langOn : styles.langBtn} aria-pressed={lang === 'en'}
                onClick={() => choose('en')} disabled={recording || busy}>EN</button>
        <button type="button" className={lang === 'ur' ? styles.langOn : styles.langBtn} aria-pressed={lang === 'ur'}
                onClick={() => choose('ur')} disabled={recording || busy} lang="ur" title="Urdu (translated to English)">اردو</button>
      </div>

      <button
        type="button"
        className={recording ? styles.micOn : styles.mic}
        onClick={toggle}
        onKeyDown={(e) => { if (e.key === 'Escape' && recording) cancel(); }}
        disabled={disabled || busy}
        aria-pressed={recording}
        aria-label={recording ? 'Stop recording' : busy ? 'Working on your recording' : 'Speak your answer'}
        title={recording ? 'Stop (Esc to discard)' : 'Speak your answer'}
      >
        {busy ? <span className={styles.spinner} aria-hidden="true" /> : recording ? <StopIcon /> : <MicIcon />}
      </button>
    </div>
  );
}

function MicIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0" />
      <path d="M12 18v3" />
    </svg>
  );
}

function StopIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="5" y="5" width="14" height="14" fill="currentColor" />
    </svg>
  );
}
