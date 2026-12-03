// FILE: frontend/components/SpeakButton.tsx | VAKIL: READ ONE ANSWER ALOUD, ON THE DEVICE
//
// One under each Vakil answer (app/dashboard/vakil):  <SpeakButton text={answer} />. Sahara has no voice since
// 2026-12-03. Vakil answers Roman Urdu questions in Urdu script, so every answer can be read.
// Tap to listen, tap again to stop; it never plays by itself. English replies use the browser's on-device voice,
// Urdu-script replies the bundled Urdu voice (lib/voice/speak). Roman Urdu replies get no button (no voice yet).
// Starting one reply stops any other. Nothing is sent anywhere.
'use client';

import { useEffect, useRef, useState } from 'react';
import { readableLang, readAloud, type ReadError, type ReadState } from '@/lib/voice/speak/readAloud';
import styles from './SpeakButton.module.css';

const T = {
  en: {
    listen: 'Read this reply aloud', stop: 'Stop reading', preparing: 'Preparing the voice',
    downloading: (p: number) => `Preparing the voice (first time only, about 400 MB), ${p}%`,
    error: { 'no-voice': 'This device has no voice for reading aloud.', 'model-missing': 'The voice is not installed on this server yet.', failed: 'Could not read this reply aloud.' },
  },
  ur: {
    listen: 'یہ جواب سنیں', stop: 'سنانا بند کریں', preparing: 'آواز تیار ہو رہی ہے',
    downloading: (p: number) => `آواز تیار ہو رہی ہے (صرف پہلی بار، تقریباً 400 MB)، ${p}%`,
    error: { 'no-voice': 'اس ڈیوائس پر پڑھ کر سنانے کی آواز موجود نہیں۔', 'model-missing': 'آواز ابھی سرور پر موجود نہیں۔', failed: 'یہ جواب پڑھ کر نہیں سنایا جا سکا۔' },
  },
} satisfies Record<'en' | 'ur', { listen: string; stop: string; preparing: string; downloading: (p: number) => string; error: Record<ReadError, string> }>;

export default function SpeakButton({ text }: { text: string }) {
  const lang = readableLang(text);
  const [state, setState] = useState<ReadState>('idle');
  const [error, setError] = useState<ReadError | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const handle = useRef<{ stop: () => void } | null>(null);

  useEffect(() => () => handle.current?.stop(), []);     // stop if the reply leaves the screen
  if (!lang) return null;
  const t = T[lang];

  function toggle() {
    if (state !== 'idle') { handle.current?.stop(); return; }
    setError(null);
    handle.current = readAloud(text, { onState: (st) => { setState(st); if (st === 'idle') setProgress(null); }, onError: setError, onProgress: setProgress });
  }

  const label = state === 'idle' ? t.listen : state === 'preparing' ? t.preparing : t.stop;
  return (
    <span className={styles.wrap} lang={lang} dir={lang === 'ur' ? 'rtl' : 'ltr'}>
      <button type="button" className={state === 'idle' ? styles.btn : styles.btnOn} onClick={toggle}
              aria-label={label} title={label} aria-pressed={state !== 'idle'}>
        {state === 'idle' ? <SpeakerIcon /> : state === 'preparing' ? <span className={styles.spinner} aria-hidden="true" /> : <StopIcon />}
      </button>
      {state === 'preparing' && progress != null && (
        <span className={styles.progress} role="status">{t.downloading(Math.round(progress * 100))}</span>
      )}
      {error && <span className={styles.error} role="status">{t.error[error]}</span>}
    </span>
  );
}

function SpeakerIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4 9h4l5-4v14l-5-4H4z" />
      <path d="M16.5 8.5a5 5 0 0 1 0 7" />
      <path d="M19 6a8.5 8.5 0 0 1 0 12" />
    </svg>
  );
}

function StopIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="5" y="5" width="14" height="14" fill="currentColor" />
    </svg>
  );
}
