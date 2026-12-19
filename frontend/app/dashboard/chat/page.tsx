// FILE: frontend/app/dashboard/chat/page.tsx | SAHARA: FILE MY TAX RETURN (TAX YEAR 2026)
// 1. Yes / no questions, one at a time, each with why Sahara asks it. Answered by tapping Yes or No. Sahara only
//    files: it takes no questions and has no voice (decided 2026-12-03). Questions about the law, typed or spoken,
//    in English or Urdu, go to Vakil (app/dashboard/vakil), which has the mic and reads answers aloud.
// 2. The board: one section per "yes" (salary, arrears, family, vehicles, property, other income, Zakat / donations /
//    pension, loans, gifts, bills, wealth statement). SAHARA's reader reads documents onto it; Nisaab's balanced
//    wealth statement fills the wealth section.
// 3. "Check my board": the return service (services/sahara_return, tax-Calculations) says what's missing, then shows
//    a plain summary to confirm. 4. Confirmed: the tax, the wealth reconciliation, the IRIS draft and the IRIS plan.
// Saved in this browser only, per account: answers and figures, never the documents themselves.
// "My assets" (lib/sahara/savedAssets.ts): what the user saved once fills the vehicles, property and wealth sections,
// and answers the questions it can; a change there is brought onto the board the next time it opens.
// 5. Approve: the confirmed return and its IRIS plan are saved to the user's account (Supabase table filings, one
//    row per tax year, earlier years kept). The IRIS extension signs in and loads the plan from there.
'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ibanProblem } from '@/lib/sahara/iban';
import { supabase } from '@/lib/supabaseClient';
import {
  answerOf, answered, changeFrom, emptyIntake, nextQuestion, record, stopReason, TAX_YEAR, type Intake,
} from '@/lib/sahara/filing';
import { loadHandover, type Handover } from '@/lib/sahara/nisaabHandover';
import {
  answersFromSavedAssets, fillBoardFromSavedAssets, listSavedAssets, removeSavedBankAccounts, savedAssetsStamp, type SavedAsset,
} from '@/lib/sahara/savedAssets';
import Board from './board/Board';
import { applyHandover, formToSend } from './board/draft';
import { approveFiling, filingRow } from '@/lib/sahara/filings';
import type { Issue, Obj } from './board/spec';
import styles from './sahara.module.css';

const RETURN_URL = process.env.NEXT_PUBLIC_RETURN_URL || 'http://localhost:8004';
const rs = (n: number) => 'Rs ' + Math.round(n).toLocaleString('en-PK');

type Stage = 'questions' | 'board' | 'confirm' | 'draft';
interface DraftLine { label: string; value?: number | string; note?: string }
interface RunResult {
  status: 'handoff' | 'invalid' | 'incomplete' | 'needs_confirmation' | 'calculated';
  missing: Issue[]; wealth_missing: Issue[]; errors: Issue[]; warnings: Issue[];
  handoff_reason: string | null; summary: string[];
  tax: { total_tax: number; tax_paid: number; balance: number; outcome: string; steps: string[]; notes: string[] } | null;
  wealth: { gap: number; status: string; steps: string[]; hints: string[] } | null;
  draft: { title: string; outcome: string; balance: number; wealth_balanced: boolean; deadline: string;
    sections: { id: string; title: string; where: string; lines: DraftLine[] }[]; enter_yourself: string[];
    checks: string[]; disclaimer: string } | null;
  iris_plan?: Obj;
}

export default function SaharaPage() {
  const [userId, setUserId] = useState<string | null>(null);
  const [intake, setIntake] = useState<Intake>(emptyIntake());
  const [draft, setDraft] = useState<Obj>({});
  const [stage, setStage] = useState<Stage>('questions');
  const [result, setResult] = useState<RunResult | null>(null);
  const [checked, setChecked] = useState(false);
  const [handover, setHandover] = useState<Handover | null>(null);
  const [notice, setNotice] = useState<string | undefined>();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<{ state: 'idle' | 'saving' | 'saved' | 'error'; text?: string }>({ state: 'idle' });
  const loaded = useRef(false);
  const usedNisaab = useRef<string | null>(null);
  const usedExpenses = useRef<Record<string, number> | null>(null); // the expense figures that statement put there
  // The user's saved assets (null = still loading), and which of them are on the board already
  const [assets, setAssets] = useState<SavedAsset[] | null>(null);
  const [assetsError, setAssetsError] = useState<string | null>(null);
  const usedAssets = useRef<{ stamp: string; applied: string[] }>({ stamp: '', applied: [] });
  // SAHARA's document reader on Modal sleeps when idle; it is woken once the user starts, so it's ready for the board.
  const [reader, setReader] = useState<{ state: 'idle' | 'waking' | 'ready' | 'off' | 'error'; error?: string }>({ state: 'idle' });
  const woken = useRef(false);

  const key = userId ? `sahara.filing.${TAX_YEAR}.${userId}` : null;

  useEffect(() => {
    // This account's saved filing, and any balanced wealth statement Nisaab sent (a broken save starts fresh).
    supabase.auth.getUser().then(({ data }) => {
      const id = data.user?.id ?? null;
      if (id) {
        try {
          const saved = JSON.parse(localStorage.getItem(`sahara.filing.${TAX_YEAR}.${id}`) ?? 'null');
          if (saved) {
            setIntake(saved.intake ?? emptyIntake());
            setDraft(saved.draft ?? {});
            setStage(saved.stage === 'board' ? 'board' : 'questions');
            usedNisaab.current = saved.usedNisaab ?? null;
            usedExpenses.current = saved.usedExpenses ?? null;
            usedAssets.current = saved.usedAssets ?? { stamp: '', applied: [] };
          }
        } catch { /* ignore */ }
        setHandover(loadHandover(id, TAX_YEAR));
      }
      loaded.current = true;
      setUserId(id);
      listSavedAssets(supabase).then(setAssets).catch((e) => { setAssets([]); setAssetsError(e.message); });
    });
  }, []);
  useEffect(() => {
    if (!key || !loaded.current) return;
    try { localStorage.setItem(key, JSON.stringify({ intake, draft, stage: stage === 'questions' ? 'questions' : 'board', usedNisaab: usedNisaab.current, usedExpenses: usedExpenses.current, usedAssets: usedAssets.current })); } catch { /* full or blocked */ }
  }, [key, intake, draft, stage]);

  const question = nextQuestion(intake);
  const stopped = stopReason(intake);
  const startedQuestions = answered(intake).length > 0;
  // Questions My assets or Nisaab's statement already answers are not asked again ("from My assets")
  const found = handover?.found ?? {};
  const known: Record<string, true> = {
    ...answersFromSavedAssets(assets ?? [], TAX_YEAR),
    ...(found.gifts_given || found.gifts_received ? { 'answers.gifts': true } : {}),
    ...(found.zakat_deducted || found.donations || found.vps_contribution ? { 'answers.zakat_donations_pension': true } : {}),
  } as Record<string, true>;

  useEffect(() => {
    if (woken.current || !(stage === 'board' || startedQuestions)) return;
    woken.current = true;
    setReader({ state: 'waking' });
    fetch('/api/reader')
      .then((r) => r.json())
      .then((d) => setReader(d.ready ? { state: 'ready' } : d.configured ? { state: 'error', error: d.error } : { state: 'off' }))
      .catch(() => setReader({ state: 'error', error: 'Could not reach the document reader.' }));
  }, [stage, startedQuestions]);

  function answer(value: boolean) {
    if (!question) return;
    let next = record(intake, question.id, value);
    // Questions My assets already answers ("Do you own a vehicle?") are not asked again; the user can still change them
    for (let q = nextQuestion(next); q && known[q.id] && !stopReason(next); q = nextQuestion(next)) next = record(next, q.id, true);
    setIntake(next);
    if (!nextQuestion(next) && !stopReason(next)) setStage('board');
  }

  /** Nisaab's balanced statement, then My assets, onto the board. Nisaab's bank accounts replace the saved ones. */
  function fillBoard(current: Obj, withNisaab: boolean): { next: Obj; nisaab: boolean } {
    let next = current;
    let applied = usedAssets.current.applied;
    let nisaab = false;
    if (withNisaab && handover) {
      ({ draft: next, applied } = removeSavedBankAccounts(next, applied));
      const filled = applyHandover(next, handover, intake.answers, usedExpenses.current);
      usedExpenses.current = handover.wealth.expenses;
      nisaab = !!filled;
      next = filled ?? next;
      usedNisaab.current = handover.sentAt;
    }
    if (assets && !assetsError) {
      const r = fillBoardFromSavedAssets(next, intake.answers, assets, TAX_YEAR, { applied, fromNisaab: !!usedNisaab.current });
      next = r.draft;
      usedAssets.current = { stamp: savedAssetsStamp(assets, intake.answers), applied: r.applied };
    }
    return { next, nisaab };
  }

  // The board fills itself when it opens and something new is waiting: a statement Nisaab sent, or a change in My
  // assets. Nisaab fills only empty places; My assets brings its own items up to date. The rest stays as typed.
  useEffect(() => {
    if (stage !== 'board' || assets === null) return;
    const newStatement = !!handover && usedNisaab.current !== handover.sentAt;
    const newAssets = !assetsError && savedAssetsStamp(assets, intake.answers) !== usedAssets.current.stamp;
    if (!newStatement && !newAssets) return;
    const hadAssets = usedAssets.current.applied.length > 0;
    const { next, nisaab } = fillBoard(draft, newStatement);
    setDraft(next); // eslint-disable-line react-hooks/set-state-in-effect
    const notes = [];
    if (nisaab) notes.push('Nisaab sent your balanced wealth statement: it filled your wealth statement section.');
    // Money Nisaab balanced with that this board has no place for: the answer that opens it was "No"
    const rs = (n: number) => 'Rs ' + Math.round(n).toLocaleString('en-PK');
    const f = handover?.found ?? {};
    if (newStatement && !intake.answers.gifts && (f.gifts_given || f.gifts_received)) notes.push(`Nisaab counted ${
      rs((f.gifts_given ?? 0) + (f.gifts_received ?? 0))} of gifts, but you answered No to gifts: change that answer under Questions, or the wealth statement will not balance here.`);
    if (newStatement && !intake.answers.zakat_donations_pension && (f.zakat_deducted || f.donations)) notes.push(`Nisaab counted ${
      rs((f.zakat_deducted ?? 0) + (f.donations ?? 0))} of Zakat or donations, but you answered No to them: change that answer under Questions.`);
    if (newAssets && (assets.length || hadAssets)) notes.push('Your saved assets were filled in from My assets.');
    if (notes.length) setNotice(`${notes.join(' ')} Check them on the board.`);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stage, handover, assets]);

  // A new person (or a fresh start): forget this browser's saved answers and figures for the year. Nisaab's
  // latest balanced statement is applied again once the board opens.
  function startOver() {
    if (!window.confirm('Start a new return? Your answers and figures for this year in this browser are cleared. ' +
      'A return already saved for the IRIS extension stays saved.')) return;
    if (key) { try { localStorage.removeItem(key); } catch { /* blocked */ } }
    usedNisaab.current = null;
    usedExpenses.current = null;
    usedAssets.current = { stamp: '', applied: [] };
    setIntake(emptyIntake());
    setDraft({});
    setNotice(undefined);
    setStage('questions');
  }

  function fillFromNisaab() {
    if (!handover) return;
    const { next, nisaab } = fillBoard(draft, true);
    setDraft(next);
    setNotice(nisaab ? 'Your wealth statement was filled from Nisaab. Check it in the Wealth statement section.'
      : 'Nothing new to fill from Nisaab: your wealth statement already has these figures.');
  }

  function fillFromSavedAssets() {
    const { next } = fillBoard(draft, false);
    setDraft(next);
    setNotice('Your saved assets were filled in again from My assets.');
  }

  async function checkTaxReturn(confirmed: boolean) {
    setError(null);
    setBusy(confirmed ? 'Working out your tax…' : 'Checking your board…');
    try {
      const form = { ...formToSend(draft, confirmed), gates: intake.gates, answers: intake.answers };
      const res = await fetch(`${RETURN_URL}/run`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ form }) })
        .catch(() => { throw new Error("The return service isn't running. Start it with: cd services/sahara_return, then uvicorn app:app --port 8004"); });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not check the return.');
      const r = data as RunResult;
      setResult(r);
      setSaved({ state: 'idle' });
      setChecked(true);
      if (r.status === 'handoff') setStage('board');
      else if (r.status === 'invalid' || r.status === 'incomplete' || r.wealth_missing.length) setStage('board');
      else if (r.status === 'needs_confirmation') setStage('confirm');
      else if (r.status === 'calculated') setStage('draft');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not check the return.');
    } finally { setBusy(null); }
  }

  // What IRIS's dialogs ask that the return doesn't need (a plot's number and sector, a car's registration, the
  // remittance sender...): asked here, once, so the extension has nothing to ask. Kept in this browser.
  type Detail = { key: string; ask: string; hint?: string; default?: string; optional?: boolean };
  const irisKey = userId ? `sahara.iris.${TAX_YEAR}.${userId}` : null;
  const [irisDetails, setIrisDetails] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!irisKey) return;
    try { setIrisDetails(JSON.parse(localStorage.getItem(irisKey) ?? '{}')); } catch { /* ignore */ } // eslint-disable-line react-hooks/set-state-in-effect
  }, [irisKey]);
  function setIrisDetail(k: string, v: string) {
    const next = { ...irisDetails, [k]: v };
    setIrisDetails(next);
    if (irisKey) { try { localStorage.setItem(irisKey, JSON.stringify(next)); } catch { /* full or blocked */ } }
  }
  const planDetails = ((result?.iris_plan as { details?: Detail[] } | undefined)?.details ?? []);
  const irisAsks = planDetails.filter((d) => !d.default);
  // Bank IBANs: IRIS fills the title and bank from them; leaving them blank only means the extension skips that line
  const isBankId = (d: Detail) => /_iban$/.test(d.key);
  const irisMissing = irisAsks.filter((d) => !d.optional && !isBankId(d) && !(irisDetails[d.key] ?? '').trim());
  function planToSend(): Obj | undefined {
    const plan = result?.iris_plan as (Obj & { details?: Detail[] }) | undefined;
    if (!plan) return undefined;
    return { ...plan, details: (plan.details ?? []).map((d) => (!d.default && (irisDetails[d.key] ?? '').trim()
      ? { ...d, default: irisDetails[d.key].trim() } : d)) };
  }

  // The user has checked the return: keep it (and its IRIS plan) in their account for the extension and for later years
  async function approveAndSaveReturn() {
    if (!result?.iris_plan) return;
    setSaved({ state: 'saving' });
    try {
      const form = { ...formToSend(draft, true), gates: intake.gates, answers: intake.answers };
      await approveFiling(supabase, filingRow(TAX_YEAR, form, { ...result, iris_plan: planToSend() } as unknown as Obj,
        handover ? (handover as unknown as Obj) : null));
      setSaved({ state: 'saved', text: `Saved to your account. In IRIS, open the SAHARA extension, sign in with this ` +
        `account and press "Load my ${TAX_YEAR} plan".` });
    } catch (e) {
      setSaved({ state: 'error', text: e instanceof Error ? e.message : 'Could not save your filing.' });
    }
  }

  function downloadPlan() {
    if (!result?.iris_plan) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(planToSend(), null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url; a.download = `sahara-iris-plan-${TAX_YEAR}.json`; a.click();
    URL.revokeObjectURL(url);
  }

  const boardIssues = result && stage === 'board' ? result : null;
  const done = answered(intake);

  return (
    <main className={styles.main}>
      <span className={styles.who}>Sahara</span>
      <h1 className={styles.title}>File my tax return · {TAX_YEAR}</h1>
      <p className={styles.sub}>Tax year 1 July 2025 – 30 June 2026, the return IRIS is taking now. Sahara asks a few questions,
        reads your documents, checks everything and prepares the return for you to check before filing.</p>
      <ol className={styles.steps}>
        <li className={stage === 'questions' ? styles.on : undefined}>Questions</li>
        <li className={stage === 'board' ? styles.on : undefined}>Your board</li>
        <li className={stage === 'confirm' ? styles.on : undefined}>Confirm</li>
        <li className={stage === 'draft' ? styles.on : undefined}>Your return</li>
      </ol>

      {/* answers so far */}
      {stage === 'questions' && done.length > 0 && (
        <section className={styles.card}>
          {done.map((q) => (
            <div key={q.id} className={styles.answered}>
              <span>{q.ask}</span>
              <span><b>{answerOf(intake, q.id) ? 'Yes' : 'No'}</b>{' '}
                {known[q.id] && answerOf(intake, q.id) && <span className={styles.muted}>{q.id === 'answers.gifts' || q.id === 'answers.zakat_donations_pension' ? 'from Nisaab ' : 'from My assets '}</span>}
                <button className={styles.link} onClick={() => { setIntake(changeFrom(intake, q.id)); setStage('questions'); }}>Change</button></span>
            </div>
          ))}
        </section>
      )}

      {stopped && (
        <section className={`${styles.card} ${styles.warnCard}`}>
          <p>{stopped}</p>
          <p className={styles.why}><Link href="/dashboard/wealth">Nisaab</Link> · <Link href="/dashboard/vakil">Vakil</Link></p>
        </section>
      )}

      {stage === 'questions' && question && !stopped && (
        <section className={styles.card}>
          <h2 className={styles.question}>{question.ask}</h2>
          <p className={styles.why}><b>Why we ask:</b> {question.why}</p>
          <div className={styles.choices}>
            <button className={styles.choice} onClick={() => answer(true)}>Yes</button>
            <button className={styles.choice} onClick={() => answer(false)}>No</button>
          </div>
          <p className={styles.muted}>Not sure what this means? <Link href="/dashboard/vakil">Ask Vakil</Link>, in English or Urdu, by typing or speaking.</p>
        </section>
      )}

      {stage === 'questions' && !question && !stopped && (
        <section className={styles.card}>
          <p>All questions answered.</p>
          <button className={styles.primary} onClick={() => setStage('board')}>Open my board</button>
        </section>
      )}

      {stage === 'board' && (
        <>
          <p className={styles.note}>Fill each section; SAHARA&apos;s reader can read the documents marked for it.{' '}
            <button className={styles.link} onClick={() => setStage('questions')}>Change my answers</button>
            {' · '}<button className={styles.link} onClick={startOver}>Start a new return</button></p>
          <p className={assetsError ? styles.error : styles.note}>
            {assetsError ?? (assets?.length
              ? <>Your vehicles, property and other assets come from <Link href="/dashboard/assets">My assets</Link>.{' '}
                <button className={styles.link} onClick={fillFromSavedAssets}>Fill them in again</button></>
              : <>Save what you own once in <Link href="/dashboard/assets">My assets</Link> and it fills in here every year.</>)}
          </p>
          <p className={reader.state === 'error' || reader.state === 'off' ? styles.error : styles.muted} aria-live="polite">
            {reader.state === 'waking' && 'Document reader: waking up (about 2–3 minutes the first time). You can type figures meanwhile.'}
            {reader.state === 'ready' && 'Document reader: ready. PDFs and photos are read by SAHARA’s own model.'}
            {reader.state === 'off' && 'Document reader: not set up. Add SAHARA_READER_URL and SAHARA_READER_TOKEN to frontend/.env.local, then restart. You can still type every figure.'}
            {reader.state === 'error' && `Document reader: ${reader.error ?? 'not available'} You can still type every figure.`}
          </p>
          {result?.status === 'handoff' && result.handoff_reason && (
            <section className={`${styles.card} ${styles.warnCard}`}><p>{result.handoff_reason}</p></section>
          )}
          {boardIssues && (boardIssues.missing.length + boardIssues.wealth_missing.length + boardIssues.errors.length) > 0 && (
            <p className={styles.error} role="alert">
              {boardIssues.missing.length + boardIssues.wealth_missing.length + boardIssues.errors.length} thing(s) still need your attention. They&apos;re marked on the board.
            </p>
          )}
          <Board
            answers={intake.answers}
            draft={draft}
            onDraft={setDraft}
            missing={boardIssues ? [...boardIssues.missing, ...boardIssues.wealth_missing] : []}
            errors={boardIssues?.errors ?? []}
            warnings={boardIssues?.warnings ?? []}
            checked={checked}
            busy={!!busy}
            onCheck={() => checkTaxReturn(false)}
            notice={notice}
            nisaab={handover}
            onUseNisaab={fillFromNisaab}
          />
        </>
      )}

      {stage === 'confirm' && result && (
        <section className={styles.card}>
          <h2 className={styles.h2}>Is this right?</h2>
          <p className={styles.why}>Sahara works out your tax only from what you confirm here.</p>
          <ul className={styles.list}>{result.summary.map((l, i) => <li key={i}>{l}</li>)}</ul>
          {result.warnings.length > 0 && (
            <>
              <h3 className={styles.h2}>Worth a second look</h3>
              <ul className={styles.list}>{result.warnings.map((w, i) => <li key={i}>{w.message}</li>)}</ul>
            </>
          )}
          <div className={styles.actions}>
            <button className={styles.primary} disabled={!!busy} onClick={() => checkTaxReturn(true)}>Yes, this is right. Work out my tax</button>
            <button className={styles.link} onClick={() => setStage('board')}>Back to my board</button>
          </div>
        </section>
      )}

      {stage === 'draft' && result?.tax && result.draft && (
        <>
          <section className={styles.card}>
            <h2 className={styles.h2}>{result.draft.title}</h2>
            <div className={result.tax.balance < 0 ? styles.ok : styles.bottom}>
              {result.tax.balance < 0 ? `Refund due: ${rs(-result.tax.balance)}` : result.tax.balance > 0 ? `Tax still to pay: ${rs(result.tax.balance)}` : 'Nothing more to pay.'}
            </div>
            <p className={styles.why}>Total tax {rs(result.tax.total_tax)} · already deducted or paid {rs(result.tax.tax_paid)} ·
              wealth statement {result.draft.wealth_balanced ? 'balances' : 'does not balance yet'} · deadline: {result.draft.deadline}</p>
          </section>
          {result.draft.sections.map((s) => (
            <section key={s.id} className={styles.card}>
              <h2 className={styles.h2}>{s.title}</h2>
              <p className={styles.muted}>IRIS: {s.where}</p>
              <table className={styles.table}><tbody>
                {s.lines.map((l, i) => (
                  <tr key={i}><td>{l.label}{l.note && <div className={styles.muted}>{l.note}</div>}</td>
                    <td>{typeof l.value === 'number' ? rs(l.value) : l.value ?? ''}</td></tr>
                ))}
              </tbody></table>
            </section>
          ))}
          <section className={styles.card}>
            <h2 className={styles.h2}>How your tax was worked out</h2>
            <ul className={styles.list}>{result.tax.steps.map((l, i) => <li key={i}>{l}</li>)}</ul>
            {result.wealth && (<>
              <h2 className={styles.h2}>Wealth reconciliation</h2>
              <ul className={styles.list}>{result.wealth.steps.map((l, i) => <li key={i}>{l}</li>)}</ul>
            </>)}
          </section>
          {(result.draft.enter_yourself.length > 0 || result.draft.checks.length > 0) && (
            <section className={styles.card}>
              {result.draft.enter_yourself.length > 0 && (<>
                <h2 className={styles.h2}>You enter these yourself on IRIS</h2>
                <ul className={styles.list}>{result.draft.enter_yourself.map((l, i) => <li key={i}>{l}</li>)}</ul>
              </>)}
              {result.draft.checks.length > 0 && (<>
                <h2 className={styles.h2}>Check before you submit</h2>
                <ul className={styles.list}>{result.draft.checks.map((l, i) => <li key={i}>{l}</li>)}</ul>
              </>)}
            </section>
          )}
          {irisAsks.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>What IRIS will also ask</h2>
              <p className={styles.note}>Your tax doesn&apos;t depend on these, but IRIS&apos;s forms ask for them. Fill them here once
                and the extension fills IRIS without asking you anything.
                {irisMissing.length > 0 ? ` ${irisMissing.length} still empty.` : ' All filled.'}</p>
              {irisAsks.map((d) => (
                <label key={d.key} className={styles.irisField}>
                  {d.ask}{(d.optional || isBankId(d)) && <span className={styles.muted}> (optional)</span>}
                  <input value={irisDetails[d.key] ?? ''} placeholder={d.hint ?? ''} onChange={(e) => setIrisDetail(d.key, e.target.value)} />
                  {isBankId(d) && ibanProblem(irisDetails[d.key] ?? '') && (
                    <span className={styles.error} role="alert">{ibanProblem(irisDetails[d.key] ?? '')}</span>)}
                </label>
              ))}
            </section>
          )}
          <section className={styles.card}>
            <p className={styles.why}>{result.draft.disclaimer}</p>
            <div className={styles.actions}>
              <button className={styles.primary} onClick={approveAndSaveReturn} disabled={!result.iris_plan || saved.state === 'saving'}>
                {saved.state === 'saved' ? 'Saved again (replace)' : saved.state === 'saving' ? 'Saving…' : 'Approve and save for the IRIS extension'}
              </button>
              <button className={styles.link} onClick={downloadPlan} disabled={!result.iris_plan}>Download the plan file instead</button>
              <button className={styles.link} onClick={() => setStage('board')}>Back to my board</button>
            </div>
            {saved.text && (
              <p className={saved.state === 'error' ? styles.error : styles.status} role={saved.state === 'error' ? 'alert' : 'status'}>
                {saved.text}
              </p>
            )}
          </section>
        </>
      )}

      {busy && <p className={styles.status} aria-live="polite">{busy}</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}
    </main>
  );
}
