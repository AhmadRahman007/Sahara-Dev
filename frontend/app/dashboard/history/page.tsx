// FILE: frontend/app/dashboard/history/page.tsx | FILING HISTORY: EVERY RETURN THE USER APPROVED IN SAHARA
// One row per tax year (Supabase table filings, lib/sahara/filings.ts). Opening a year shows the saved return: the
// tax, the wealth check, the IRIS lines, and what was owned and owed. Nothing is worked out again here: it shows what
// the user confirmed at the time.
'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { supabase } from '@/lib/supabaseClient';
import { getFilingDetails, listFilings, setFilingSubmitted, deleteFiling, type FilingDetail, type FilingSummary } from '@/lib/sahara/filings';
import { kindLabel } from '@/lib/sahara/savedAssets';
import { page as pg, useConfirm } from '@/components/ui';
import styles from '../assets/assets.module.css';

type Obj = Record<string, unknown>;
interface Line { label: string; value?: number | string; note?: string }
interface Section { id: string; title: string; where?: string; lines: Line[] }
const rs = (n: unknown) => (typeof n === 'number' ? 'Rs ' + Math.round(n).toLocaleString('en-PK') : '-');
const amount = (v: unknown): unknown => (v && typeof v === 'object' ? (v as Obj).value : v);
const day = (iso: string) => new Date(iso).toLocaleDateString('en-PK', { year: 'numeric', month: 'long', day: 'numeric' });
const result = (balance: number | null) => (balance === null ? 'No tax figure saved'
  : balance < 0 ? `Refund of ${rs(-balance)}` : balance > 0 ? `Tax due: ${rs(balance)}` : 'Nothing due');

function SavedReturn({ f }: { f: FilingDetail }) {
  const tax = (f.draft.tax ?? {}) as Obj;
  const wealthCheck = f.draft.wealth_check as Obj | null;
  const sections = (((f.draft.draft ?? {}) as Obj).sections ?? []) as Section[];
  const wealth = (((f.draft.form ?? {}) as Obj).wealth ?? {}) as { assets?: Obj[]; liabilities?: Obj[] };
  const owned = [...(wealth.assets ?? []), ...(wealth.liabilities ?? [])];
  return (
    <div className={styles.sale} style={{ display: 'block' }}>
      <table className={styles.table}><tbody>
        <tr><td>Taxable income</td><td>{rs(tax.taxable_income)}</td></tr>
        <tr><td>Total tax</td><td>{rs(tax.total_tax)}</td></tr>
        <tr><td>Already deducted or paid</td><td>{rs(tax.tax_paid)}</td></tr>
        <tr><td>Result</td><td>{result(f.balance)}</td></tr>
        <tr><td>Wealth statement</td><td>{wealthCheck ? (wealthCheck.status === 'balanced' ? 'Balanced' : `Difference of ${rs(wealthCheck.gap)}`) : 'Not checked'}</td></tr>
      </tbody></table>
      {owned.length > 0 && (
        <details>
          <summary className={styles.h3}>What you owned and owed ({owned.length})</summary>
          <table className={styles.table}><tbody>
            <tr><td><b>Item</b></td><td><b>30 June {f.tax_year - 1}</b></td><td><b>30 June {f.tax_year}</b></td></tr>
            {owned.map((a, i) => (
              <tr key={i}><td>{String(a.description || kindLabel(String(a.head)))}<div className={styles.muted}>{kindLabel(String(a.head)).replace(/ \(.*/, '')}</div></td>
                <td>{rs(amount(a.opening))}</td><td>{rs(amount(a.closing))}</td></tr>
            ))}
          </tbody></table>
        </details>
      )}
      {sections.map((s) => (
        <details key={s.id}>
          <summary className={styles.h3}>{s.title}</summary>
          <table className={styles.table}><tbody>
            {s.lines.map((l, i) => (
              <tr key={i}><td>{l.label}{l.note && <div className={styles.muted}>{l.note}</div>}</td>
                <td>{typeof l.value === 'number' ? rs(l.value) : l.value ?? ''}</td></tr>
            ))}
          </tbody></table>
        </details>
      ))}
    </div>
  );
}

export default function HistoryPage() {
  const [confirm, confirmDialog] = useConfirm();
  const [filings, setFilings] = useState<FilingSummary[] | null>(null);
  const [open, setOpen] = useState<FilingDetail | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listFilings(supabase).then(setFilings).catch((e) => { setFilings([]); setError('Could not load your filings: ' + e.message); });
  }, []);

  async function openFiling(year: number) {
    if (open?.tax_year === year) { setOpen(null); return; }
    setBusy(year); setError(null);
    try {
      setOpen(await getFilingDetails(supabase, year));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not open this filing.');
    } finally { setBusy(null); }
  }

  async function remove(f: FilingSummary, origin?: HTMLElement) {
    if (!(await confirm({ title: `Delete your saved ${f.tax_year} return?`, body: "The IRIS extension won't be able to load it any more; you can approve it again in Sahara to save it anew.", confirm: 'Delete', cancel: 'Keep it', origin }))) return;
    setBusy(f.tax_year); setError(null);
    try {
      await deleteFiling(supabase, f.tax_year);
      if (open?.tax_year === f.tax_year) setOpen(null);
      const left = await listFilings(supabase);
      setFilings(left);
      // without the database's delete policy nothing is removed and no error comes back
      if (left.some((x) => x.tax_year === f.tax_year)) setError('It was not deleted: the database does not allow it yet (run supabase/migrations/20261202_filings.sql again in Supabase).');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not delete this filing.');
    } finally { setBusy(null); }
  }

  async function markSubmitted(f: FilingSummary) {
    setBusy(f.tax_year); setError(null);
    try {
      await setFilingSubmitted(supabase, f.tax_year, f.status !== 'filed');
      setFilings(await listFilings(supabase));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not update this filing.');
    } finally { setBusy(null); }
  }

  return (
    <main className={pg.page}>
      {confirmDialog}
      <header className={pg.head}>
        <div className={pg.headText}>
          <span className={pg.eyebrow}>Your records</span>
          <h1 className={pg.h1}>Filing history</h1>
          <p className={pg.lede}>Every return you approved in Sahara, newest first. Open a year to see exactly what was in it.</p>
        </div>
      </header>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {filings === null && <p className={styles.sub}>Loading your filings…</p>}
      {filings && !filings.length && !error && (
        <section className={styles.card}>
          <p>No filings yet. File your return in Sahara and press &ldquo;Approve and save&rdquo; at the end: it will appear here.</p>
          <p className={styles.linkRow}><Link className={styles.linkBtn} href="/dashboard/chat">File your return</Link></p>
        </section>
      )}
      {filings && filings.length > 0 && (
        <ul className={styles.list}>
          {filings.map((f) => (
            <li key={f.tax_year} className={styles.item}>
              <div className={styles.what}>
                <strong>Tax year {f.tax_year}</strong>
                <span>1 July {f.tax_year - 1} to 30 June {f.tax_year}</span>
                <span className={styles.muted}>Approved {day(f.updated_at)}</span>
              </div>
              <div className={styles.value}>
                <span>{result(f.balance)}</span>
                <span className={styles.muted}>{f.status === 'filed' ? 'Submitted on IRIS' : 'Not submitted on IRIS yet'}</span>
              </div>
              <div className={styles.tools}>
                <button className={styles.link} disabled={busy !== null} aria-expanded={open?.tax_year === f.tax_year} onClick={() => openFiling(f.tax_year)}>
                  {busy === f.tax_year ? 'One moment…' : open?.tax_year === f.tax_year ? 'Close' : 'See the return'}</button>
                <button className={styles.link} disabled={busy !== null} onClick={() => markSubmitted(f)}>
                  {f.status === 'filed' ? "I haven't submitted it" : 'I submitted it on IRIS'}</button>
                <button className={styles.link} disabled={busy !== null} onClick={(e) => remove(f, e.currentTarget)}>Delete</button>
              </div>
              {open?.tax_year === f.tax_year && <SavedReturn f={open} />}
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
