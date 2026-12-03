// FILE: frontend/components/VoiceButton.tsx | VAKIL: ASK BY VOICE, THEN CONFIRM
//
// Used in Vakil's question box (app/dashboard/vakil, ask only, assistant="vakil"). Sahara no longer has voice
// (decided 2026-12-03: Sahara only files; all questions go to Vakil). The yes / no answer mode below is no longer
// used by any page; it is kept, with its tests, in case answering by voice comes back. Not used by Nisaab.
//   yes / no and taxpayer-type questions (answer or ask):
//     <VoiceButton kind="yes_no" onConfirm={(a) => setInput(a.fillText)} onAsk={askSahara} onTypeInstead={focusBox} />
//   every other question (ask only; amounts, months and counts are typed):
//     <VoiceButton onAsk={askSahara} onTypeInstead={focusBox} />
//   Vakil (ask only; an Urdu question is translated to English for the law search on the server):
//     <VoiceButton assistant="vakil" onAsk={askVakil} onTypeInstead={focusBox} />
// Tap to speak, tap again to stop. The words heard are shown in an editable box. "Use this answer" appears only when
// the words hold a clear answer (lib/voice/extract.ts); "Ask Sahara this" hands the words to the chat as a question.
// Nothing happens until the user presses one of them. English is written down as English, Urdu as Urdu (never
// translated). The audio never leaves the device.

'use client';

import { useEffect, useRef, useSyncExternalStore } from 'react';
import { ERROR_TEXT, ERROR_TEXT_UR, formatSeconds, MAX_SECONDS, MODEL_SPEC, type VoiceLang } from '@/lib/voice/audio';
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
    speak: 'Speak your answer or ask a question', speakAsk: 'Ask Sahara a question by voice', stop: 'Stop recording',
    working: 'Working on your answer',
    opening: 'Opening the microphone...', listening: (s: string) => `Listening ${s}. Tap to stop.`,
    understanding: 'Working on your answer. This can take 10 to 20 seconds.',
    preparing: (p: number, size: string) => `Preparing the speech model (first time only, about ${size}), ${p}%`,
    yourAnswer: 'Your answer:', heard: 'We heard:', unclear: 'Sorry, the answer was not clear.', noAnswer: 'No answer heard.',
    yourQuestion: 'Your question:', soundsLikeQuestion: 'This sounds like a question.',
    edit: 'You can correct the words before using them.',
    use: 'Use this answer', ask: 'Ask Sahara this', again: 'Say it again', type: 'Type instead', note: '',
  },
  ur: {
    speak: 'اپنا جواب بولیں یا سوال پوچھیں', speakAsk: 'سہارا سے بول کر سوال پوچھیں', stop: 'ریکارڈنگ روکیں',
    working: 'آپ کے جواب پر کام ہو رہا ہے',
    opening: 'مائیکروفون کھل رہا ہے...', listening: (s: string) => `سن رہے ہیں ${s}۔ روکنے کے لیے دبائیں۔`,
    understanding: 'آپ کے جواب پر کام ہو رہا ہے۔ اس میں 10 سے 20 سیکنڈ لگ سکتے ہیں۔',
    preparing: (p: number, size: string) => `آواز کا ماڈل تیار ہو رہا ہے (صرف پہلی بار، تقریباً ${size})، ${p}%`,
    yourAnswer: 'آپ کا جواب:', heard: 'ہم نے سنا:', unclear: 'معاف کیجیے، جواب واضح نہیں تھا۔', noAnswer: 'کوئی جواب سنائی نہیں دیا۔',
    yourQuestion: 'آپ کا سوال:', soundsLikeQuestion: 'یہ ایک سوال لگتا ہے۔',
    edit: 'استعمال سے پہلے آپ الفاظ درست کر سکتے ہیں۔',
    use: 'یہ جواب درست ہے', ask: 'سہارا سے یہ پوچھیں', again: 'دوبارہ بولیں', type: 'خود لکھیں',
    note: 'اردو میں بولیں۔ کچھ بھی درج یا بھیجنے سے پہلے آپ سے تصدیق کی جائے گی۔',
  },
};

// The same labels for Vakil's question box, where the mic is for asking only.
const VAKIL = {
  en: { speakAsk: 'Ask Vakil a question by voice', ask: 'Ask Vakil this' },
  ur: { speakAsk: 'وکیل سے بول کر سوال پوچھیں', ask: 'وکیل سے یہ پوچھیں' },
};

export default function VoiceButton({ kind, onConfirm, onAsk, onTypeInstead, disabled = false, assistant = 'sahara' }: {
  /** yes / no or taxpayer type: the answer can be given by voice. Left out: the mic is for asking only. */
  kind?: VoiceKind;
  onConfirm?: (answer: ConfirmedAnswer) => void;
  /** "Ask Sahara this": the (corrected) words, and the language they were spoken in */
  onAsk: (question: string, lang: VoiceLang) => void;
  onTypeInstead?: () => void;
  disabled?: boolean;
  /** whose labels to show: "Ask Sahara this" (default) or "Ask Vakil this" */
  assistant?: 'sahara' | 'vakil';
}) {
  // the chosen language is remembered in this browser; the server render (and no storage) means English
  const lang = useSyncExternalStore(subscribeLang, readLang, () => 'en' as VoiceLang);
  const choose = (l: VoiceLang) => {
    memLang = l;
    try { window.localStorage.setItem(LANG_KEY, l); } catch { /* storage unavailable: memLang keeps it */ }
    langListeners.forEach((fn) => fn());
  };
  const t = assistant === 'vakil' ? { ...T[lang], ...VAKIL[lang] } : T[lang];
  // only yes / no and taxpayer type are answered by voice; any other kind (a plain-JS caller) means ask only
  const answerKind = kind && (VOICE_KINDS as readonly string[]).includes(kind) ? kind : undefined;

  const { phase, seconds, error, text, setText, result, question, modelProgress, activeSize, toggle, accept, ask, retry, typeInstead, cancel } =
    useVoiceInput({ lang, kind: answerKind, onConfirm, onAsk, onTypeInstead });
  const recording = phase === 'recording';
  const busy = phase === 'starting' || phase === 'transcribing';
  const confirming = phase === 'confirm';
  const answer = result?.status === 'ok' ? result : null;
  const answerFirst = answer != null && !question;   // a clear answer that does not sound like a question
  const nothingHeard = result?.status === 'no_answer';

  // move keyboard focus to the first choice when the confirmation opens
  const firstChoice = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (confirming) firstChoice.current?.focus(); }, [confirming]);

  let status = '';
  if (phase === 'starting') status = t.opening;
  else if (recording) status = t.listening(`${formatSeconds(seconds)} / ${formatSeconds(MAX_SECONDS)}`);
  else if (phase === 'transcribing') {
    const mb = activeSize ? MODEL_SPEC[activeSize].approxMB : 0;
    status = modelProgress != null
      ? t.preparing(Math.round(modelProgress * 100), mb >= 1000 ? `${(mb / 1000).toFixed(1)} GB` : `${mb} MB`)
      : t.understanding;
  }
  else if (phase === 'error' && error) status = (lang === 'ur' ? ERROR_TEXT_UR : ERROR_TEXT)[error];

  return (
    <div className={styles.wrap} dir="ltr">
      {confirming ? (
        <div className={styles.card} role="group" aria-label={answer ? t.yourAnswer : t.yourQuestion} aria-live="polite"
             dir={lang === 'ur' ? 'rtl' : 'ltr'} lang={lang === 'ur' ? 'ur' : 'en'}
             onKeyDown={(e) => { if (e.key === 'Escape') typeInstead(); }}>
          {answer ? (
            <>
              <div className={styles.cardLabel}>{t.yourAnswer}</div>
              <div className={styles.answer}>
                <div lang="en" dir="ltr">{answer.english}</div>
                <div lang="ur" dir="rtl" className={styles.answerUr}>{answer.urdu}</div>
              </div>
            </>
          ) : nothingHeard ? (
            <div className={styles.cardLabel}>{t.noAnswer}</div>
          ) : (
            <div className={styles.cardLabel}>
              {!answerKind ? t.yourQuestion : question ? t.soundsLikeQuestion : `${t.unclear} ${t.yourQuestion}`}
            </div>
          )}
          {!nothingHeard && (
            <label className={styles.heard}>
              <span>{answer ? t.heard : t.edit}</span>
              <textarea className={styles.words} value={text} dir="auto" rows={Math.min(4, Math.max(2, Math.ceil(text.length / 40)))}
                        onChange={(e) => setText(e.target.value)} aria-label={t.edit} />
            </label>
          )}
          <div className={styles.choices}>
            {answerFirst && (
              <button type="button" ref={firstChoice} className={styles.primary} onClick={accept}>{t.use}</button>
            )}
            {!nothingHeard && (
              <button type="button" ref={answerFirst ? undefined : firstChoice}
                      className={answerFirst ? styles.secondary : styles.primary} onClick={ask} disabled={!text.trim()}>{t.ask}</button>
            )}
            {answer && !answerFirst && (
              <button type="button" className={styles.secondary} onClick={accept}>{t.use}</button>
            )}
            <button type="button" ref={nothingHeard ? firstChoice : undefined} className={styles.secondary} onClick={retry}>{t.again}</button>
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
        aria-label={recording ? t.stop : busy ? t.working : answerKind ? t.speak : t.speakAsk}
        title={recording ? t.stop : answerKind ? t.speak : t.speakAsk}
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
