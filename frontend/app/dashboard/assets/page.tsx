// FILE: frontend/app/dashboard/assets/page.tsx | MY ASSETS: ENTER WHAT YOU OWN ONCE
// Everything the user owns and owes, kept in their account (lib/sahara/savedAssets.ts, Supabase table saved_assets).
// Sahara's board and Nisaab fill themselves from this list, so it is typed once and only changed when something is
// bought or sold. A sale is recorded, not deleted: that year's return needs the sale price and date.
'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { supabase } from '@/lib/supabaseClient';
import { TAX_YEAR } from '@/lib/sahara/filing';
import {
  ASSET_KINDS, assetStateInYear, checkSavedAsset, DEBT_KINDS, deleteSavedAsset, hasBalance, isDebt, isInTaxYear, kindLabel,
  listSavedAssets, markAssetAsSold, saveAsset, taxYearOf, type NewAsset, type SavedAsset,
} from '@/lib/sahara/savedAssets';
import { page as pg, useConfirm } from '@/components/ui';
import styles from './assets.module.css';
import MyBills from './MyBills';

interface Detail { key: string; label: string; hint?: string; number?: boolean; date?: boolean; options?: [string, string][];
  when?: (d: Record<string, string>) => boolean }
const YES_NO: [string, string][] = [['yes', 'Yes'], ['no', 'No']];
const LOAN_DETAILS: Detail[] = [
  { key: 'lender_type', label: 'Who lent it', options: [['bank', 'A bank or finance company'], ['relative', 'A relative'], ['other', 'Someone else']] },
  { key: 'taken_on', label: 'Date you took it', date: true, hint: 'Only needed if you took it this tax year' },
  { key: 'amount_taken', label: 'How much you borrowed (Rs)', number: true, hint: 'The amount you received' },
  { key: 'through_bank', label: 'Received by bank transfer or cheque?', options: YES_NO, when: (d) => d.lender_type !== 'bank' },
  { key: 'lender_ntn', label: 'Does the lender have an NTN?', options: YES_NO, when: (d) => d.lender_type !== 'bank' },
];
const DETAILS: Record<string, Detail[]> = {
  motor_vehicle: [
    { key: 'vehicle_kind', label: 'Type', options: [['car', 'Car'], ['motorcycle', 'Motorcycle'], ['other', 'Other']] },
    { key: 'reg_no', label: 'Registration number', hint: 'e.g. LEA-1234' },
    { key: 'make', label: 'Make', hint: 'e.g. Honda' },
    { key: 'model', label: 'Model', hint: 'e.g. City 1.5 Aspire' },
    { key: 'engine_cc', label: 'Engine size (cc)', number: true },
    { key: 'purchase_tax', label: 'Advance tax paid when you bought it (231B)', number: true, hint: 'Rs, if any' },
  ],
  property: [
    { key: 'property_kind', label: 'Type', options: [['plot', 'Plot'], ['house', 'House'], ['flat', 'Flat'], ['other', 'Other']] },
    { key: 'iris_type', label: 'Used as', options: [['Residential Property', 'Residential'], ['Commercial Property', 'Commercial'],
      ['Agricultural Property', 'Agricultural'], ['Industrial Property', 'Industrial']] },
    { key: 'area', label: 'Land area', hint: 'e.g. 10' },
    { key: 'area_unit', label: 'Area unit', options: ['Marla', 'Kanal', 'Acre', 'Square Foot', 'Square Yard', 'Square Meter'].map((u) => [u, u] as [string, string]) },
    { key: 'plot_no', label: 'Plot, house or flat number' },
    { key: 'sector', label: 'Sector, mohalla or block' },
    { key: 'city', label: 'City' },
    { key: 'district', label: 'District' },
    { key: 'province', label: 'Province or territory', options: [['Punjab', 'Punjab'], ['Sindh', 'Sindh'], ['Khyber Pakhtunkhwa', 'Khyber Pakhtunkhwa'],
      ['Balochistan', 'Balochistan'], ['ICT', 'Islamabad (ICT)'], ['AJK', 'AJK'], ['Gilgit Baltistan', 'Gilgit Baltistan']] },
    { key: 'purchase_tax', label: 'Advance tax paid when you bought it (236K)', number: true, hint: 'Rs, if any' },
    { key: 'rented_out', label: 'Do you rent it out?', options: YES_NO },
  ],
  cash: [{ key: 'cash_type', label: 'Is this', options: [['bank', 'A bank account or mobile wallet'], ['in_hand', 'Cash in hand']] }],
  loan: LOAN_DETAILS,
  mortgage: [...LOAN_DETAILS,
    { key: `markup_${TAX_YEAR}`, label: `Markup paid in tax year ${TAX_YEAR} (Rs)`, number: true, hint: 'For the home-loan tax credit (s.63A)' }],
};

/** What a sale needs, by kind: the date and price always; for property also the tax paid and the ATL (the rate). */
const SALE_DETAILS: Record<string, Detail[]> = {
  property: [
    { key: 'sale_tax', label: 'Advance tax paid on the sale (236C, Rs)', number: true, hint: '0 if none' },
    { key: 'atl_at_sale', label: 'Were you on the Active Taxpayers List on the date of sale?', options: YES_NO,
      hint: 'Check by SMS: ATL <CNIC> to 9966. It decides the rate on property bought after 1 July 2024' },
  ],
};

/** The quick "add" buttons: the kind opens with the right fields. */
const ADD_BUTTONS: [string, string][] = [['property', 'Add a property'], ['motor_vehicle', 'Add a vehicle'],
  ['cash', 'Add a bank account or cash'], ['precious_possession', 'Add gold or jewellery'], ['investment', 'Add an investment'],
  ['household_effects', 'Add something else I own'], ['loan', 'Add a loan or debt']];

const OPENING = String(TAX_YEAR - 1);
const CLOSING = String(TAX_YEAR);
const rs = (n: number | null | undefined) => (n === null || n === undefined ? '-' : 'Rs ' + Math.round(n).toLocaleString('en-PK'));
const day = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-PK', { year: 'numeric', month: 'short', day: 'numeric' });

/** The form works on text; it becomes a NewAsset when saved. */
interface FormState { id?: string; kind: string; name: string; cost: string; acquired_on: string; sold_on: string; sale_price: string;
  balances: Record<string, string>; details: Record<string, string> }
const emptyForm = (kind: string): FormState => ({ kind, name: '', cost: '', acquired_on: '', sold_on: '', sale_price: '', balances: {}, details: {} });
const text = (n: number | null | undefined) => (n === null || n === undefined ? '' : String(n));
const toForm = (a: SavedAsset): FormState => ({ id: a.id, kind: a.kind, name: a.name, cost: text(a.cost), acquired_on: a.acquired_on ?? '',
  sold_on: a.sold_on ?? '', sale_price: text(a.sale_price),
  balances: Object.fromEntries(Object.entries(a.balances).map(([k, v]) => [k, String(v)])),
  details: Object.fromEntries(Object.entries(a.details).map(([k, v]) => [k, String(v)])) });

/** "1,800,000" -> 1800000; empty -> null; anything else -> NaN (reported). */
function readAmount(s: string): number | null {
  const t = s.replace(/rs\.?|,|\s/gi, '');
  if (!t) return null;
  return /^\d+(\.\d{1,2})?$/.test(t) ? Number(t) : NaN;
}

function fromForm(f: FormState): { asset: NewAsset; problems: string[] } {
  const problems: string[] = [];
  const amount = (s: string, what: string) => {
    const n = readAmount(s);
    if (Number.isNaN(n)) { problems.push(`${what}: enter a number, for example 1800000.`); return null; }
    return n;
  };
  const balance = hasBalance(f.kind);
  const balances: Record<string, number> = {};
  if (balance) {
    for (const y of [...new Set([...Object.keys(f.balances), OPENING, CLOSING])]) {
      const n = amount(f.balances[y] ?? '', `Value on 30 June ${y}`);
      if (n !== null) balances[y] = n;
    }
    if (!problems.length && (balances[OPENING] === undefined || balances[CLOSING] === undefined)) {
      problems.push(`Enter the value on 30 June ${OPENING} and on 30 June ${CLOSING}. Use 0 if you didn't have it then.`);
    }
  }
  const details: Record<string, string | number> = {};
  for (const d of [...(DETAILS[f.kind] ?? []), ...(f.sold_on ? SALE_DETAILS[f.kind] ?? [] : [])]) {
    const v = (f.details[d.key] ?? '').trim();
    if (!v) continue;
    if (d.number) { const n = amount(v, d.label); if (n !== null) details[d.key] = n; } else details[d.key] = v;
  }
  return {
    problems,
    asset: { kind: f.kind, name: f.name.trim(), cost: balance ? null : amount(f.cost, 'What you paid'),
      acquired_on: balance ? null : f.acquired_on || null, sold_on: balance ? null : f.sold_on || null,
      sale_price: balance ? null : amount(f.sale_price, 'What you sold it for'), balances, details },
  };
}

/** What happens to this asset at the next filing, in plain words. */
function filingNote(a: SavedAsset): string {
  if (hasBalance(a.kind)) return isInTaxYear(a, TAX_YEAR) ? `In your ${TAX_YEAR} return` : 'Zero on both dates: not in this return';
  const s = assetStateInYear(a, TAX_YEAR);
  if (s === 'after' && a.acquired_on) return `Goes in your ${taxYearOf(a.acquired_on)} return`;
  if (s === 'before') return 'Sold before this tax year';
  if (s === 'sold') return `In your ${TAX_YEAR} return, as sold`;
  const later = a.sold_on ? `; the sale goes in your ${taxYearOf(a.sold_on)} return` : '';
  return `In your ${TAX_YEAR} return${s === 'bought' ? ', as bought this year' : ''}${later}`;
}

export default function AssetsPage() {
  const [confirm, confirmDialog] = useConfirm();
  const [assets, setAssets] = useState<SavedAsset[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [sale, setSale] = useState<{ id: string; date: string; price: string; details: Record<string, string> } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listSavedAssets(supabase).then(setAssets).catch((e) => { setAssets([]); setError(e.message); });
  }, []);

  /** Do one change, then show the list as the database has it. */
  async function change(work: () => Promise<void>, done: string) {
    setBusy(true); setError(null); setNotice(null);
    try {
      await work();
      setAssets(await listSavedAssets(supabase));
      setForm(null); setSale(null); setProblems([]); setNotice(done);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save this.');
    } finally { setBusy(false); }
  }

  function openForm(f: FormState) { setForm(f); setSale(null); setProblems([]); setNotice(null); setError(null); }

  function submitAsset(e: React.FormEvent) {
    e.preventDefault();
    if (!form) return;
    const { asset, problems: typed } = fromForm(form);
    const found = [...typed, ...(typed.length ? [] : checkSavedAsset(asset, (assets ?? []).filter((a) => a.id !== form.id)))];
    setProblems(found);
    if (found.length) return;
    change(() => saveAsset(supabase, asset, form.id), `${asset.name} is saved. ${filingNote({ ...asset, id: '' })}.`);
  }

  function submitSale(e: React.FormEvent, a: SavedAsset) {
    e.preventDefault();
    if (!sale) return;
    const price = readAmount(sale.price);
    const found = Number.isNaN(price) ? ['What you sold it for: enter a number, for example 1800000.']
      : checkSavedAsset({ ...a, sold_on: sale.date || null, sale_price: price },
        (assets ?? []).filter((x) => x.id !== a.id)).concat(!sale.date && price === null ? ['Enter the date and the price.'] : []);
    const details: Record<string, string | number> = { ...a.details };
    for (const d of SALE_DETAILS[a.kind] ?? []) {
      const v = (sale.details[d.key] ?? '').trim();
      if (!v) { delete details[d.key]; continue; }
      if (d.number) {
        const n = readAmount(v);
        if (n === null || Number.isNaN(n)) found.push(`${d.label}: enter a number.`); else details[d.key] = n;
      } else details[d.key] = v;
    }
    if (a.kind === 'property' && !sale.details.atl_at_sale) found.push('Say whether you were on the Active Taxpayers List on the date of sale: it decides the rate.');
    setProblems(found);
    if (found.length) return;
    change(() => markAssetAsSold(supabase, a.id, sale.date, price, details), `${a.name} is marked as sold.`);
  }

  async function remove(a: SavedAsset, origin?: HTMLElement) {
    if (!(await confirm({ title: `Remove ${a.name}?`, body: 'Do this only if it was added by mistake. If you sold it, mark it as sold instead.', confirm: 'Remove', cancel: 'Keep it', origin }))) return;
    change(() => deleteSavedAsset(supabase, a.id), `${a.name} is removed.`);
  }

  const field = (label: string, value: string, set: (v: string) => void, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label key={label} className={styles.field}>{label}
      <input value={value} onChange={(e) => set(e.target.value)} {...props} />
    </label>
  );

  const list = assets ?? [];
  const groups = [
    { title: 'What I own', items: list.filter((a) => !isDebt(a.kind) && !a.sold_on) },
    { title: 'What I owe', items: list.filter((a) => isDebt(a.kind)) },
    { title: 'Sold', items: list.filter((a) => a.sold_on) },
  ].filter((g) => g.items.length);

  const formView = form && (
    <form className={styles.card} onSubmit={submitAsset} aria-label={form.id ? 'Change an asset' : 'Add an asset'}>
      <h2 className={styles.h2}>{form.id ? `Change ${form.name || 'this asset'}` : isDebt(form.kind) ? 'Add something you owe' : 'Add something you own'}</h2>
      <div className={styles.fields}>
        <label className={styles.field}>Kind
          <select value={form.kind} disabled={!!form.id} onChange={(e) => setForm({ ...emptyForm(e.target.value), name: form.name })}>
            {(isDebt(form.kind) ? DEBT_KINDS : ASSET_KINDS).map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
          </select>
        </label>
        {field('Name', form.name, (v) => setForm({ ...form, name: v }), { autoFocus: true, maxLength: 120,
          placeholder: form.kind === 'property' ? 'e.g. Plot in G-13' : form.kind === 'cash' ? 'e.g. HBL salary account' : isDebt(form.kind) ? 'e.g. Car loan, Meezan' : 'e.g. Honda City' })}
        {hasBalance(form.kind) ? [OPENING, CLOSING].map((y) => field(
          isDebt(form.kind) ? `Owed on 30 June ${y} (Rs)` : `Value on 30 June ${y} (Rs)`, form.balances[y] ?? '',
          (v) => setForm({ ...form, balances: { ...form.balances, [y]: v } }), { inputMode: 'decimal', placeholder: "0 if you didn't have it" })) : (
          <>
            {field('What you paid (Rs)', form.cost, (v) => setForm({ ...form, cost: v }), { inputMode: 'decimal',
              placeholder: form.kind === 'property' ? 'With registry and stamp duty' : 'The cost, not today’s price' })}
            {field(form.kind === 'property' || form.kind === 'motor_vehicle' ? 'Date you bought it' : 'Date you got it (optional)', form.acquired_on,
              (v) => setForm({ ...form, acquired_on: v }), { type: 'date' })}
          </>
        )}
        {form.sold_on && (
          <>
            {field('Date you sold it', form.sold_on, (v) => setForm({ ...form, sold_on: v }), { type: 'date' })}
            {field('What you sold it for (Rs)', form.sale_price, (v) => setForm({ ...form, sale_price: v }), { inputMode: 'decimal' })}
          </>
        )}
      </div>
      {DETAILS[form.kind] && (
        <>
          <h3 className={styles.h3}>{isDebt(form.kind) ? 'About the loan' : 'Details IRIS asks for'} <span className={styles.muted}>(optional, but you won’t be asked again)</span></h3>
          <div className={styles.fields}>
            {[...DETAILS[form.kind], ...(form.sold_on ? SALE_DETAILS[form.kind] ?? [] : [])]
              .filter((d) => !d.when || d.when(form.details)).map((d) => {
              const set = (v: string) => setForm({ ...form, details: { ...form.details, [d.key]: v } });
              if (d.date) return field(d.label, form.details[d.key] ?? '', set, { type: 'date' });
              return d.options ? (
                <label key={d.key} className={styles.field}>{d.label}
                  <select value={form.details[d.key] ?? ''} onChange={(e) => set(e.target.value)}>
                    <option value="">Choose</option>
                    {d.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                </label>
              ) : field(d.label, form.details[d.key] ?? '', set, { placeholder: d.hint, inputMode: d.number ? 'decimal' : undefined });
            })}
          </div>
        </>
      )}
      {problems.length > 0 && <ul className={styles.problems} role="alert">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      <div className={styles.actions}>
        <button type="submit" className={styles.primary} disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
        <button type="button" className={styles.link} onClick={() => setForm(null)}>Cancel</button>
      </div>
    </form>
  );

  return (
    <main className={pg.page}>
      {confirmDialog}
      <header className={pg.head}>
        <div className={pg.headText}>
          <span className={pg.eyebrow}>Your records</span>
          <h1 className={pg.h1}>My assets</h1>
          <p className={pg.lede}>Add what you own and owe once. Sahara and Nisaab fill it into your return every year. When you buy
            something, add it with the date and price; when you sell it, press “I sold it” and give the sale details. Loans go here too.</p>
        </div>
      </header>

      {!form && (
        <div className={styles.actions}>
          {ADD_BUTTONS.map(([k, l], i) => (
            <button key={k} className={i === 0 ? styles.primary : styles.secondary} onClick={() => openForm(emptyForm(k))}>{l}</button>
          ))}
        </div>
      )}
      {form && !form.id && formView}
      {notice && <p className={styles.ok} role="status">{notice}</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}

      {assets === null && <p className={styles.sub}>Loading your assets…</p>}
      {assets && !assets.length && !error && !form && (
        <section className={styles.card}>
          <p>Nothing saved yet. Start with your car, your property and your bank accounts.</p>
        </section>
      )}

      {groups.map((g) => (
        <section key={g.title} className={styles.group}>
          <h2 className={styles.h2}>{g.title}</h2>
          <ul className={styles.list}>
            {g.items.map((a) => (form?.id === a.id ? <li key={a.id}>{formView}</li> : (
              <li key={a.id} className={styles.item}>
                <div className={styles.what}>
                  <strong>{a.name}</strong>
                  <span>{a.kind === 'cash' && a.details.cash_type ? (a.details.cash_type === 'in_hand' ? 'Cash in hand' : 'Bank account')
                    : kindLabel(a.kind).replace(/ \(.*/, '')}
                    {a.details.reg_no ? ` · ${a.details.reg_no}` : ''}{a.details.city ? ` · ${a.details.city}` : ''}
                    {a.acquired_on ? ` · since ${day(a.acquired_on)}` : ''}</span>
                  <span className={styles.muted}>{filingNote(a)}</span>
                </div>
                <div className={styles.value}>
                  {hasBalance(a.kind) ? (
                    <>
                      <span>{rs(a.balances[CLOSING])}</span>
                      <span className={styles.muted}>30 June {CLOSING} · was {rs(a.balances[OPENING])}</span>
                    </>
                  ) : (
                    <>
                      <span>{rs(a.cost)}</span>
                      <span className={styles.muted}>{a.sold_on ? `sold ${day(a.sold_on)} for ${rs(a.sale_price)}` : 'what you paid'}</span>
                    </>
                  )}
                </div>
                <div className={styles.tools}>
                  <button className={styles.link} onClick={() => openForm(toForm(a))}>Change</button>
                  {!hasBalance(a.kind) && (a.sold_on
                    ? <button className={styles.link} disabled={busy} onClick={() => change(() => markAssetAsSold(supabase, a.id, null, null), `${a.name} is no longer marked as sold.`)}>Undo sale</button>
                    : <button className={styles.link} onClick={() => { setForm(null); setProblems([]); setNotice(null); setSale({ id: a.id, date: '', price: '', details: {} }); }}>I sold it</button>)}
                  <button className={`${styles.link} ${styles.danger}`} disabled={busy} onClick={(e) => remove(a, e.currentTarget)}>Remove</button>
                </div>
                {sale?.id === a.id && (
                  <form className={styles.sale} onSubmit={(e) => submitSale(e, a)}>
                    {field('Date you sold it', sale.date, (v) => setSale({ ...sale, date: v }), { type: 'date', autoFocus: true })}
                    {field('What you sold it for (Rs)', sale.price, (v) => setSale({ ...sale, price: v }), { inputMode: 'decimal' })}
                    {(SALE_DETAILS[a.kind] ?? []).map((d) => {
                      const set = (v: string) => setSale({ ...sale, details: { ...sale.details, [d.key]: v } });
                      return d.options ? (
                        <label key={d.key} className={styles.field}>{d.label}
                          <select value={sale.details[d.key] ?? ''} onChange={(e) => set(e.target.value)}>
                            <option value="">Choose</option>
                            {d.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                          </select>
                          {d.hint && <span className={styles.muted}>{d.hint}</span>}
                        </label>
                      ) : field(d.label, sale.details[d.key] ?? '', set, { placeholder: d.hint, inputMode: 'decimal' });
                    })}
                    <div className={styles.actions}>
                      <button type="submit" className={styles.primary} disabled={busy}>Save the sale</button>
                      <button type="button" className={styles.link} onClick={() => setSale(null)}>Cancel</button>
                    </div>
                    {problems.length > 0 && <ul className={styles.problems} role="alert">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
                  </form>
                )}
              </li>
            )))}
          </ul>
        </section>
      ))}

      {assets !== null && <MyBills />}

      {list.length > 0 && <p className={styles.linkRow}><Link className={styles.linkBtn} href="/dashboard/chat">File my return with these</Link></p>}
    </main>
  );
}
