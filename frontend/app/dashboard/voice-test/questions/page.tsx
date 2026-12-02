// FILE: frontend/app/dashboard/voice-test/questions/page.tsx | SAHARA VOICE: SPOKEN QUESTIONS, PER MODEL
//
// The user asks a question instead of answering one of Sahara's intake questions. This page measures how well each
// model writes such questions down, so we can decide whether on-device recognition is good enough.
// 1. Read each question aloud once (English, Urdu, and mixed Urdu with English words).
// 2. "Run" sends every recording through each chosen model in this browser. Recordings stay in this tab's memory.
// 3. Automatic scores: word and character error rate against the expected text, and whether the card would wrongly
//    offer "Use this answer" first. Your judgement per result: was the meaning kept, partly kept, or lost?
// 4. "Download results (CSV)" saves only text, scores, judgements and timings.
'use client';

import Link from 'next/link';
import { useMemo, useRef, useState } from 'react';
import { cleanTranscript, formatSeconds, rms, SAMPLE_RATE, SILENCE_RMS, type WhisperSize } from '@/lib/voice/audio';
import { extractAnswer, looksLikeQuestion, VOICE_KINDS, type VoiceKind } from '@/lib/voice/extract';
import { RecorderError, startRecording, type Recording } from '@/lib/voice/recorder';
import { csvRow, errorRates, QUESTION_ROWS, TEST_ROWS, type Meaning, type QuestionRow } from '@/lib/voice/score';
import { loadModel, onProgress, transcribe, WhisperError } from '@/lib/voice/whisperClient';
import ModelPicker, { DEFAULT_SIZES, runsOf } from '../ModelPicker';
import styles from '../voicetest.module.css';

type Out = { heard: string; wer: number; cer: number; answerFirst: boolean; seconds: number };
type Clip = { audio: Float32Array; seconds: number; silent: boolean };
const STYLES: QuestionRow['style'][] = ['English', 'Urdu', 'Mixed'];
const MEANINGS: Meaning[] = ['kept', 'partly', 'lost'];
const pc = (x: number) => `${Math.round(100 * x)}%`;
const median = (xs: number[]) => { const s = [...xs].sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };

/** The intake question a spoken question is asked at, and whether that question can be answered by voice. */
function atQuestion(row: QuestionRow) {
  const q = TEST_ROWS.find((r) => r.id === row.at)!;
  const voice = (VOICE_KINDS as readonly string[]).includes(q.kind) ? (q.kind as VoiceKind) : null;
  return { asks: q.asks, voice };
}

export default function QuestionTestPage() {
  const clips = useRef(new Map<string, Clip>());
  const [clipLen, setClipLen] = useState<Record<string, number>>({});
  const [recordingId, setRecordingId] = useState<string | null>(null);
  const rec = useRef<Recording | null>(null);
  const recId = useRef<string | null>(null);
  const [sizes, setSizes] = useState<WhisperSize[]>(DEFAULT_SIZES);
  const [hint, setHint] = useState(true);
  const [outs, setOuts] = useState<Record<string, Partial<Record<string, Out>>>>({});
  const [meaning, setMeaning] = useState<Record<string, Meaning>>({});   // key: `${row.id}|${size}`
  const [failed, setFailed] = useState<Partial<Record<string, string>>>({});
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const recorded = Object.keys(clipLen).length;
  // columns: the chosen runs, plus any that already have results (a run is a model, with or without the hint)
  const SIZES = useMemo(() => [...new Set([...runsOf(sizes, hint).map((r) => r.key), ...Object.values(outs).flatMap((o) => Object.keys(o ?? {}))])], [sizes, hint, outs]);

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
    if (recId.current) return;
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
    setFailed({});
    const stop = onProgress((p) => {
      if (p.total > 0) setStatus(`Loading whisper-${p.size}: ${Math.round((100 * p.loaded) / p.total)}%`);
    });
    try {
      for (const size of sizes) {
        setStatus(`Loading whisper-${size}...`);
        try {
          await loadModel(size);
        } catch (e) {
          setFailed((f) => ({ ...f, [size]: e instanceof WhisperError ? `${e.kind}: ${e.message}` : String(e) }));
          continue;
        }
        for (const run of runsOf([size], hint)) for (const row of QUESTION_ROWS) {
          const clip = clips.current.get(row.id);
          if (!clip) continue;
          setStatus(`whisper-${run.key}: ${row.id}`);
          let heard = '', seconds = 0;
          if (!clip.silent) {
            const r = await transcribe(clip.audio, row.lang, size, { hint: run.hint });
            heard = cleanTranscript(r.text);
            seconds = r.seconds;
          }
          const { voice } = atQuestion(row);
          // what the card would do: "Use this answer" first only for a clear answer that does not sound like a question
          const answerFirst = !!voice && extractAnswer(voice, heard, { seconds: clip.seconds, silent: clip.silent }).status === 'ok'
            && !looksLikeQuestion(heard, row.lang);
          const out: Out = { heard, ...errorRates(row, heard), answerFirst, seconds };
          setOuts((o) => ({ ...o, [row.id]: { ...o[row.id], [run.key]: out } }));
        }
      }
      setStatus('Done. Mark each result (meaning kept, partly or lost), then download the CSV and upload it.');
    } catch (e) {
      setError(`Run failed: ${(e as Error).message}`);
      setStatus(null);
    } finally {
      stop();
      setRunning(false);
    }
  }

  const summary = useMemo(() => SIZES.flatMap((size) => [...STYLES, 'All' as const].map((style) => {
    const rows = QUESTION_ROWS.filter((r) => (style === 'All' || r.style === style) && outs[r.id]?.[size]);
    const os = rows.map((r) => outs[r.id]![size]!);
    const judged = rows.map((r) => meaning[`${r.id}|${size}`]).filter(Boolean);
    return {
      size, style, n: rows.length,
      wer: median(os.map((o) => o.wer)), cer: median(os.map((o) => o.cer)),
      answerFirst: os.filter((o) => o.answerFirst).length,
      kept: judged.filter((m) => m === 'kept').length, partly: judged.filter((m) => m === 'partly').length,
      lost: judged.filter((m) => m === 'lost').length, judged: judged.length,
      time: median(os.map((o) => o.seconds).filter((s) => s > 0)),
    };
  })).filter((s) => s.n > 0), [outs, meaning, SIZES]);

  function downloadCsv() {
    const lines = [csvRow(['id', 'style', 'asked_at', 'at_question', 'setting', 'said', 'audio_seconds', 'model', 'heard',
      'wer', 'cer', 'use_this_answer_first', 'meaning', 'seconds'])];
    for (const row of QUESTION_ROWS) for (const size of SIZES) {
      const o = outs[row.id]?.[size];
      if (!o) continue;
      lines.push(csvRow([row.id, row.style, row.at, atQuestion(row).asks, row.lang, row.say, (clipLen[row.id] ?? 0).toFixed(1),
        size, o.heard, o.wer.toFixed(3), o.cer.toFixed(3), o.answerFirst ? 'yes' : 'no', meaning[`${row.id}|${size}`] ?? '',
        o.seconds.toFixed(2)]));
    }
    const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'sahara_voice_questions.csv';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  return (
    <main className={styles.main}>
      <h1 className={styles.title}>Sahara voice: spoken questions</h1>
      <p className={styles.sub}>
        A user may ask a question instead of answering. Read each question aloud once, in your normal voice, then run the
        models. After the run, mark every result: was the meaning kept, partly kept, or lost? That judgement matters more
        than the error rate, which also counts harmless spelling differences. Recordings stay in this tab only.
        Answers have their own test: <Link href="/dashboard/voice-test">answers to Sahara&rsquo;s questions</Link>.
      </p>
      <ModelPicker value={sizes} onChange={setSizes} hint={hint} onHint={setHint} disabled={running} />

      {STYLES.map((style) => (
        <section key={style} className={styles.card}>
          <h2 className={styles.setTitle}>{style === 'Mixed' ? 'Mixed (Urdu with English words; use the اردو setting)' : style}</h2>
          <table className={styles.table}>
            <thead>
              <tr><th style={{ width: '30%' }}>Asked at / you say</th><th style={{ width: '9%' }}>Recording</th>
                {SIZES.map((s) => <th key={s}>whisper-{s}</th>)}</tr>
            </thead>
            <tbody>
              {QUESTION_ROWS.filter((r) => r.style === style).map((row) => (
                <tr key={row.id}>
                  <td>
                    <div className={styles.ref}>{row.id}, asked at: {atQuestion(row).asks}</div>
                    <div className={styles.say} dir="auto" lang={row.lang === 'ur' ? 'ur' : 'en'}>{row.say}</div>
                    <div className={styles.ref}>setting: {row.lang === 'ur' ? 'اردو' : 'EN'}</div>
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
                    const key = `${row.id}|${size}`;
                    return (
                      <td key={size} className={styles.out}>
                        {o ? <>
                          <div dir="auto">{o.heard || '(nothing)'}</div>
                          <div className={styles.meta}>
                            words wrong {pc(o.wer)}, letters wrong {pc(o.cer)}, {o.seconds.toFixed(1)} s
                          </div>
                          {o.answerFirst && <div className={styles.wrong_shown}>would offer &ldquo;Use this answer&rdquo; first</div>}
                          <div className={styles.judge} role="group" aria-label={`Meaning for ${row.id}, whisper-${size}`}>
                            {MEANINGS.map((m) => (
                              <button key={m} type="button" className={meaning[key] === m ? styles.judgeOn : styles.judgeBtn}
                                      aria-pressed={meaning[key] === m} onClick={() => setMeaning((x) => ({ ...x, [key]: m }))}>
                                {m === 'kept' ? 'meaning kept' : m === 'partly' ? 'partly' : 'lost'}
                              </button>
                            ))}
                          </div>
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
          <button type="button" className={styles.btn} onClick={() => void runAll()}
                  disabled={running || !!recordingId || recorded === 0 || sizes.length === 0}>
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
          <thead><tr><th>Model</th><th>Spoken as</th><th>Median words wrong</th><th>Median letters wrong</th>
            <th>Meaning kept / partly / lost</th><th>&ldquo;Use this answer&rdquo; first</th><th>Median time</th></tr></thead>
          <tbody>
            {summary.map((s) => (
              <tr key={`${s.size}|${s.style}`}>
                <td>whisper-{s.size}</td>
                <td>{s.style}</td>
                <td>{s.wer == null ? '-' : pc(s.wer)}</td>
                <td>{s.cer == null ? '-' : pc(s.cer)}</td>
                <td>{s.judged ? `${s.kept} / ${s.partly} / ${s.lost} of ${s.n}` : `not marked yet (${s.n})`}</td>
                <td>{s.answerFirst} of {s.n}</td>
                <td>{s.time == null ? '-' : `${s.time.toFixed(1)} s`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}
