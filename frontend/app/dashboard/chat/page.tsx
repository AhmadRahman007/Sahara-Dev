// FILE: frontend/app/dashboard/chat/page.tsx | SAHARA: FILE MY TAX RETURN (TAX YEAR 2027)
// 1. Questions, one at a time, each with why Sahara asks it.  2. A board with one upload slot per document the
// answers call for: the reader reads each as that type, the user checks every figure.  3. The draft return: tax
// worked out by the tested calculator, less tax already deducted or paid.
// Saved in this browser only, per account: the answers and the confirmed figures, never the documents themselves.
'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { supabase } from '@/lib/supabaseClient';
import { checkOwnerFields, getOwner } from '@/lib/docOwner';
import { DOC_NAMES, FIELDS, type DocType } from '@/lib/extract/schema';
import {
  bottomLine, cleanAnswers, draftInputs, nextQuestion, QUESTIONS, slotsFor,
  type Answers, type Board, type Doc, type Slot, type TaxLine,
} from '@/lib/sahara/filing';
import { readWithReader, type ReaderResult } from '@/lib/sahara/readDoc';
import styles from './sahara.module.css';

const TAX_URL = process.env.NEXT_PUBLIC_TAX_URL || 'http://localhost:8002';
const rs = (n: number) => 'Rs ' + Math.round(n).toLocaleString('en-PK');

interface TaxResult { taxable_income: number; tax_before_credits: number; vps_credit: number; donation_credit: number;
  total_tax: number; lines: TaxLine[]; rules_note: string }
interface Pending { slot: Slot; file: File; result: ReaderResult; question?: string; mismatch?: string }

export default function SaharaPage() {
  const [userId, setUserId] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [board, setBoard] = useState<Board>({});
  const [stage, setStage] = useState<'questions' | 'board' | 'draft'>('questions');
  const [amount, setAmount] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [tax, setTax] = useState<TaxResult | null>(null);
  const loaded = useRef(false);
  const fileFor = useRef<Slot | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const key = userId ? `sahara.filing.2027.${userId}` : null;

  useEffect(() => {
    // Load this account's saved filing once we know who is signed in (a broken save just starts fresh).
    supabase.auth.getUser().then(({ data }) => {
      const id = data.user?.id ?? null;
      if (id) {
        try {
          const saved = JSON.parse(localStorage.getItem(`sahara.filing.2027.${id}`) ?? 'null');
          if (saved) {
            setAnswers(saved.answers ?? {});
            setBoard(saved.board ?? {});
            setStage(saved.stage === 'draft' ? 'board' : saved.stage ?? 'questions');
          }
        } catch { /* ignore */ }
      }
      loaded.current = true;
      setUserId(id);
    });
  }, []);
  useEffect(() => {
    if (!key || !loaded.current) return;
    try { localStorage.setItem(key, JSON.stringify({ answers, board, stage })); } catch { /* storage full or blocked */ }
  }, [key, answers, board, stage]);

  const question = nextQuestion(answers);
  const slots = slotsFor(answers);

  function answer(value: string) {
    if (!question) return;
    const next = cleanAnswers({ ...answers, [question.id]: value });
    setAnswers(next);
    setAmount('');
    if (!nextQuestion(next)) setStage('board');
  }
  function changeAnswer(id: string) {
    const next: Answers = {};
    for (const q of QUESTIONS) { if (q.id === id) break; if (q.id in answers) next[q.id] = answers[q.id]; }
    setAnswers(next);
    setStage('questions');
  }

  function pick(slot: Slot) {
    fileFor.current = slot;
    fileInput.current?.click();
  }

  async function upload(file: File) {
    const slot = fileFor.current;
    if (!slot) return;
    setError(null);
    setBusy(`Reading ${file.name}… (the first document can take a couple of minutes while the reader wakes up)`);
    try {
      const result = await readWithReader(file, slot.docType);
      const owner = await getOwner();
      if (!owner) throw new Error('You are signed out. Sign in again to add documents.');
      const check = checkOwnerFields(result.fields.HOLDER?.value, result.fields.HOLDER_CNIC?.value, owner);
      if (check.status === 'not-yours') throw new Error(check.reason);
      const mismatch = result.matches_expected === false
        ? `This doesn't look like a ${DOC_NAMES[slot.docType as DocType]?.toLowerCase() ?? 'document of this kind'}${result.looks_like ? `; it looks like a ${DOC_NAMES[result.looks_like as DocType]?.toLowerCase() ?? result.looks_like}` : ''}.`
        : undefined;
      const p: Pending = { slot, file, result, question: check.status === 'confirm' ? check.question : undefined, mismatch };
      if (!p.question && !p.mismatch) addDoc(p); else setPending(p);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not read this document.');
    } finally {
      setBusy(null);
      if (fileInput.current) fileInput.current.value = '';
    }
  }

  function addDoc(p: Pending) {
    const fields: Record<string, string> = {};
    for (const [k, v] of Object.entries(p.result.fields)) fields[k] = v.value;
    const labels: Record<string, string> = {};
    for (const [k, v] of Object.entries(p.result.fields)) if (v.printed_label) labels[`_label_${k}`] = v.printed_label;
    const doc: Doc = { name: p.file.name, fields: { ...fields, ...labels }, confirmed: false };
    setBoard((b) => ({ ...b, [p.slot.id]: p.slot.many ? [...(b[p.slot.id] ?? []), doc] : [doc] }));
    setPending(null);
  }

  function editDoc(slotId: string, i: number, change: Partial<Doc> | { field: string; value: string }) {
    setBoard((b) => ({
      ...b,
      [slotId]: (b[slotId] ?? []).map((d, j) => {
        if (j !== i) return d;
        if ('field' in change) return { ...d, confirmed: false, fields: { ...d.fields, [change.field]: change.value } };
        return { ...d, ...change };
      }),
    }));
  }

  async function workOutTax() {
    setError(null);
    const inputs = draftInputs(answers, board);
    setBusy('Working out your tax…');
    try {
      const res = await fetch(`${TAX_URL}/tax`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tax_year: 2027, kind: inputs.kind, income: inputs.income, zakat: inputs.zakat, vps: inputs.vps, donation: inputs.donation }),
      }).catch(() => { throw new Error("The tax service isn't running. Start it with: cd services/planner, then uvicorn app:app --port 8002"); });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not work out the tax.');
      setTax(data);
      setStage('draft');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not work out the tax.');
    } finally { setBusy(null); }
  }

  function download() {
    if (!tax) return;
    const inputs = draftInputs(answers, board);
    const line = bottomLine(tax.total_tax, inputs);
    const draft = { app: 'SAHARA', tax_year: 2027, prepared: new Date().toISOString(), status: 'DRAFT: check every figure before filing',
      taxpayer_type: inputs.kind, answers, income: inputs.incomeLines, taxable_income: tax.taxable_income, tax: tax.lines,
      total_tax: tax.total_tax, tax_already_paid: inputs.adjustable, taxed_separately: inputs.separate, ...line };
    const url = URL.createObjectURL(new Blob([JSON.stringify(draft, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url; a.download = 'sahara-draft-return-2027.json'; a.click();
    URL.revokeObjectURL(url);
  }

  const inputs = stage === 'draft' ? draftInputs(answers, board) : null;
  const line = tax && inputs ? bottomLine(tax.total_tax, inputs) : null;
  const confirmedAll = slots.length > 0 && slots.every((s) => (board[s.id] ?? []).length && (board[s.id] ?? []).every((d) => d.confirmed));

  return (
    <main className={styles.main}>
      <span className={styles.who}>Sahara</span>
      <h1 className={styles.title}>File my tax return · 2027</h1>
      <p className={styles.sub}>Tax year 1 July 2026 – 30 June 2027. Sahara asks a few questions, reads your documents, and prepares a draft return you check before filing.</p>
      <ol className={styles.steps}>
        <li className={stage === 'questions' ? styles.on : undefined}>Questions</li>
        <li className={stage === 'board' ? styles.on : undefined}>Your documents</li>
        <li className={stage === 'draft' ? styles.on : undefined}>Draft return</li>
      </ol>

      {/* answers so far */}
      {Object.keys(answers).length > 0 && stage === 'questions' && (
        <section className={styles.card}>
          {QUESTIONS.filter((q) => q.id in answers).map((q) => (
            <div key={q.id} className={styles.answered}>
              <span>{q.ask}</span>
              <span><b>{q.options?.find((o) => o.value === answers[q.id])?.label ?? (q.kind === 'yesno' ? (answers[q.id] === 'yes' ? 'Yes' : 'No') : rs(Number(answers[q.id])))}</b>{' '}
                <button className={styles.link} onClick={() => changeAnswer(q.id)}>Change</button></span>
            </div>
          ))}
        </section>
      )}

      {stage === 'questions' && question && (
        <section className={styles.card}>
          <h2 className={styles.question}>{question.ask}</h2>
          <p className={styles.why}><b>Why we ask:</b> {question.why}</p>
          <div className={styles.choices}>
            {question.kind === 'yesno' && (<>
              <button className={styles.choice} onClick={() => answer('yes')}>Yes</button>
              <button className={styles.choice} onClick={() => answer('no')}>No</button>
            </>)}
            {question.kind === 'choice' && question.options?.map((o) => (
              <button key={o.value} className={styles.choice} onClick={() => answer(o.value)}>{o.label}</button>
            ))}
            {question.kind === 'amount' && (
              <form onSubmit={(e) => { e.preventDefault(); if (Number(amount) >= 0 && amount.trim()) answer(String(Number(amount.replace(/,/g, '')))); }}>
                <input className={styles.amount} inputMode="decimal" placeholder="Rs" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
                <button className={styles.primary} type="submit">Next</button>
              </form>
            )}
          </div>
        </section>
      )}

      {stage === 'board' && (
        <>
          <p className={styles.note}>Your answers call for {slots.length} document{slots.length === 1 ? '' : 's'}. Add each one: Sahara reads it and shows every figure with the label it was read from. Check them, correct anything wrong, then confirm.{' '}
            <button className={styles.link} onClick={() => setStage('questions')}>Change my answers</button></p>
          {slots.map((slot) => (
            <section key={slot.id} className={styles.card}>
              <div className={styles.slotHead}>
                <div><h2 className={styles.h2}>{slot.title}</h2><p className={styles.why}>{slot.why}</p></div>
                {(slot.many || !(board[slot.id] ?? []).length) && (
                  <button className={styles.primary} disabled={!!busy} onClick={() => pick(slot)}>{(board[slot.id] ?? []).length ? 'Add another' : 'Upload'}</button>
                )}
              </div>
              {(board[slot.id] ?? []).map((d, i) => (
                <div key={i} className={styles.doc}>
                  <div className={styles.docHead}>
                    <span>{d.name}{d.fields.HOLDER ? <span className={styles.muted}> · for {d.fields.HOLDER}</span> : null}</span>
                    <button className={styles.link} onClick={() => setBoard((b) => ({ ...b, [slot.id]: (b[slot.id] ?? []).filter((_, j) => j !== i) }))}>Remove</button>
                  </div>
                  <table className={styles.table}><tbody>
                    {Object.entries(FIELDS[slot.docType as DocType] ?? {}).map(([k, name]) => (
                      <tr key={k}>
                        <td>{name}</td>
                        <td>
                          <input className={styles.field} value={d.fields[k] ?? ''} placeholder="not on the document"
                            onChange={(e) => editDoc(slot.id, i, { field: k, value: e.target.value })} />
                          {d.fields[`_label_${k}`] && <div className={styles.muted}>read next to “{d.fields[`_label_${k}`]}”</div>}
                        </td>
                      </tr>
                    ))}
                  </tbody></table>
                  {d.confirmed
                    ? <p className={styles.ok}>Confirmed <button className={styles.link} onClick={() => editDoc(slot.id, i, { confirmed: false })}>Edit</button></p>
                    : <button className={styles.choice} onClick={() => editDoc(slot.id, i, { confirmed: true })}>These figures are right</button>}
                </div>
              ))}
            </section>
          ))}
          <section className={styles.card}>
            <h2 className={styles.h2}>Wealth statement</h2>
            <p className={styles.why}>Every filer also submits a wealth statement that must balance. <Link href="/dashboard/wealth">Balance it with Nisaab →</Link></p>
          </section>
          <div className={styles.actions}>
            <button className={styles.primary} disabled={!!busy} onClick={workOutTax}>Work out my tax</button>
            {!confirmedAll && <span className={styles.muted}>You can work it out now; unconfirmed or missing documents are left out and listed.</span>}
          </div>
        </>
      )}

      {stage === 'draft' && tax && inputs && line && (
        <>
          <section className={styles.card}>
            <h2 className={styles.h2}>Your draft return</h2>
            <div className={line.refund ? styles.ok : styles.bottom}>
              {line.refund ? `Refund due: ${rs(line.refund)}` : line.payable ? `Tax still to pay: ${rs(line.payable)}` : 'Nothing more to pay.'}
            </div>
            <table className={styles.table}><tbody>
              {inputs.incomeLines.map((l, i) => <tr key={`i${i}`}><td>{l.label}<div className={styles.muted}>{l.ref}</div></td><td>{rs(l.amount)}</td></tr>)}
              {tax.lines.map((l, i) => <tr key={`t${i}`} className={l.label.startsWith('Total') ? styles.total : undefined}><td>{l.label}<div className={styles.muted}>{l.ref}</div></td><td>{rs(l.amount)}</td></tr>)}
              {inputs.adjustable.map((l, i) => <tr key={`a${i}`}><td>Less: {l.label}<div className={styles.muted}>{l.ref}</div></td><td>−{rs(l.amount)}</td></tr>)}
              <tr className={styles.total}><td>{line.refund ? 'Refund due' : 'Tax still to pay'}</td><td>{rs(line.refund || line.payable)}</td></tr>
            </tbody></table>
          </section>
          {inputs.separate.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>Income taxed separately at source</h2>
              <p className={styles.why}>Shown in your return but not added to the income above. The tax already deducted on it is taken as settling it in this draft.</p>
              <table className={styles.table}><tbody>
                {inputs.separate.map((l, i) => <tr key={i}><td>{l.label}<div className={styles.muted}>{l.ref}</div></td><td>{rs(l.amount)}</td></tr>)}
              </tbody></table>
            </section>
          )}
          {inputs.missing.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>Not included yet</h2>
              <ul className={styles.list}>{inputs.missing.map((m) => <li key={m}>{m}: no confirmed document</li>)}</ul>
            </section>
          )}
          <section className={styles.card}>
            <p className={styles.why}>This is a draft to check, not tax advice. Rates: {tax.rules_note}</p>
            <div className={styles.actions}>
              <button className={styles.primary} onClick={download}>Download draft (for the IRIS extension)</button>
              <button className={styles.link} onClick={() => setStage('board')}>Back to my documents</button>
            </div>
          </section>
        </>
      )}

      {pending && (
        <section className={`${styles.card} ${styles.warnCard}`} role="alertdialog" aria-label="Check this document">
          {pending.mismatch && <p><b>{pending.mismatch}</b> It was added to “{pending.slot.title}”.</p>}
          {pending.question && <p>{pending.question}</p>}
          <div className={styles.actions}>
            <button className={styles.primary} onClick={() => addDoc(pending)}>{pending.question ? 'Yes, it is mine. Add it' : 'Add it anyway'}</button>
            <button className={styles.link} onClick={() => setPending(null)}>Don&apos;t add it</button>
          </div>
        </section>
      )}

      {busy && <p className={styles.status} aria-live="polite">{busy}</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}
      <input ref={fileInput} type="file" hidden accept="application/pdf,image/*" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); }} />
    </main>
  );
}
