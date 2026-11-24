// FILE: frontend/app/dashboard/evaluate/page.tsx | REAL-DOCUMENT TEST SET: LABEL, THEN MEASURE M1 ON IT
//
// 1. Add a real document. Its text is read on this device; the holder's name, CNICs and long numbers are masked
//    before anything is kept. You pick the kind of document and type every field's right value from the paper,
//    without seeing what the model reads (so the labels are independent of the model).
// 2. The labelled set stays in this browser (and can be downloaded as test_real.jsonl, already masked).
// 3. "Run the evaluation" runs M1a here and M1b on the reader service, exactly as the app does, and scores them with the same comparisons
//    as the synthetic tests (training/documents/score.py).
'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { getOwner, NotYourDocumentError } from '@/lib/docOwner';
import { readDocumentText } from '@/lib/extract/readText';
import { classify, loadDocTypeModel } from '@/lib/extract/docType';
import { tagFields } from '@/lib/extract/fields';
import { DOC_NAMES, DOC_TYPES, FIELDS, type DocType } from '@/lib/extract/schema';
import { mask, scoreDoc, summarise, type GoldDoc, type Summary } from '@/lib/extract/evaluate';
import styles from '../reader/reader.module.css';

type Draft = { text: string; method: string; kind: GoldDoc['kind']; fileName: string };
type Result = { doc: GoldDoc; predictedType: string; typeConfidence: number; got: Record<string, string>; ok: Record<string, boolean> };

const pct = (x: number | null | undefined) => (x === null || x === undefined ? '–' : `${(x * 100).toFixed(1)}%`);

export default function EvaluatePage() {
  const [userId, setUserId] = useState<string | null>(null);
  const [names, setNames] = useState<string[]>([]);
  const [docs, setDocs] = useState<GoldDoc[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [type, setType] = useState<DocType | ''>('');
  const [values, setValues] = useState<Record<string, string>>({});
  const [absent, setAbsent] = useState<Record<string, boolean>>({});
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<Result[] | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const key = userId ? `sahara.realtest.${userId}` : null;

  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => {
      const id = data.user?.id ?? null;
      setUserId(id);
      try { setDocs(id ? JSON.parse(localStorage.getItem(`sahara.realtest.${id}`) ?? '[]') : []); } catch { setDocs([]); }
    });
    getOwner().then((o) => setNames(o?.names ?? []));
  }, []);
  const save = (next: GoldDoc[]) => {
    setDocs(next);
    try { if (key) localStorage.setItem(key, JSON.stringify(next)); } catch { setError('This browser could not keep the test set (storage full?). Download it now.'); }
  };

  async function addFile(file: File) {
    setError(null); setDraft(null); setType(''); setValues({}); setAbsent({});
    setStatus('Reading…');
    try {
      const { text, method } = await readDocumentText(file, setStatus);
      if (text.replace(/\s/g, '').length < 20) throw new Error('No readable text in this file.');
      // Test tool: documents here may be public samples (personal details masked), not the account holder's own, so
      // the ownership check that guards the real upload flow is not applied on this page.
      const kind: GoldDoc['kind'] = file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf') ? 'pdf'
        : file.type.startsWith('image/') ? 'photo' : 'other';
      setDraft({ text: mask(text, names), method, kind, fileName: file.name });
    } catch (e) {
      setError(e instanceof NotYourDocumentError || e instanceof Error ? e.message : 'Could not read this file.');
    } finally {
      setStatus(null);
      if (input.current) input.current.value = '';
    }
  }

  const fields = type ? Object.entries(FIELDS[type] ?? {}) : [];
  const ready = draft && type && fields.every(([k]) => absent[k] || (values[k] ?? '').trim());

  function saveDraft() {
    if (!draft || !type) return;
    const gold: Record<string, string | null> = {};
    for (const [k] of fields) gold[k] = absent[k] ? null : mask(values[k].trim(), names);
    save([...docs, { id: `real-${Date.now()}`, docType: type, method: draft.method, kind: draft.kind, text: draft.text, gold, addedAt: new Date().toISOString() }]);
    setDraft(null); setType(''); setValues({}); setAbsent({});
  }

  function download() {
    const lines = docs.map((d) => JSON.stringify({ id: d.id, doc_type: d.docType, method: d.method, kind: d.kind, text: d.text, gold: d.gold, source: 'real' }));
    const url = URL.createObjectURL(new Blob([lines.join('\n') + '\n'], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url; a.download = 'test_real.jsonl'; a.click();
    URL.revokeObjectURL(url);
  }

  async function run() {
    setError(null); setResults(null);
    try {
      const model = await loadDocTypeModel();
      const out: Result[] = [];
      for (let i = 0; i < docs.length; i++) {
        const d = docs[i];
        setStatus(`Reading document ${i + 1} of ${docs.length}…`);
        const kind = classify(model, d.text);
        const wanted = Object.keys(FIELDS[d.docType as DocType] ?? {});
        let got: Record<string, string> = {};
        if (wanted.length) {
          const { fields: tagged } = await tagFields(d.text, setStatus);
          got = Object.fromEntries(wanted.filter((k) => tagged[k]).map((k) => [k, tagged[k].value]));
        }
        out.push({ doc: d, predictedType: kind.type, typeConfidence: kind.confidence, got, ok: scoreDoc(d, got).fields });
      }
      setResults(out);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The evaluation failed.');
    } finally {
      setStatus(null);
    }
  }

  const report = useMemo(() => {
    if (!results) return null;
    const by = (f: (r: Result) => string) => {
      const groups: Record<string, Result[]> = {};
      for (const r of results) (groups[f(r)] ??= []).push(r);
      return Object.entries(groups).map(([k, rs]) => [k, summarise(rs.map((r) => scoreDoc(r.doc, r.got)))] as [string, Summary]);
    };
    return {
      all: summarise(results.map((r) => scoreDoc(r.doc, r.got))),
      typeAccuracy: results.filter((r) => r.predictedType === r.doc.docType).length / results.length,
      byKind: by((r) => (r.doc.kind === 'pdf' ? (r.doc.method === 'ocr' ? 'scanned PDF' : 'PDF') : r.doc.kind)),
      byType: by((r) => DOC_NAMES[r.doc.docType as DocType] ?? r.doc.docType),
    };
  }, [results]);

  const counts = docs.reduce<Record<string, number>>((a, d) => ({ ...a, [d.kind]: (a[d.kind] ?? 0) + 1 }), {});

  return (
    <main className={styles.main}>
      <h1 className={styles.title}>Real-document test</h1>
      <p className={styles.sub}>
        Add your own real documents and type the right value of each field from the paper. The model&apos;s answers are
        hidden while you label, so the test is independent. Names, CNICs and long numbers are masked before anything is
        kept. The labelled set stays in this browser unless you download it; running the evaluation sends the masked
        text to SAHARA&apos;s reader, which keeps nothing. This is a test tool: the &quot;is this your document?&quot; check
        of the real upload flow is not applied here, so public sample documents can be used.
      </p>

      <section className={styles.card}>
        <strong>1. Add a document</strong>
        <div className={styles.drop} style={{ marginTop: 12 }} role="button" tabIndex={0} onClick={() => input.current?.click()}
          onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && input.current?.click()}>Choose a PDF or photo</div>
        <input ref={input} type="file" hidden accept=".pdf,image/*" onChange={(e) => { const f = e.target.files?.[0]; if (f) addFile(f); }} />
        {draft && (
          <>
            <p className={styles.status}>{draft.fileName} · read from {draft.method === 'ocr' ? 'OCR' : "the PDF's text"} · masked text below</p>
            <pre className={styles.text}>{draft.text}</pre>
            <label className={styles.status}>What is it?
              <select value={type} onChange={(e) => { setType(e.target.value as DocType); setValues({}); setAbsent({}); }}>
                <option value="">— choose —</option>
                {DOC_TYPES.map((t) => <option key={t} value={t}>{DOC_NAMES[t]}</option>)}
              </select>
            </label>
            {fields.length > 0 && (
              <table className={styles.table}><tbody>
                {fields.map(([k, label]) => (
                  <tr key={k}>
                    <td>{label}</td>
                    <td>
                      <input value={values[k] ?? ''} disabled={!!absent[k]} onChange={(e) => setValues({ ...values, [k]: e.target.value })}
                        placeholder="exactly as printed" style={{ width: '60%' }} />
                      <label className={styles.conf}><input type="checkbox" checked={!!absent[k]} onChange={(e) => setAbsent({ ...absent, [k]: e.target.checked })} /> not on it</label>
                    </td>
                  </tr>
                ))}
              </tbody></table>
            )}
            <p className={styles.status}>
              <button type="button" disabled={!ready} onClick={saveDraft}>Save to the test set</button>
              {' '}<button type="button" onClick={() => setDraft(null)}>Discard</button>
            </p>
          </>
        )}
      </section>

      <section className={styles.card}>
        <strong>2. The test set: {docs.length} document{docs.length === 1 ? '' : 's'}</strong>
        <span className={styles.conf}>{Object.entries(counts).map(([k, n]) => `${n} ${k}`).join(' · ')}</span>
        {docs.length > 0 && (
          <table className={styles.table}><tbody>
            {docs.map((d) => (
              <tr key={d.id}>
                <td>{DOC_NAMES[d.docType as DocType] ?? d.docType}</td>
                <td>{d.kind}, {d.method} · {Object.values(d.gold).filter((v) => v !== null).length} fields
                  {' '}<button type="button" onClick={() => save(docs.filter((x) => x.id !== d.id))}>remove</button></td>
              </tr>
            ))}
          </tbody></table>
        )}
        <p className={styles.status}>
          <button type="button" disabled={!docs.length} onClick={download}>Download test_real.jsonl (masked)</button>
          {' '}<button type="button" disabled={!docs.length} onClick={run}>Run the evaluation</button>
        </p>
      </section>

      {status && <p className={styles.status} aria-live="polite">{status}</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}

      {report && results && (
        <section className={styles.card}>
          <strong>3. Results on {results.length} real documents</strong>
          <table className={styles.table}><tbody>
            <tr><td>Document type right (M1a)</td><td>{pct(report.typeAccuracy)}</td></tr>
            <tr><td>Amounts right (M1b)</td><td>{pct(report.all.amounts)}{report.all.ci95 && ` (95%: ${pct(report.all.ci95.amounts[0])}–${pct(report.all.ci95.amounts[1])})`}</td></tr>
            <tr><td>All fields right</td><td>{pct(report.all.allFields)} · strict {pct(report.all.allFieldsStrict)}</td></tr>
            <tr><td>Invented values (fields not on the document)</td><td>{pct(report.all.inventedValues)}</td></tr>
            {report.byKind.map(([k, s]) => <tr key={k}><td>{k} ({s.documents})</td><td>amounts {pct(s.amounts)} · all {pct(s.allFields)}</td></tr>)}
            {report.byType.map(([k, s]) => <tr key={k}><td>{k} ({s.documents})</td><td>amounts {pct(s.amounts)} · all {pct(s.allFields)}</td></tr>)}
          </tbody></table>
          <ul className={styles.list}>
            {results.flatMap((r) => Object.entries(r.ok).filter(([, ok]) => !ok).map(([k]) => (
              <li key={r.doc.id + k} className={styles.warn}>
                {DOC_NAMES[r.doc.docType as DocType]} · {FIELDS[r.doc.docType as DocType]?.[k as never] ?? k}: right “{r.doc.gold[k]}”, read “{r.got[k] ?? '(nothing)'}”
              </li>
            )))}
          </ul>
        </section>
      )}
    </main>
  );
}
