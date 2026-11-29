// FILE: frontend/app/dashboard/voice-test/read-aloud/page.tsx | SAHARA READ-ALOUD: WHICH VOICES ARE GOOD ENOUGH
//
// Plays Sahara-style replies with every on-device option and lets the tester mark each one clear, mostly clear or
// unclear. English: the browser's own on-device voices, and Supertonic 3 (node scripts/fetch-tts-models.mjs supertonic). Urdu script: Nawa-TTS (needs: node scripts/fetch-tts-models.mjs)
// and any on-device Urdu voice the browser has. Roman Urdu: no voice yet. Nothing is sent anywhere; the CSV holds only
// the sample ids, choices, marks and timings.
'use client';

import Link from 'next/link';
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { listVoices, pickVoice, speakWithBrowser, speechSupported, type VoiceInfo } from '@/lib/voice/speak/browserVoice';
import { NAWA_SAMPLE_RATE, NawaError, speakUrdu } from '@/lib/voice/speak/nawaClient';
import { PcmPlayer } from '@/lib/voice/speak/player';
import { SUPERTONIC_STEPS, SUPERTONIC_VOICES, type SupertonicDevice, type SupertonicVoice } from '@/lib/voice/speak/supertonic';
import { webgpuOffered } from '@/lib/voice/audio';
import { SupertonicError, speakEnglishSupertonic } from '@/lib/voice/speak/supertonicClient';
import { nawaNormalize, prepareEnglish, prepareUrdu, replyLang, unreadLatin, type ReplyLang } from '@/lib/voice/speak/prepare';
import { csvRow } from '@/lib/voice/score';
import SpeakButton from '@/components/SpeakButton';
import styles from '../voicetest.module.css';

// Sample replies in Sahara's style. They are for listening only, not tax advice.
const SAMPLES: { id: string; text: string }[] = [
  { id: 'e1', text: 'Your salary of Rs 1,200,000 has been noted. I will work out the tax once all your answers are in.' },
  { id: 'e2', text: 'The Zakat your bank deducted is shown on its certificate. Please enter that amount here.' },
  { id: 'e3', text: 'If a return is filed late, FBR can charge a penalty. Keep your NTN and CNIC ready when you file on IRIS.' },
  { id: 'e4', text: 'Now, back to my question: did you file a tax return last year?' },
  { id: 'e5', text: 'You entered school fees of 2,50,000 rupees for two children, and a bonus of Rs 45,600.' },
  { id: 'e6', text: 'Prize bonds and gold are listed in your wealth statement.' },
  { id: 'u1', text: 'آپ کی تنخواہ Rs 1,200,000 درج کر لی گئی ہے۔ تمام جوابات کے بعد میں ٹیکس کا حساب لگاؤں گا۔' },
  { id: 'u2', text: 'بینک کی کاٹی ہوئی زکوٰۃ کی رقم اس کے سرٹیفکیٹ میں لکھی ہوتی ہے۔ وہ رقم یہاں درج کریں۔' },
  { id: 'u3', text: 'اگر ریٹرن دیر سے جمع ہو تو FBR جرمانہ لگا سکتا ہے۔ اپنا NTN اور شناختی کارڈ نمبر ساتھ رکھیں۔' },
  { id: 'u4', text: 'اب واپس میرے سوال کی طرف: کیا آپ نے پچھلے سال ٹیکس ریٹرن جمع کروائی تھی؟' },
  { id: 'u5', text: 'دو بچوں کی اسکول فیس 2,50,000 روپے اور بونس Rs 45,600 درج کیا گیا ہے۔' },
  { id: 'u6', text: 'پرائز بانڈ اور سونا آپ کی ویلتھ اسٹیٹمنٹ میں ظاہر ہوتے ہیں۔' },
  { id: 'r1', text: 'Aap ki salary Rs 1,200,000 darj kar li gayi hai.' },
  { id: 'r2', text: 'Ab wapas mere sawal ki taraf: kya aap ne pichle saal return file ki thi?' },
];

type Engine = 'browser-en' | 'supertonic' | 'browser-ur' | 'nawa-female' | 'nawa-male';
const ENGINE_LABEL: Record<Engine, string> = {
  'browser-en': 'browser voice (English, on device)', supertonic: 'Supertonic 3 (English, bundled)',
  'browser-ur': 'browser voice (Urdu, on device)',
  'nawa-female': 'Nawa, female', 'nawa-male': 'Nawa, male',
};
type Mark = 'clear' | 'mostly' | 'unclear';
const noop = () => () => {};
const clock = () => performance.now();   // only called from click handlers
type Timing = { firstSound: number; total: number };

function enginesFor(lang: ReplyLang, hasUrduBrowser: boolean): Engine[] {
  if (lang === 'en') return ['browser-en', 'supertonic'];
  if (lang === 'ur') return ['nawa-female', 'nawa-male', ...(hasUrduBrowser ? ['browser-ur' as const] : [])];
  return [];
}

export default function ReadAloudTestPage() {
  const [voices, setVoices] = useState<VoiceInfo[]>([]);
  const [enVoice, setEnVoice] = useState('');
  const [stVoice, setStVoice] = useState<SupertonicVoice>('M1');
  const gpu = useSyncExternalStore(noop, () => webgpuOffered(), () => false);
  const [stDevicePick, setStDevice] = useState<SupertonicDevice | null>(null);
  const stDevice: SupertonicDevice = stDevicePick ?? (gpu ? 'webgpu' : 'wasm');
  const [stSteps, setStSteps] = useState(SUPERTONIC_STEPS);
  // results are kept per setting, so trying another one does not overwrite earlier marks
  const keyOf = (id: string, engine: Engine) => engine === 'supertonic' ? `${id}|supertonic|${stVoice}|${stDevice}|${stSteps}` : `${id}|${engine}`;
  const [playing, setPlaying] = useState<string | null>(null);     // `${id}|${engine}`
  const [timing, setTiming] = useState<Record<string, Timing>>({});
  const [marks, setMarks] = useState<Record<string, Mark>>({});
  const [error, setError] = useState<string | null>(null);
  const [own, setOwn] = useState('');
  const stopRef = useRef<() => void>(() => {});

  const supported = useSyncExternalStore(noop, speechSupported, () => true);
  useEffect(() => { void listVoices().then(setVoices); }, []);
  const local = voices.filter((v) => v.onDevice);
  const enLocal = local.filter((v) => v.lang.toLowerCase().startsWith('en'));
  const hasUrduBrowser = local.some((v) => v.lang.toLowerCase().startsWith('ur'));
  const samples = useMemo(() => [...SAMPLES, ...(own.trim() ? [{ id: 'own', text: own.trim() }] : [])], [own]);

  function stop() { stopRef.current(); stopRef.current = () => {}; setPlaying(null); }

  async function play(id: string, text: string, engine: Engine) {
    stop();
    setError(null);
    const key = keyOf(id, engine);
    setPlaying(key);
    const t0 = clock();
    let first = 0;
    const started = () => { if (!first) first = clock() - t0; };
    try {
      if (engine === 'browser-en' || engine === 'browser-ur') {
        const s = speakWithBrowser(engine === 'browser-en' ? prepareEnglish(text) : prepareUrdu(text),
          engine === 'browser-en' ? 'en' : 'ur', started, engine === 'browser-en' ? enVoice || undefined : undefined);
        stopRef.current = s.stop;
        await s.done;
      } else if (engine === 'supertonic') {
        let player: PcmPlayer | null = null;
        let cancelled = false;
        stopRef.current = () => { cancelled = true; player?.stop(); };
        const plays: Promise<void>[] = [];
        await speakEnglishSupertonic(text, {
          voice: stVoice, device: stDevice, steps: stSteps,
          onChunk: (c) => {
            if (cancelled) return;
            player ??= new PcmPlayer(c.sampleRate);
            started();
            plays.push(player.play(c.audio));
          },
        });
        await Promise.all(plays);
      } else {
        const player = new PcmPlayer(NAWA_SAMPLE_RATE);
        let cancelled = false;
        stopRef.current = () => { cancelled = true; player.stop(); };
        const plays: Promise<void>[] = [];
        await speakUrdu(text, {
          speaker: engine === 'nawa-male' ? 'male' : 'female',
          onChunk: (c) => { if (cancelled) return; started(); plays.push(player.play(c.audio)); },
        });
        await Promise.all(plays);
      }
      setTiming((t) => ({ ...t, [key]: { firstSound: first / 1000, total: (clock() - t0) / 1000 } }));
    } catch (e) {
      setError(e instanceof NawaError && e.kind === 'model-missing'
        ? 'The Urdu voice is not installed. In frontend/, run:  node scripts/fetch-tts-models.mjs'
        : e instanceof SupertonicError && e.kind === 'model-missing'
        ? 'Supertonic is not installed. In frontend/, run:  node scripts/fetch-tts-models.mjs supertonic'
        : `${ENGINE_LABEL[engine]}: ${(e as Error).message}`);
    } finally {
      setPlaying((p) => (p === key ? null : p));
    }
  }

  function downloadCsv() {
    const lines = [csvRow(['id', 'language', 'engine', 'voice', 'mark', 'first_sound_seconds', 'total_seconds'])];
    const byId = new Map(samples.map((x) => [x.id, x.text]));
    for (const key of [...new Set([...Object.keys(marks), ...Object.keys(timing)])].sort()) {
      const [id, engine, ...rest] = key.split('|');
      const text = byId.get(id);
      if (text == null) continue;
      const voice = engine === 'browser-en' ? (pickVoice('en', enVoice || undefined)?.name ?? '')
        : engine === 'browser-ur' ? (pickVoice('ur')?.name ?? '')
        : engine === 'supertonic' ? `supertonic-3 ${rest[0]} ${rest[1]} ${rest[2]} steps` : 'nawa_int8';
      lines.push(csvRow([id, replyLang(text), engine, voice, marks[key] ?? '',
        timing[key]?.firstSound.toFixed(2) ?? '', timing[key]?.total.toFixed(2) ?? '']));
    }
    const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'sahara_read_aloud.csv';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  return (
    <main className={styles.main}>
      <h1 className={styles.title}>Sahara voice: reading replies aloud</h1>
      <p className={styles.sub}>
        Play each reply with each voice and mark it: clear, mostly clear, or unclear. Listen especially to amounts,
        abbreviations (FBR, NTN) and tax words. Everything plays on this device; online voices are listed but never used.
        Other tests: <Link href="/dashboard/voice-test">answers</Link>, <Link href="/dashboard/voice-test/questions">questions</Link>.
      </p>

      <section className={styles.card}>
        <h2 className={styles.setTitle}>Voices in this browser</h2>
        {!supported && <p className={styles.error}>This browser has no speech output.</p>}
        <p className={styles.meta}>
          On this device: {local.length} ({enLocal.length} English, {hasUrduBrowser ? 'an' : 'no'} Urdu). Online, not used: {voices.length - local.length}.
        </p>
        <label className={styles.pick}>English voice:{' '}
          <select value={enVoice} onChange={(e) => setEnVoice(e.target.value)}>
            <option value="">the default on-device English voice</option>
            {enLocal.map((v) => <option key={v.name} value={v.name}>{v.name} ({v.lang})</option>)}
          </select>
        </label>
        <label className={styles.pick}>Supertonic voice:{' '}
          <select value={stVoice} onChange={(e) => setStVoice(e.target.value as SupertonicVoice)}>
            {SUPERTONIC_VOICES.map((v) => <option key={v} value={v}>{v.startsWith('F') ? 'female' : 'male'} {v}</option>)}
          </select>
          <span className={styles.meta}> (the first play loads the model, which takes a while)</span>
        </label>
        <label className={styles.pick}>Supertonic runs on:{' '}
          <select value={stDevice} onChange={(e) => setStDevice(e.target.value as SupertonicDevice)}>
            <option value="webgpu" disabled={!gpu}>graphics card (WebGPU){gpu ? '' : ': not offered here'}</option>
            <option value="wasm">processor (CPU)</option>
          </select>{' '}steps:{' '}
          <select value={stSteps} onChange={(e) => setStSteps(Number(e.target.value))}>
            {[8, 5, 3].map((n) => <option key={n} value={n}>{n}{n === SUPERTONIC_STEPS ? ' (default)' : ''}</option>)}
          </select>
        </label>
        <details>
          <summary className={styles.meta}>All voices</summary>
          <table className={styles.table}>
            <thead><tr><th>Name</th><th>Language</th><th>Runs</th></tr></thead>
            <tbody>{voices.map((v) => (
              <tr key={`${v.name}|${v.lang}`}><td>{v.name}</td><td>{v.lang}</td><td>{v.onDevice ? 'on this device' : 'online (not used)'}</td></tr>
            ))}</tbody>
          </table>
        </details>
      </section>

      <section className={styles.card}>
        <h2 className={styles.setTitle}>Replies</h2>
        <label className={styles.pick}>Try your own text:{' '}
          <input type="text" dir="auto" value={own} onChange={(e) => setOwn(e.target.value)} style={{ width: '70%' }} />
        </label>
        <table className={styles.table}>
          <thead><tr><th style={{ width: '45%' }}>Reply / what will be spoken</th><th>Voices</th></tr></thead>
          <tbody>
            {samples.map((s) => {
              const lang = replyLang(s.text);
              const spoken = lang === 'en' ? prepareEnglish(s.text) : lang === 'ur' ? nawaNormalize(prepareUrdu(s.text)) : '';
              const skipped = lang === 'ur' ? unreadLatin(prepareUrdu(s.text)) : [];
              const engines = enginesFor(lang, hasUrduBrowser);
              return (
                <tr key={s.id}>
                  <td>
                    <div className={styles.ref}>{s.id}, {lang === 'en' ? 'English' : lang === 'ur' ? 'Urdu' : 'Roman Urdu'}</div>
                    <div className={styles.say} dir="auto">{s.text}</div>
                    {spoken && spoken !== s.text && <div className={styles.meta} dir="auto">spoken as: {spoken}</div>}
                    {skipped.length > 0 && <div className={styles.wrong_shown}>not read: {skipped.join(', ')}</div>}
                    <div className={styles.meta} style={{ marginTop: 6 }}>the button as it appears under a reply: <SpeakButton text={s.text} /></div>
                  </td>
                  <td>
                    {engines.length === 0 && <span className={styles.meta}>No Roman Urdu voice yet (see the README).</span>}
                    {engines.map((engine) => {
                      const key = keyOf(s.id, engine);
                      const t = timing[key];
                      return (
                        <div key={engine} style={{ marginBottom: 10 }}>
                          <button type="button" className={playing === key ? styles.btnOn : styles.btn}
                                  onClick={() => (playing === key ? stop() : void play(s.id, s.text, engine))}>
                            {playing === key ? 'Stop' : `Play: ${ENGINE_LABEL[engine]}`}
                          </button>
                          {t && <span className={styles.meta}> first sound after {t.firstSound.toFixed(1)} s</span>}
                          <div className={styles.judge} role="group" aria-label={`${s.id}, ${ENGINE_LABEL[engine]}`}>
                            {(['clear', 'mostly', 'unclear'] as Mark[]).map((m) => (
                              <button key={m} type="button" className={marks[key] === m ? styles.judgeOn : styles.judgeBtn}
                                      aria-pressed={marks[key] === m} onClick={() => setMarks((x) => ({ ...x, [key]: m }))}>
                                {m === 'mostly' ? 'mostly clear' : m}
                              </button>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <div className={styles.actions}>
          <button type="button" className={styles.btn} onClick={downloadCsv} disabled={Object.keys(marks).length === 0}>
            Download results (CSV)
          </button>
        </div>
        {error && <p className={styles.error} role="alert">{error}</p>}
      </section>
    </main>
  );
}
