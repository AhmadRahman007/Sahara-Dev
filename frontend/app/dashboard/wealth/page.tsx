// FILE: frontend/app/dashboard/wealth/page.tsx | NISAAB: BALANCE MY WEALTH STATEMENT
// Add bank statements (CSV exports) and what you owned at the start and end of the tax year. Nisaab sorts every
// posting, matches transfers between your own accounts, and shows whether the wealth reconciliation balances,
// what is left unexplained, and what evidence would explain it. Nothing is stored: statements stay in this page.
'use client';

import { useRef, useState } from 'react';
import Link from 'next/link';
import { supabase } from '@/lib/supabaseClient';
import { ASSET_HEADS, buildHandover, joinRegisters, LIABILITY_HEADS, saveHandover } from '@/lib/sahara/nisaabHandover';
import {
  analyseWealth, CATEGORY_NAMES, csvHeaders, guessColumns, importCsv, INFLOWS, money, OUTFLOWS,
  type Analysis, type CsvMapping, type Decision, type OffStatement, type Snapshot, type Statement,
} from '@/lib/nisaab';
import styles from './wealth.module.css';

const DATE_FORMATS = [
  ['%d/%m/%Y', 'DD/MM/YYYY'], ['%d-%m-%Y', 'DD-MM-YYYY'], ['%Y-%m-%d', 'YYYY-MM-DD'],
  ['%d-%b-%Y', 'DD-Mon-YYYY (01-Jul-2026)'], ['%d %b %Y', 'DD Mon YYYY (01 Jul 2026)'], ['%m/%d/%Y', 'MM/DD/YYYY'],
];
// Tax year 2026 (1 July 2025 - 30 June 2026): the return IRIS is taking now, and the year Sahara files.
const TAX_YEAR = 2026;
const START = '1 July 2025', END = '30 June 2026';

const FIELDS = [['date', 'Date'], ['narration', 'Description'], ['debit', 'Debit (money out)'],
  ['credit', 'Credit (money in)'], ['balance', 'Balance (optional)']] as const;

type Rows = { name: string; head: string; value: string }[];
type Heads = { value: string; label: string }[];
const toMap = (rows: Rows) => Object.fromEntries(rows.filter((r) => r.name.trim() && r.value.trim()).map((r) => [r.name.trim(), Number(r.value) || 0]));
const snapshot = (cash: string, assets: Rows, liabilities: Rows): Snapshot => ({ cash: Number(cash) || 0, assets: toMap(assets), liabilities: toMap(liabilities) });

function Register({ title, rows, set, heads }: { title: string; rows: Rows; set: (r: Rows) => void; heads: Heads }) {
  return (
    <div className={styles.register}>
      <div className={styles.label}>{title}</div>
      {rows.map((r, i) => (
        <div key={i} className={styles.row}>
          <input placeholder="e.g. Car, Plot in G-13, Loan from bank" value={r.name}
            onChange={(e) => set(rows.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
          <select aria-label="Kind (for your wealth statement)" value={r.head}
            onChange={(e) => set(rows.map((x, j) => (j === i ? { ...x, head: e.target.value } : x)))}>
            {heads.map((h) => <option key={h.value} value={h.value}>{h.label}</option>)}
          </select>
          <input placeholder="Value (Rs)" inputMode="decimal" value={r.value}
            onChange={(e) => set(rows.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} />
          <button type="button" className={styles.link} onClick={() => set(rows.filter((_, j) => j !== i))}>Remove</button>
        </div>
      ))}
      <button type="button" className={styles.link} onClick={() => set([...rows, { name: '', head: heads[0].value, value: '' }])}>+ Add</button>
    </div>
  );
}

export default function WealthPage() {
  const file = useRef<HTMLInputElement>(null);
  const [statements, setStatements] = useState<Statement[]>([]);
  // the CSV being added
  const [csv, setCsv] = useState<{ name: string; text: string; headers: string[] } | null>(null);
  const [mapping, setMapping] = useState<CsvMapping>({ date_format: '%d/%m/%Y', order: 'oldest_first', columns: {} });
  const [alias, setAlias] = useState('');
  const [openBal, setOpenBal] = useState('');
  const [closeBal, setCloseBal] = useState('');
  // wealth outside the banks
  const [taxpayer, setTaxpayer] = useState<'salaried' | 'sole_proprietor'>('salaried');
  const [closingDate, setClosingDate] = useState('2026-06-30');
  const [openCash, setOpenCash] = useState('0');
  const [closeCash, setCloseCash] = useState('0');
  const [openAssets, setOpenAssets] = useState<Rows>([]);
  const [closeAssets, setCloseAssets] = useState<Rows>([]);
  const [openDebts, setOpenDebts] = useState<Rows>([]);
  const [closeDebts, setCloseDebts] = useState<Rows>([]);
  // results
  const [decisions, setDecisions] = useState<Record<string, Decision>>({});
  const [cashSpent, setCashSpent] = useState<OffStatement[]>([]);
  const [spendInput, setSpendInput] = useState<Record<string, string>>({});
  const [result, setResult] = useState<Analysis | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showLedger, setShowLedger] = useState(false);
  const [sent, setSent] = useState(false);

  async function pickCsv(f: File) {
    setError(null);
    const text = await f.text();
    const headers = csvHeaders(text);
    if (headers.length < 3) { setError("This doesn't look like a CSV with a header row."); return; }
    setCsv({ name: f.name, text, headers });
    setMapping((m) => ({ ...m, columns: guessColumns(headers) }));
    setAlias(f.name.replace(/\.[^.]+$/, '').slice(0, 30));
    if (file.current) file.current.value = '';
  }

  async function addStatement() {
    if (!csv) return;
    setError(null);
    const columns = Object.fromEntries(Object.entries(mapping.columns).filter(([, v]) => v));
    if (!columns.date || !columns.narration || !columns.debit || !columns.credit) {
      setError('Choose the Date, Description, Debit and Credit columns.'); return;
    }
    if (statements.some((s) => s.account_id === alias.trim())) { setError('Give each account a different name.'); return; }
    if (!columns.balance && (!openBal.trim() || !closeBal.trim())) {
      setError('This CSV has no Balance column, so enter the balance on ${START} and at the closing date.`'); return;
    }
    setBusy('Reading the statement…');
    try {
      const st = await importCsv(csv.text, { ...mapping, columns }, alias.trim(), openBal || '0', closeBal || '0');
      // With a Balance column, blank balances come from the statement itself: the balance before the first
      // posting, and the balance after the last one.
      const tx = st.transactions;
      const first = tx[0], last = tx[tx.length - 1];
      if (!openBal.trim() && first && first.balance != null) st.opening_balance = Math.round((first.balance - first.credit + first.debit) * 100) / 100;
      if (!closeBal.trim() && last && last.balance != null) st.closing_balance = last.balance;
      setStatements([...statements, st]);
      setCsv(null); setAlias(''); setOpenBal(''); setCloseBal(''); setResult(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not read this statement.');
    } finally { setBusy(null); }
  }

  async function run(next: Record<string, Decision> = decisions, spent: OffStatement[] = cashSpent) {
    setError(null);
    setBusy('Balancing your wealth statement…');
    try {
      setResult(await analyseWealth(statements, snapshot(openCash, openAssets, openDebts),
        snapshot(closeCash, closeAssets, closeDebts), closingDate, taxpayer, next, spent, TAX_YEAR));
      setSent(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Nisaab could not balance this.');
    } finally { setBusy(null); }
  }

  function decide(id: string, fingerprint: string, category: string) {
    const next = { ...decisions, [id]: { category, evidence_id: 'confirmed-in-nisaab', expected_posting: fingerprint } };
    setDecisions(next);
    run(next);
  }

  function recordCashSpent(txId: string) {
    const amount = Number(spendInput[txId]);
    const tx = result?.ledger.find((r) => r.transaction.id === txId)?.transaction;
    if (!tx || !(amount > 0)) return;
    if (amount > tx.debit) { setError("You can't have spent more than was withdrawn."); return; }
    const entry: OffStatement = { id: `cash-spent-${txId}`, date: tx.date, evidence_id: `cashbook-${txId}`, amount, kind: 'cash_expense' };
    const next = [...cashSpent.filter((e) => e.id !== entry.id), entry];
    setCashSpent(next);
    run(decisions, next);
  }

  const rec = result?.reconciliation;
  const balanced = rec && Math.abs(rec.gap) < 1;

  async function sendToSahara() {
    // Only a balanced statement goes, and only through this browser (no database): Sahara's board picks it up.
    if (!rec || !balanced) return;
    setError(null);
    try {
      const { data } = await supabase.auth.getUser();
      if (!data.user) throw new Error('You are signed out. Sign in again to send this to Sahara.');
      const handover = buildHandover({
        accounts: statements,
        cash: { opening: Number(openCash) || 0, closing: Number(closeCash) || 0 },
        assets: joinRegisters(openAssets, closeAssets),
        liabilities: joinRegisters(openDebts, closeDebts),
        reconciliation: rec,
      }, TAX_YEAR);
      saveHandover(data.user.id, handover);
      setSent(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not send this to Sahara.');
    }
  }

  return (
    <main className={styles.main}>
      <h1 className={styles.title}>Nisaab · Balance my wealth statement</h1>
      <p className={styles.sub}>
        Add your bank statements and what you owned at the start and end of the tax year ({START} – {END}).
        Nisaab sorts every posting, finds transfers between your own accounts, and checks that your wealth statement
        balances. Nothing is saved: your statements stay in this page.
      </p>

      {/* 1. statements */}
      <section className={styles.card}>
        <h2 className={styles.h2}>1. Bank statements</h2>
        {statements.length > 0 && (
          <table className={styles.table}><tbody>
            {statements.map((s) => (
              <tr key={s.account_id}>
                <td>{s.account_id}</td>
                <td>{s.transactions.length} postings · opening {money(s.opening_balance)} · closing {money(s.closing_balance)}</td>
                <td><button className={styles.link} onClick={() => { setStatements(statements.filter((x) => x !== s)); setResult(null); }}>Remove</button></td>
              </tr>
            ))}
          </tbody></table>
        )}
        {!csv && (
          <div className={styles.drop} role="button" tabIndex={0} onClick={() => file.current?.click()}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && file.current?.click()}>
            Add a bank statement (CSV export from your bank&apos;s app or website)
          </div>
        )}
        <input ref={file} type="file" hidden accept=".csv,text/csv" onChange={(e) => { const f = e.target.files?.[0]; if (f) pickCsv(f); }} />
        {csv && (
          <div className={styles.mapping}>
            <p className={styles.note}>{csv.name}: tell Nisaab which column is which.</p>
            {FIELDS.map(([key, label]) => (
              <label key={key} className={styles.field}>{label}
                <select value={mapping.columns[key] ?? ''} onChange={(e) => setMapping({ ...mapping, columns: { ...mapping.columns, [key]: e.target.value || undefined } })}>
                  <option value="">—</option>
                  {csv.headers.map((h) => <option key={h} value={h}>{h}</option>)}
                </select>
              </label>
            ))}
            <label className={styles.field}>Date format
              <select value={mapping.date_format} onChange={(e) => setMapping({ ...mapping, date_format: e.target.value })}>
                {DATE_FORMATS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </label>
            <label className={styles.field}>Order
              <select value={mapping.order} onChange={(e) => setMapping({ ...mapping, order: e.target.value as CsvMapping['order'] })}>
                <option value="oldest_first">Oldest first</option><option value="newest_first">Newest first</option>
              </select>
            </label>
            <label className={styles.field}>Account name
              <input value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="e.g. HBL salary account" />
            </label>
            <label className={styles.field}>Balance on {START}
              <input inputMode="decimal" value={openBal} onChange={(e) => setOpenBal(e.target.value)}
                placeholder={mapping.columns.balance ? 'Blank = taken from the statement' : 'Rs'} />
            </label>
            <label className={styles.field}>Balance at the closing date
              <input inputMode="decimal" value={closeBal} onChange={(e) => setCloseBal(e.target.value)}
                placeholder={mapping.columns.balance ? 'Blank = taken from the statement' : 'Rs'} />
            </label>
            <div className={styles.actions}>
              <button className={styles.primary} onClick={addStatement} disabled={!!busy}>Add statement</button>
              <button className={styles.link} onClick={() => setCsv(null)}>Cancel</button>
            </div>
          </div>
        )}
      </section>

      {/* 2. wealth outside the banks */}
      <section className={styles.card}>
        <h2 className={styles.h2}>2. What you owned and owed (outside these bank accounts)</h2>
        <div className={styles.inline}>
          <label className={styles.field}>I am
            <select value={taxpayer} onChange={(e) => setTaxpayer(e.target.value as typeof taxpayer)}>
              <option value="salaried">Salaried</option><option value="sole_proprietor">A small business owner</option>
            </select>
          </label>
          <label className={styles.field}>Closing date
            <input type="date" min="2025-07-01" max="2026-06-30" value={closingDate} onChange={(e) => setClosingDate(e.target.value)} />
          </label>
        </div>
        <div className={styles.columns}>
          <div>
            <h3 className={styles.h3}>On {START}</h3>
            <label className={styles.field}>Cash in hand<input inputMode="decimal" value={openCash} onChange={(e) => setOpenCash(e.target.value)} /></label>
            <Register title="Assets (plot, car, gold, shares… at cost)" rows={openAssets} set={setOpenAssets} heads={ASSET_HEADS} />
            <Register title="Loans and other debts" rows={openDebts} set={setOpenDebts} heads={LIABILITY_HEADS} />
          </div>
          <div>
            <h3 className={styles.h3}>On the closing date</h3>
            <label className={styles.field}>Cash in hand<input inputMode="decimal" value={closeCash} onChange={(e) => setCloseCash(e.target.value)} /></label>
            <Register title="Assets (plot, car, gold, shares… at cost)" rows={closeAssets} set={setCloseAssets} heads={ASSET_HEADS} />
            <Register title="Loans and other debts" rows={closeDebts} set={setCloseDebts} heads={LIABILITY_HEADS} />
          </div>
        </div>
        <button className={styles.primary} disabled={!statements.length || !!busy} onClick={() => run()}>Balance my wealth statement</button>
      </section>

      {busy && <p className={styles.status} aria-live="polite">{busy}</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}

      {result && rec && (
        <>
          {/* 3. the reconciliation */}
          <section className={styles.card}>
            <h2 className={styles.h2}>3. Your wealth reconciliation</h2>
            <div className={balanced ? styles.ok : styles.gap}>
              {balanced ? 'Balanced: your wealth statement reconciles.'
                : `Unexplained difference: ${money(rec.gap)}. FBR expects this to be zero.`}
            </div>
            <table className={styles.table}><tbody>
              <tr><td>Net wealth on {START}</td><td>{money(rec.opening)}</td></tr>
              {Object.entries(rec.inflows_by_category).map(([k, v]) => <tr key={k}><td>+ {CATEGORY_NAMES[k] ?? k}</td><td>{money(v)}</td></tr>)}
              {Object.entries(rec.outflows_by_category).map(([k, v]) => <tr key={k}><td>− {CATEGORY_NAMES[k] ?? k}</td><td>{money(v)}</td></tr>)}
              <tr className={styles.total}><td>Expected net wealth at closing</td><td>{money(rec.closing_expected)}</td></tr>
              <tr><td>Net wealth you declared at closing</td><td>{money(rec.closing_actual)}</td></tr>
            </tbody></table>
            {result.period.interim && <p className={styles.note}>Interim: the tax year isn&apos;t over, so these are figures to date.</p>}
            {balanced && !result.period.interim && (
              <div className={styles.actions}>
                <button className={styles.primary} onClick={sendToSahara}>Send to Sahara</button>
                {sent && <span className={styles.note}>Sent. <Link href="/dashboard/chat">Open Sahara →</Link> and press &ldquo;Use my balanced wealth statement from Nisaab&rdquo; in the Wealth statement section.</span>}
              </div>
            )}
          </section>

          {/* 4. postings to confirm */}
          {result.review_queue.posting_count > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>4. Confirm {result.review_queue.posting_count} posting{result.review_queue.posting_count === 1 ? '' : 's'}</h2>
              <p className={styles.note}>Nisaab wasn&apos;t sure about these. Choose what each one was; the reconciliation updates straight away.</p>
              {result.review_queue.groups.flatMap((g) => g.postings).map((p) => {
                const options = (p.review_options ?? []).map((o) => o.category).filter((c) => c !== 'own_transfer');
                const credit = result.ledger.find((r) => r.transaction.id === p.transaction_id)?.transaction.credit;
                const all = credit ? INFLOWS : OUTFLOWS;
                return (
                  <div key={p.transaction_id} className={styles.posting}>
                    <div><b>{p.narration}</b> <span className={styles.muted}>{p.date} · {credit ? 'in' : 'out'} {money(p.amount)}</span></div>
                    <div className={styles.muted}>{p.reason}</div>
                    <div className={styles.choices}>
                      {options.map((c) => <button key={c} className={styles.choice} onClick={() => decide(p.transaction_id, p.posting_fingerprint, c)}>{CATEGORY_NAMES[c] ?? c}</button>)}
                      <select defaultValue="" onChange={(e) => e.target.value && decide(p.transaction_id, p.posting_fingerprint, e.target.value)}>
                        <option value="">Something else…</option>
                        {all.map((c) => <option key={c} value={c}>{CATEGORY_NAMES[c]}</option>)}
                      </select>
                    </div>
                  </div>
                );
              })}
            </section>
          )}

          {/* 5. explaining the gap */}
          {!balanced && result.gap_explanations.alternatives.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>What could explain the difference</h2>
              <p className={styles.note}>Suggestions only. Nothing is changed until you add the evidence.</p>
              {result.gap_explanations.alternatives.map((a, i) => (
                <div key={i} className={styles.posting}>
                  <b>Option {i + 1}</b> <span className={styles.muted}>leaves {money(a.remaining_gap)} unexplained</span>
                  <ul className={styles.list}>{a.items.map((it, j) => <li key={j}>{it.evidence} <span className={styles.muted}>({money(it.effect)})</span></li>)}</ul>
                </div>
              ))}
            </section>
          )}

          {!balanced && result.gap_explanations.alternatives.length === 0 && result.gap_explanations.documentation.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>Where the difference may come from</h2>
              <p className={styles.note}>Check these. Add only what you can back up with receipts or your own records.</p>
              {result.gap_explanations.documentation.map((d, i) => {
                const tx = result.ledger.find((r) => r.transaction.id === d.transaction_id)?.transaction;
                return (
                  <div key={i} className={styles.posting}>
                    {tx && <div><b>{tx.narration}</b> <span className={styles.muted}>{tx.date} · {money(tx.debit || tx.credit)}</span></div>}
                    <div>{d.evidence}</div>
                    {d.kind === 'cash_spent' && tx && (
                      <div className={styles.choices}>
                        <input className={styles.amount} inputMode="decimal" placeholder="Rs spent in cash"
                          value={spendInput[tx.id] ?? ''} onChange={(e) => setSpendInput({ ...spendInput, [tx.id]: e.target.value })} />
                        <button className={styles.choice} onClick={() => recordCashSpent(tx.id)}>I spent this much of it</button>
                      </div>
                    )}
                  </div>
                );
              })}
            </section>
          )}

          {cashSpent.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>Cash spending you recorded</h2>
              <table className={styles.table}><tbody>
                {cashSpent.map((e) => (
                  <tr key={e.id}><td>{e.date} · from {result.ledger.find((r) => `cash-spent-${r.transaction.id}` === e.id)?.transaction.narration ?? 'a withdrawal'}</td>
                    <td>{money(e.amount)} <button className={styles.link} onClick={() => { const next = cashSpent.filter((x) => x !== e); setCashSpent(next); run(decisions, next); }}>Remove</button></td></tr>
                ))}
              </tbody></table>
              <p className={styles.note}>Keep the receipts or a cashbook for these amounts: FBR can ask for them.</p>
            </section>
          )}

          {/* 6. risk and tax already paid */}
          <section className={styles.card}>
            <h2 className={styles.h2}>Before you file</h2>
            <p>Review level: <b className={result.risk.level === 'high' ? styles.warn : undefined}>{result.risk.level ?? 'low'}</b></p>
            {result.risk.findings.length > 0 && <ul className={styles.list}>{result.risk.findings.map((f, i) => <li key={i}><span className={styles.muted}>[{f.severity}]</span> {f.reason}</li>)}</ul>}
            {result.withholding.deductions.length > 0 && (
              <>
                <p>Tax already deducted that you can claim: <b>{money(result.withholding.claimable)}</b></p>
                <ul className={styles.list}>{result.withholding.deductions.map((d, i) => <li key={i}>s.{d.section} {d.kind}: {money(d.amount)} ({d.treatment})</li>)}</ul>
              </>
            )}
          </section>

          <section className={styles.card}>
            <button className={styles.link} onClick={() => setShowLedger(!showLedger)}>{showLedger ? 'Hide' : 'Show'} all {result.ledger.length} postings</button>
            {showLedger && (
              <table className={styles.table}><tbody>
                {result.ledger.map((r) => (
                  <tr key={r.transaction.id}>
                    <td>{r.transaction.date}</td>
                    <td>{r.transaction.narration}</td>
                    <td>{r.transaction.credit ? '+' : '−'}{money(r.transaction.credit || r.transaction.debit)}</td>
                    <td>{CATEGORY_NAMES[r.category] ?? r.category}{r.review_required ? ' (to confirm)' : ''}<div className={styles.muted}>{r.source === 'ai' ? 'AI' : r.source === 'user' ? 'You' : 'Rule'}</div></td>
                  </tr>
                ))}
              </tbody></table>
            )}
          </section>
        </>
      )}
    </main>
  );
}
