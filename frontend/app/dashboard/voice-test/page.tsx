// FILE: frontend/app/dashboard/voice-test/page.tsx | SAHARA VOICE: TEST ON SAHARA'S OWN QUESTIONS, PER MODEL SIZE
//
// 1. Record one spoken answer per row (Sahara's questions from form.py, plus a taxpayer-type question and a silence
//    check). Recordings stay in this tab's memory only: never uploaded, saved or exported.
// 2. "Run" sends every recording through each chosen model in this browser (tiny, base, small on the CPU;
//    large-v3-turbo on the graphics card), then reads the answer out of the text with lib/voice/extract.ts, exactly
//    as the chat does (silence is not sent to Whisper). Spoken questions are tested on ./questions.
// 3. Each result is scored automatically: correct, wrong but shown (the risky case), not sure, or no answer heard.
// 4. "Download results (CSV)" saves only text, results and timings.
// Needs the model files first, e.g.:  npm run voice:models -- small large-v3-turbo large-v3-turbo-q4
'use client';

import Link from 'next/link';
import { useMemo, useRef, useState } from 'react';
import { cleanTranscript, formatSeconds, rms, SAMPLE_RATE, SILENCE_RMS, type WhisperSize } from '@/lib/voice/audio';
import { extractAnswer, type AnswerKind, type Extracted } from '@/lib/voice/extract';
import { RecorderError, startRecording, type Recording } from '@/lib/voice/recorder';
import { csvRow, score, TEST_ROWS, type Outcome } from '@/lib/voice/score';
import { loadModel, onProgress, transcribe, WhisperError } from '@/lib/voice/whisperClient';
import ModelPicker, { DEFAULT_SIZES, runsOf } from './ModelPicker';
import styles from './voicetest.module.css';

const GROUPS: { kind: AnswerKind | 'silence'; title: string }[] = [
  { kind: 'yes_no', title: 'Yes or no (every gate and question in form.py)' },
  { kind: 'taxpayer_type', title: 'Taxpayer type (new question: wording to confirm)' },
  { kind: 'amount', title: 'Amounts' },
  { kind: 'month', title: 'Months' },
  { kind: 'count', title: 'Counts' },
  { kind: 'silence', title: 'Silence check' },
];
const OUTCOME_TEXT: Record<Outcome, string> = { correct: 'correct', wrong_shown: 'WRONG but shown', not_sure: 'not sure', no_answer: 'no answer heard' };
type Out = { extracted: Extracted; outcome: Outcome; seconds: number };
type Clip = { audio: Float32Array; seconds: number; silent: boolean };

const groupOf = (id: string, kind: AnswerKind) => (id.startsWith('s') ? 'silence' : kind);
const shown = (r: Extracted) => (r.status === 'ok' ? `${r.english}  |  ${r.urdu}` : r.status === 'not_sure' ? 'not sure' : 'no answer heard');

export default function VoiceTestPage() {
  const clips = useRef(new Map<string, Clip>());
  const [clipLen, setClipLen] = useState<Record<string, number>>({});
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const rec = useRef<Recording | null>(null);
  const recId = useRef<string | null>(null);   // read by the 30-second auto-stop, which outlives this render
  const [outs, setOuts] = useState<Record<string, Partial<Record<string, Out>>>>({});
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [sizes, setSizes] = useState<WhisperSize[]>(DEFAULT_SIZES);
  const [hint, setHint] = useState(true);
  const [failed, setFailed] = useState<Partial<Record<string, string>>>({});
  // columns: the chosen models, plus any that already have results
  // columns: the chosen runs, plus any that already have results (a run is a model, with or without the hint)
  const SIZES = useMemo(() => [...new Set([...runsOf(sizes, hint).map((r) => r.key), ...Object.values(outs).flatMap((o) => Object.keys(o ?? {}))])], [sizes, hint, outs]);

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
        const clip = { audio, seconds: audio.length / SAMPLE_RATE, silent: rms(audio) < SILENCE_RMS };
        clips.current.set(id, clip);
        setClipLen((c) => ({ ...c, [id]: clip.seconds }));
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
    setFailed({});
    try {
      for (const size of sizes) {
        setStatus(`Loading whisper-${size}...`);
        try {
          await loadModel(size);
        } catch (e) {
          // one model failing to load (not downloaded, no WebGPU) does not stop the others
          setFailed((f) => ({ ...f, [size]: e instanceof WhisperError ? `${e.kind}: ${e.message}` : String(e) }));
          continue;
        }
        for (const run of runsOf([size], hint)) for (const row of TEST_ROWS) {
          const clip = clips.current.get(row.id);
          if (!clip) continue;
          setStatus(`whisper-${run.key}: ${row.id}`);
          let heard = '', seconds = 0;
          if (!clip.silent) {                      // same as the chat: silence is never sent to Whisper
            const r = await transcribe(clip.audio, row.lang, size, { hint: run.hint });
            heard = cleanTranscript(r.text);
            seconds = r.seconds;
          }
          const extracted = extractAnswer(row.kind, heard, { seconds: clip.seconds, silent: clip.silent });
          const out: Out = { extracted, outcome: score(row, extracted), seconds };
          setOuts((o) => ({ ...o, [row.id]: { ...o[row.id], [run.key]: out } }));
        }
      }
      setStatus('Done. Download the CSV and upload it.');
    } catch (e) {
      const kind = e instanceof WhisperError ? e.kind : 'failed';
      setError(kind === 'model-missing'
        ? `A model is not installed. In frontend/, run:  npm run voice:models -- ${sizes.join(' ')}`
        : `Run failed: ${(e as Error).message}`);
      setStatus(null);
    } finally {
      stop();
      setRunning(false);
    }
  }

  const summary = useMemo(() => SIZES.map((size) => {
    const c = { correct: 0, wrong_shown: 0, not_sure: 0, no_answer: 0, total: 0 };
    for (const row of TEST_ROWS) {
      const o = outs[row.id]?.[size];
      if (!o) continue;
      c[o.outcome] += 1;
      c.total += 1;
    }
    const secs = TEST_ROWS.map((r) => outs[r.id]?.[size]?.seconds).filter((s): s is number => s != null && s > 0).sort((a, b) => a - b);
    return { size, ...c, median: secs.length ? secs[Math.floor(secs.length / 2)] : null };
  }), [outs, SIZES]);

  function downloadCsv() {
    const lines = [csvRow(['id', 'kind', 'source', 'asks', 'setting', 'said', 'expected', 'audio_seconds', 'model', 'heard',
      'extracted', 'outcome', 'seconds'])];
    for (const row of TEST_ROWS) for (const size of SIZES) {
      const o = outs[row.id]?.[size];
      if (!o) continue;
      const v = o.extracted.status === 'ok' ? String(o.extracted.value) : o.extracted.status;
      lines.push(csvRow([row.id, row.kind, row.source, row.asks, row.lang, row.say, String(row.expect),
        (clipLen[row.id] ?? 0).toFixed(1), size, o.extracted.heard, v, o.outcome, o.seconds.toFixed(2)]));
    }
    const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'sahara_voice_test.csv';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  const pct = (n: number, d: number) => (d ? `${n}/${d} (${Math.round((100 * n) / d)}%)` : '-');

  return (
    <main className={styles.main}>
      <h1 className={styles.title}>Sahara voice answers: test</h1>
      <p className={styles.sub}>
        Each row is one of Sahara&rsquo;s questions and already uses the right language setting. Record one answer per row
        in your normal voice, then run all three model sizes on the same recordings. Everything runs in this browser;
        recordings are kept in memory only and are never uploaded or downloaded.
        Spoken questions have their own test: <Link href="/dashboard/voice-test/questions">questions instead of answers</Link>.
      </p>
      <ModelPicker value={sizes} onChange={setSizes} hint={hint} onHint={setHint} disabled={running} />

      {GROUPS.map((g) => (
        <section key={g.kind} className={styles.card}>
          <h2 className={styles.setTitle}>{g.title}</h2>
          <table className={styles.table}>
            <thead>
              <tr><th style={{ width: '30%' }}>Sahara asks / you answer</th><th style={{ width: '9%' }}>Recording</th>
                {SIZES.map((s) => <th key={s}>whisper-{s}</th>)}</tr>
            </thead>
            <tbody>
              {TEST_ROWS.filter((r) => groupOf(r.id, r.kind) === g.kind).map((row) => (
                <tr key={row.id}>
                  <td>
                    <div className={styles.ref}>{row.id}: {row.asks}</div>
                    <div className={styles.say} dir="auto" lang={row.lang === 'ur' ? 'ur' : 'en'}>{row.say}</div>
                    <div className={styles.ref}>setting: {row.lang === 'ur' ? 'اردو' : 'EN'}, expected: {String(row.expect)}</div>
                  </td>
                  <td>
                    <button type="button" className={recordingId === row.id ? styles.btnOn : styles.btn}
                            onClick={() => void toggleRecord(row.id)} disabled={running || (!!recordingId && recordingId !== row.id)}>
                      {recordingId === row.id ? 'Stop' : clipLen[row.id] != null ? 'Redo' : 'Record'}
                    </button>
                    {clipLen[row.id] != null && <div className={styles.meta}>{formatSeconds(clipLen[row.id])}</div>}
                  </td>
                  {SIZES.map((size) => {
                    const o = outs[row.id]?.[size];
                    return (
                      <td key={size} className={styles.out}>
                        {o ? <>
                          <div className={styles[o.outcome]}>{OUTCOME_TEXT[o.outcome]}</div>
                          <div>{shown(o.extracted)}</div>
                          <div className={styles.meta} dir="auto">heard: {o.extracted.heard || '(nothing)'}, {o.seconds.toFixed(1)} s</div>
                        </> : <span className={styles.meta}>-</span>}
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
          <button type="button" className={styles.btn} onClick={() => void runAll()} disabled={running || !!recordingId || recorded === 0 || sizes.length === 0}>
            Run {runsOf(sizes, hint).length} model run{runsOf(sizes, hint).length === 1 ? '' : 's'} on {recorded} recording{recorded === 1 ? '' : 's'}
          </button>
          <button type="button" className={styles.btn} onClick={downloadCsv} disabled={running || Object.keys(outs).length === 0}>
            Download results (CSV)
          </button>
        </div>
        {status && <p className={styles.status} role="status">{status}</p>}
        {error && <p className={styles.error} role="alert">{error}</p>}
        {Object.entries(failed).map(([size, why]) => (
          <p key={size} className={styles.error} role="alert">whisper-{size} did not run: {why}</p>
        ))}
        <table className={`${styles.table} ${styles.summary}`}>
          <thead><tr><th>Model</th><th>Correct</th><th>Wrong but shown</th><th>Not sure</th><th>No answer heard</th><th>Median time</th></tr></thead>
          <tbody>
            {summary.map((s) => (
              <tr key={s.size}>
                <td>whisper-{s.size}</td>
                <td>{pct(s.correct, s.total)}</td>
                <td>{pct(s.wrong_shown, s.total)}</td>
                <td>{pct(s.not_sure, s.total)}</td>
                <td>{pct(s.no_answer, s.total)}</td>
                <td>{s.median == null ? '-' : `${s.median.toFixed(1)} s`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}
