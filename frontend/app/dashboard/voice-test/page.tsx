// FILE: frontend/app/dashboard/voice-test/page.tsx | SAHARA VOICE ANSWERS: WHICH WHISPER SIZE IS GOOD ENOUGH?
//
// 1. Record each of 30 spoken answers to Sahara's questions once (10 English, 10 Urdu, 10 mixed Urdu-English). Recordings stay in this tab's
//    memory only: they are not uploaded, saved or exported.
// 2. "Run tiny, base and small" runs every recording through each model in this browser, exactly as the chat would
//    (English transcribed; Urdu and mixed translated to English), and times each one.
// 3. English is scored automatically (word error rate). Urdu and mixed are translations, so rate each one by meaning.
// 4. "Download results (CSV)" saves only the text, timings and ratings, for the model-size decision.
// Needs the model files first:  npm run voice:models -- tiny base small
'use client';

import { useMemo, useRef, useState } from 'react';
import { formatSeconds, rms, SILENCE_RMS, cleanTranscript, type WhisperSize } from '@/lib/voice/audio';
import { startRecording, RecorderError, type Recording } from '@/lib/voice/recorder';
import { loadModel, onProgress, transcribe, WhisperError } from '@/lib/voice/whisperClient';
import { csvRow, LANG_FOR_SET, PHRASES, wer, type PhraseSet } from '@/lib/voice/score';
import styles from './voicetest.module.css';

const SIZES: WhisperSize[] = ['tiny', 'base', 'small'];
const SETS: { set: PhraseSet; title: string; how: string }[] = [
  { set: 'english', title: 'English', how: 'Read in English. Transcribed; scored by word error rate (WER).' },
  { set: 'urdu', title: 'Urdu', how: 'Read in Urdu. Translated to English; rate the meaning. A wrong amount, date or yes/no is "meaning lost".' },
  { set: 'mixed', title: 'Mixed Urdu and English', how: 'Read as written (Roman Urdu with English words). Translated; rate the meaning the same way.' },
];
type Rating = '' | 'kept' | 'partly' | 'lost';
type Out = { text: string; seconds: number };

export default function VoiceTestPage() {
  const clips = useRef(new Map<string, Float32Array>());
  const [clipLen, setClipLen] = useState<Record<string, number>>({});
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const rec = useRef<Recording | null>(null);
  const recId = useRef<string | null>(null);   // read by the 30-second auto-stop, which outlives this render
  const [outs, setOuts] = useState<Record<string, Partial<Record<WhisperSize, Out>>>>({});
  const [ratings, setRatings] = useState<Record<string, Rating>>({});
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  const recorded = Object.keys(clipLen).length;

  async function toggleRecord(id: string) {
    setError(null);
    if (recId.current === id && rec.current) {
      const r = rec.current;
      rec.current = null;
      recId.current = null;
      setRecordingId(null);
      try {
        const audio = await r.stop();
        if (rms(audio) < SILENCE_RMS) { setError(`${id}: nothing was heard; record it again.`); return; }
        clips.current.set(id, audio);
        setClipLen((c) => ({ ...c, [id]: audio.length / 16000 }));
      } catch (e) {
        setError(`${id}: ${(e as Error).message}`);
      }
      return;
    }
    if (recId.current) return;                     // one recording at a time
    try {
      recId.current = id;
      rec.current = await startRecording(() => { void toggleRecord(id); });
      setRecordingId(id);
    } catch (e) {
      recId.current = null;
      setError(e instanceof RecorderError ? `Microphone: ${e.kind}` : String(e));
    }
  }

  async function runAll() {
    setRunning(true);
    setError(null);
    const stop = onProgress((p) => {
      if (p.total > 0) setStatus(`Loading whisper-${p.size}: ${Math.round((100 * p.loaded) / p.total)}%`);
    });
    try {
      for (const size of SIZES) {
        setStatus(`Loading whisper-${size}…`);
        await loadModel(size);
        for (const p of PHRASES) {
          const audio = clips.current.get(p.id);
          if (!audio) continue;
          setStatus(`whisper-${size}: ${p.id}`);
          const r = await transcribe(audio, LANG_FOR_SET[p.set], size);
          setOuts((o) => ({ ...o, [p.id]: { ...o[p.id], [size]: { text: cleanTranscript(r.text), seconds: r.seconds } } }));
        }
      }
      setStatus('Done. Rate the Urdu and mixed rows, then download the CSV.');
    } catch (e) {
      const kind = e instanceof WhisperError ? e.kind : 'failed';
      setError(kind === 'model-missing'
        ? 'A model is not installed. In frontend/, run:  npm run voice:models -- tiny base small'
        : `Run failed: ${(e as Error).message}`);
      setStatus(null);
    } finally {
      stop();
      setRunning(false);
    }
  }

  const summary = useMemo(() => SIZES.map((size) => {
    const row = { size, enWer: [] as number[], kept: { urdu: 0, mixed: 0 }, rated: { urdu: 0, mixed: 0 }, secs: [] as number[], perAudioSec: [] as number[] };
    for (const p of PHRASES) {
      const o = outs[p.id]?.[size];
      if (!o) continue;
      row.secs.push(o.seconds);
      if (clipLen[p.id]) row.perAudioSec.push(o.seconds / clipLen[p.id]);
      if (p.set === 'english') row.enWer.push(wer(p.reference, o.text));
      else {
        const r = ratings[`${p.id}:${size}`];
        if (r) row.rated[p.set] += 1;
        if (r === 'kept') row.kept[p.set] += 1;
      }
    }
    return row;
  }), [outs, ratings, clipLen]);

  const median = (xs: number[]) => {
    if (!xs.length) return null;
    const s = [...xs].sort((a, b) => a - b);
    return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
  };

  function downloadCsv() {
    const lines = [csvRow(['id', 'set', 'said', 'reference', 'audio_seconds', 'model', 'output', 'seconds', 'wer', 'rating'])];
    for (const p of PHRASES) for (const size of SIZES) {
      const o = outs[p.id]?.[size];
      if (!o) continue;
      lines.push(csvRow([p.id, p.set, p.say, p.reference, (clipLen[p.id] ?? 0).toFixed(1), size, o.text, o.seconds.toFixed(2),
        p.set === 'english' ? wer(p.reference, o.text).toFixed(3) : '', ratings[`${p.id}:${size}`] ?? '']));
    }
    const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'voice_test_results.csv';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  return (
    <main className={styles.main}>
      <h1 className={styles.title}>Sahara voice answers: test</h1>
      <p className={styles.sub}>
        Each row is an answer to one of Sahara&rsquo;s questions. Record each once, in your normal voice, then run all
        three model sizes on the same recordings.
        Everything runs in this browser; the recordings are kept in memory only and are never uploaded or downloaded.
      </p>

      {SETS.map(({ set, title, how }) => (
        <section key={set} className={styles.card}>
          <h2 className={styles.setTitle}>{title}</h2>
          <p className={styles.status}>{how}</p>
          <table className={styles.table}>
            <thead>
              <tr><th style={{ width: '28%' }}>Sahara asks / you answer</th><th style={{ width: '10%' }}>Recording</th>
                {SIZES.map((s) => <th key={s}>whisper-{s}</th>)}</tr>
            </thead>
            <tbody>
              {PHRASES.filter((p) => p.set === set).map((p) => (
                <tr key={p.id}>
                  <td>
                    <div className={styles.ref}>{p.asks}</div>
                    <div className={styles.say} lang={set === 'urdu' ? 'ur' : undefined} dir={set === 'urdu' ? 'rtl' : undefined}>{p.say}</div>
                    <div className={styles.ref}>{p.id} · means: {p.reference}</div>
                  </td>
                  <td>
                    <button type="button" className={recordingId === p.id ? styles.btnOn : styles.btn}
                            onClick={() => void toggleRecord(p.id)} disabled={running || (!!recordingId && recordingId !== p.id)}>
                      {recordingId === p.id ? 'Stop' : clipLen[p.id] ? 'Redo' : 'Record'}
                    </button>
                    {clipLen[p.id] != null && <div className={styles.meta}>{formatSeconds(clipLen[p.id])}</div>}
                  </td>
                  {SIZES.map((size) => {
                    const o = outs[p.id]?.[size];
                    const key = `${p.id}:${size}`;
                    return (
                      <td key={size} className={styles.out}>
                        {o ? <>
                          <div>{o.text || <em>(nothing)</em>}</div>
                          <div className={styles.meta}>
                            {o.seconds.toFixed(1)} s{set === 'english' ? ` · WER ${(100 * wer(p.reference, o.text)).toFixed(0)}%` : ''}
                          </div>
                          {set !== 'english' && (
                            <select className={styles.rate} value={ratings[key] ?? ''} aria-label={`Meaning, ${p.id}, ${size}`}
                                    onChange={(e) => setRatings((r) => ({ ...r, [key]: e.target.value as Rating }))}>
                              <option value="">rate meaning…</option>
                              <option value="kept">meaning kept</option>
                              <option value="partly">partly</option>
                              <option value="lost">meaning lost</option>
                            </select>
                          )}
                        </> : <span className={styles.meta}>–</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}

      <section className={styles.card}>
        <h2 className={styles.setTitle}>Results</h2>
        <div className={styles.actions}>
          <button type="button" className={styles.btn} onClick={() => void runAll()} disabled={running || !!recordingId || recorded === 0}>
            Run tiny, base and small on {recorded} recording{recorded === 1 ? '' : 's'}
          </button>
          <button type="button" className={styles.btn} onClick={downloadCsv} disabled={running || Object.keys(outs).length === 0}>
            Download results (CSV)
          </button>
        </div>
        {status && <p className={styles.status} role="status">{status}</p>}
        {error && <p className={styles.error} role="alert">{error}</p>}
        <table className={`${styles.table} ${styles.summary}`}>
          <thead><tr><th>Model</th><th>English: median WER</th><th>Urdu: meaning kept</th><th>Mixed: meaning kept</th>
            <th>Median time per clip</th><th>Time per second of audio</th></tr></thead>
          <tbody>
            {summary.map((r) => {
              const w = median(r.enWer), t = median(r.secs), x = median(r.perAudioSec);
              return (
                <tr key={r.size}>
                  <td>whisper-{r.size}</td>
                  <td>{w == null ? '–' : `${(100 * w).toFixed(0)}% (${r.enWer.length} clips)`}</td>
                  <td>{r.rated.urdu ? `${r.kept.urdu} / ${r.rated.urdu} rated` : '–'}</td>
                  <td>{r.rated.mixed ? `${r.kept.mixed} / ${r.rated.mixed} rated` : '–'}</td>
                  <td>{t == null ? '–' : `${t.toFixed(1)} s`}</td>
                  <td>{x == null ? '–' : `${x.toFixed(2)} s`}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </main>
  );
}
