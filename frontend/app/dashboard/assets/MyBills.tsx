// FILE: frontend/app/dashboard/assets/MyBills.tsx | MY BILLS: THE REFERENCE NUMBER ON EACH BILL, ENTERED ONCE
// A bank statement shows a bill payment as "1LINK BILL PMT 12141100234500": the number, never the company. With the
// number saved here, Nisaab puts each bill in the right expense line on the wealth statement (electricity, gas, water,
// phone and internet), on every statement, every year. Bills are not assets: they never appear in the wealth statement.
'use client';

import { useEffect, useRef, useState } from 'react';
import { supabase } from '@/lib/supabaseClient';
import { BILL_TYPES, checkBill, deleteSavedAsset, listBills, saveBill, type SavedAsset } from '@/lib/sahara/savedAssets';
import { useConfirm } from '@/components/ui';
import styles from './assets.module.css';

interface Form { id?: string; name: string; type: string; reference: string }

export default function MyBills() {
  const [confirm, confirmDialog] = useConfirm();
  // the sidebar's "My bills" link: come to this section once it is on the page
  const cameFor = useRef(false);
  const [bills, setBills] = useState<SavedAsset[] | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => listBills(supabase).then(setBills).catch((e) => { setBills([]); setError(e instanceof Error ? e.message : String(e)); });
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (bills === null || cameFor.current || window.location.hash !== '#bills') return;
    cameFor.current = true;
    document.getElementById('bills')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [bills]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!form) return;
    const found = checkBill(form.name, form.type, form.reference, bills ?? [], form.id);
    setProblems(found);
    if (found.length) return;
    setBusy(true); setError(null);
    try {
      await saveBill(supabase, form.name, form.type, form.reference, form.id);
      setForm(null);
      await load();
    } catch (err) {
      const m = err instanceof Error ? err.message : String(err);
      // before the migration the database refuses the new kind
      setError(/check constraint|violates/i.test(m)
        ? 'Your database does not take bills yet: run supabase/migrations/20261220_saved_assets_bills.sql once in the Supabase SQL editor.'
        : m);
    } finally { setBusy(false); }
  }

  async function remove(b: SavedAsset, origin?: HTMLElement) {
    if (!(await confirm({ title: `Remove ${b.name}?`, confirm: 'Remove', cancel: 'Keep it', origin }))) return;
    setBusy(true);
    try { await deleteSavedAsset(supabase, b.id); await load(); } catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setBusy(false); }
  }

  const typeName = (t: unknown) => BILL_TYPES.find(([v]) => v === t)?.[1] ?? String(t ?? '');
  const formView = form && (
    <form className={styles.card} onSubmit={submit} aria-label={form.id ? 'Change a bill' : 'Add a bill'}>
      <h3 className={styles.h3}>{form.id ? `Change ${form.name}` : 'Add a bill'}</h3>
      {problems.length > 0 && <ul className={styles.error} role="alert">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      <div className={styles.fields}>
        <label className={styles.field}>Name
          <input value={form.name} autoFocus maxLength={120} placeholder="e.g. IESCO, home" onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </label>
        <label className={styles.field}>Kind of bill
          <select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
            <option value="">Choose</option>
            {BILL_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label className={styles.field}>Reference or consumer number
          <input value={form.reference} inputMode="numeric" placeholder="As printed on the bill"
            onChange={(e) => setForm({ ...form, reference: e.target.value })} />
        </label>
      </div>
      <div className={styles.tools}>
        <button type="submit" className={styles.primary} disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
        <button type="button" className={styles.link} onClick={() => { setForm(null); setProblems([]); }}>Cancel</button>
      </div>
    </form>
  );

  return (
    <section className={`${styles.group} ${styles.anchor}`} id="bills" aria-labelledby="bills-h">
      {confirmDialog}
      <h2 className={styles.h2} id="bills-h">My bills</h2>
      <p className={styles.muted} style={{ marginTop: 10 }}>Bank statements show a bill as its number only. Save each bill&apos;s reference number once and Nisaab puts
        it under electricity, gas, water or phone on your wealth statement. These are not assets.</p>
      {error && <p className={styles.error} role="alert">{error}</p>}
      <ul className={styles.list}>
        {(bills ?? []).map((b) => (form?.id === b.id ? <li key={b.id}>{formView}</li> : (
          <li key={b.id} className={styles.item}>
            <div className={styles.what}>
              <strong>{b.name}</strong>
              <span>{typeName(b.details.bill_type)} · {String(b.details.reference ?? '')}</span>
            </div>
            <div className={styles.tools}>
              <button className={styles.link} onClick={() => { setProblems([]); setForm({ id: b.id, name: b.name, type: String(b.details.bill_type ?? ''), reference: String(b.details.reference ?? '') }); }}>Change</button>
              <button className={`${styles.link} ${styles.danger}`} disabled={busy} onClick={(e) => remove(b, e.currentTarget)}>Remove</button>
            </div>
          </li>
        )))}
      </ul>
      {form && !form.id && formView}
      {!form && <p><button className={styles.secondary} onClick={() => { setProblems([]); setForm({ name: '', type: '', reference: '' }); }}>Add a bill</button></p>}
    </section>
  );
}
