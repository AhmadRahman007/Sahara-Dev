// FILE: frontend/components/VoiceButton.tsx | SAHARA ONLY: ANSWER SAHARA'S QUESTION BY VOICE, THEN CONFIRM
//
// Used only for Sahara's intake questions (app/dashboard/chat). Not used by Vakil or Nisaab; there is no spoken output.
// Voice is offered only for yes / no and taxpayer-type questions; amounts, months and counts are typed.
//   <VoiceButton kind="yes_no" onConfirm={(a) => setInput(a.fillText)} onTypeInstead={() => inputRef.current?.focus()} />
// Tap to speak, tap again to stop. The answer is read out of what was said (lib/voice/extract.ts) and shown for
// confirmation. Only "Use this answer" fills it in; nothing is ever sent by this button. "Type instead" is always offered.
// English is written down as English, Urdu as Urdu (never translated). The audio never leaves the device.

'use client';

import { useEffect, useRef, useSyncExternalStore } from 'react';
import { ERROR_TEXT, ERROR_TEXT_UR, formatSeconds, MAX_SECONDS, type VoiceLang } from '@/lib/voice/audio';
import { VOICE_KINDS, type VoiceKind } from '@/lib/voice/extract';
import { useVoiceInput, type ConfirmedAnswer } from '@/lib/voice/useVoiceInput';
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

// Every label in both languages. Plain words only: no tick or cross symbols, no dashes.
const T = {
  en: {
    speak: 'Speak your answer', stop: 'Stop recording', working: 'Working on your answer',
    opening: 'Opening the microphone...', listening: (s: string) => `Listening ${s}. Tap to stop.`,
    understanding: 'Working on your answer. This can take 10 to 15 seconds.', preparing: (p: number) => `Preparing the speech model (first time only), ${p}%`,
    yourAnswer: 'Your answer:', heard: 'We heard:', unclear: 'Sorry, the answer was not clear.', noAnswer: 'No answer heard.',
    use: 'Use this answer', again: 'Say it again', type: 'Type instead', note: '',
  },
  ur: {
    speak: 'اپنا جواب بولیں', stop: 'ریکارڈنگ روکیں', working: 'آپ کے جواب پر کام ہو رہا ہے',
    opening: 'مائیکروفون کھل رہا ہے...', listening: (s: string) => `سن رہے ہیں ${s}۔ روکنے کے لیے دبائیں۔`,
    understanding: 'آپ کے جواب پر کام ہو رہا ہے۔ اس میں 10 سے 15 سیکنڈ لگ سکتے ہیں۔', preparing: (p: number) => `آواز کا ماڈل تیار ہو رہا ہے (صرف پہلی بار)، ${p}%`,
    yourAnswer: 'آپ کا جواب:', heard: 'ہم نے سنا:', unclear: 'معاف کیجیے، جواب واضح نہیں تھا۔', noAnswer: 'کوئی جواب سنائی نہیں دیا۔',
    use: 'یہ جواب درست ہے', again: 'دوبارہ بولیں', type: 'خود لکھیں',
    note: 'اپنا جواب اردو میں بولیں۔ جواب درج کرنے سے پہلے آپ سے تصدیق کی جائے گی۔',
  },
};

export default function VoiceButton({ kind, onConfirm, onTypeInstead, disabled = false }: {
  kind: VoiceKind;
  onConfirm: (answer: ConfirmedAnswer) => void;
  onTypeInstead?: () => void;
  disabled?: boolean;
}) {
  // the chosen language is remembered in this browser; the server render (and no storage) means English
  const lang = useSyncExternalStore(subscribeLang, readLang, () => 'en' as VoiceLang);
  const choose = (l: VoiceLang) => {
    memLang = l;
    try { window.localStorage.setItem(LANG_KEY, l); } catch { /* storage unavailable: memLang keeps it */ }
    langListeners.forEach((fn) => fn());
  };
  const t = T[lang];
  const offered = (VOICE_KINDS as readonly string[]).includes(kind);   // a plain-JS caller could pass 'amount'

  const { phase, seconds, error, result, modelProgress, toggle, accept, retry, typeInstead, cancel } =
    useVoiceInput({ lang, kind, onConfirm, onTypeInstead });
  const recording = phase === 'recording';
  const busy = phase === 'starting' || phase === 'transcribing';
  const confirming = phase === 'confirm' && result != null;

  // move keyboard focus to the first choice when the confirmation opens
  const firstChoice = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (confirming) firstChoice.current?.focus(); }, [confirming]);

  if (!offered) return null;

  let status = '';
  if (phase === 'starting') status = t.opening;
  else if (recording) status = t.listening(`${formatSeconds(seconds)} / ${formatSeconds(MAX_SECONDS)}`);
  else if (phase === 'transcribing') status = modelProgress != null ? t.preparing(Math.round(modelProgress * 100)) : t.understanding;
  else if (phase === 'error' && error) status = (lang === 'ur' ? ERROR_TEXT_UR : ERROR_TEXT)[error];

  return (
    <div className={styles.wrap} dir="ltr">
      {confirming ? (
        <div className={styles.card} role="group" aria-label={t.yourAnswer} aria-live="polite" dir={lang === 'ur' ? 'rtl' : 'ltr'}
             lang={lang === 'ur' ? 'ur' : 'en'}>
          {result.status === 'ok' ? (
            <>
              <div className={styles.cardLabel}>{t.yourAnswer}</div>
              <div className={styles.answer}>
                <div lang="en" dir="ltr">{result.english}</div>
                <div lang="ur" dir="rtl" className={styles.answerUr}>{result.urdu}</div>
              </div>
            </>
          ) : (
            <div className={styles.cardLabel}>{result.status === 'no_answer' ? t.noAnswer : t.unclear}</div>
          )}
          {result.heard && (
            <div className={styles.heard}>
              {t.heard} <span dir="auto">&ldquo;{result.heard}&rdquo;</span>
            </div>
          )}
          <div className={styles.choices}>
            {result.status === 'ok' && (
              <button type="button" ref={firstChoice} className={styles.primary} onClick={accept}>{t.use}</button>
            )}
            <button type="button" ref={result.status === 'ok' ? undefined : firstChoice} className={styles.secondary} onClick={retry}>{t.again}</button>
            <button type="button" className={styles.secondary} onClick={typeInstead}>{t.type}</button>
          </div>
        </div>
      ) : (
        <div className={styles.status} role="status" aria-live="polite" dir={lang === 'ur' ? 'rtl' : 'ltr'}>
          {status && <span className={phase === 'error' ? styles.error : undefined}>{status}</span>}
          {!status && t.note && <span className={styles.note}>{t.note}</span>}
        </div>
      )}

      <div className={styles.lang} role="group" aria-label="Speaking language">
        <button type="button" className={lang === 'en' ? styles.langOn : styles.langBtn} aria-pressed={lang === 'en'}
                onClick={() => choose('en')} disabled={recording || busy || confirming}>EN</button>
        <button type="button" className={lang === 'ur' ? styles.langOn : styles.langBtn} aria-pressed={lang === 'ur'}
                onClick={() => choose('ur')} disabled={recording || busy || confirming} lang="ur" title="Urdu">اردو</button>
      </div>

      <button
        type="button"
        className={recording ? styles.micOn : styles.mic}
        onClick={toggle}
        onKeyDown={(e) => { if (e.key === 'Escape' && recording) cancel(); }}
        disabled={disabled || busy || confirming}
        aria-pressed={recording}
        aria-label={recording ? t.stop : busy ? t.working : t.speak}
        title={recording ? t.stop : t.speak}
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
