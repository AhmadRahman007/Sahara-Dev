// FILE: frontend/app/dashboard/wealth/page.tsx | NISAAB: BALANCE MY WEALTH STATEMENT
// Add bank statements (CSV exports) and what you owned at the start and end of the tax year. Nisaab sorts every
// posting, matches transfers between your own accounts, and shows whether the wealth reconciliation balances,
// what is left unexplained, and what evidence would explain it. Nothing is stored: statements stay in this page.
'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { supabase } from '@/lib/supabaseClient';
import { ASSET_HEADS, buildHandover, joinRegisters, LIABILITY_HEADS, saveHandover } from '@/lib/sahara/nisaabHandover';
import { parseStatement, pdfTextItems } from '@/lib/statementPdf';
import { nisaabStatus,
  analyseWealth, CATEGORY_NAMES, csvHeaders, guessColumns, importCsv, INFLOWS, money, OUTFLOWS,
  type Analysis, type CsvMapping, type Decision, type OffStatement, type Snapshot, type Statement,
} from '@/lib/nisaab';
import styles from './wealth.module.css';

const DATE_FORMATS = [
  ['%d/%m/%Y', 'DD/MM/YYYY'], ['%d-%m-%Y', 'DD-MM-YYYY'], ['%Y-%m-%d', 'YYYY-MM-DD'],
  ['%d-%b-%Y', 'DD-Mon-YYYY (01-Jul-2026)'], ['%d %b %Y', 'DD Mon YYYY (01 Jul 2026)'], ['%m/%d/%Y', 'MM/DD/YYYY'],
];
// Tax year 2026 (1 July 2025 - 30 June 2026) is the return IRIS is taking now and the year Sahara files, so it is the
// default and the only year that can be sent to Sahara. Tax year 2027 (the current year) can be balanced to date.
const SAHARA_YEAR = 2026;
const OWN_CASH = '__own_cash';
const TAX_KINDS: Record<string, string> = {
  salary: 'salary', phone: 'phone and internet', vehicle_registration: 'vehicle registration', vehicle_token: 'vehicle token tax',
  cash_withdrawal: 'cash withdrawal', electricity: 'electricity bill', bank_profit: 'bank profit', dividend: 'dividend',
  property_sale: 'property sale', unspecified: 'tax (section not shown)',
};
const TREATMENTS: Record<string, string> = {
  adjustable: 'Adjustable: counts against your tax', final: 'Final: the tax on that income is settled',
  minimum: 'Minimum tax', conditional: 'Final or adjustable depending on the amount (Sahara works it out)',
  partly_adjustable: 'Partly adjustable', unknown: 'Needs the certificate to know',
};
// "Depends" means something different for each kind of tax: say what it depends on
const CONDITIONAL_BY_KIND: Record<string, string> = {
  property_sale: 'Adjustable, or minimum tax if the property was bought and sold in the same year (Sahara works it out)',
  vehicle_registration: 'Adjustable: counts against your tax', vehicle_token: 'Adjustable: counts against your tax',
  electricity: 'Minimum or adjustable depending on your bills and filer status (Sahara works it out)',
  cash_withdrawal: 'Adjustable for non-filers; filers are not charged (Sahara works it out)',
};
const treatmentText = (kind: string, treatment: string) =>
  (treatment === 'conditional' && CONDITIONAL_BY_KIND[kind]) || TREATMENTS[treatment] || treatment;
const yearDates = (y: number) => ({ start: `1 July ${y - 1}`, end: `30 June ${y}`, first: `${y - 1}-07-01`, last: `${y}-06-30` });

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
  // What was sold, and its cost (by posting ID): the gain or loss is the sale money minus this cost.
  const [saleCosts, setSaleCosts] = useState<Record<string, { asset: string; cost: number }>>({});
  const [otherCost, setOtherCost] = useState<Record<string, string>>({});
  // Cash deposits that were the user's own cash (not income)
  const [ownCash, setOwnCash] = useState<string[]>([]);
  // The AI's answers for these statements: asked once, reused on every re-run while the user decides
  const aiCache = useRef<Record<string, unknown> | null>(null);
  // Only the latest run's answer is shown: an older one arriving late must not overwrite it
  const runSeq = useRef(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [service, setService] = useState<{ running: boolean; ai: boolean } | null>(null);
  useEffect(() => { nisaabStatus().then(setService); }, []);
  const [showLedger, setShowLedger] = useState(false);
  const [sent, setSent] = useState(false);
  const [year, setYear] = useState(SAHARA_YEAR);
  const { start: START, end: END, first: FIRST, last: LAST } = yearDates(year);
  // New statements or another tax year: the AI is asked again on the next run
  useEffect(() => { aiCache.current = null; }, [statements, year]);
  // a PDF statement read in this browser, waiting for its account name
  const [pdf, setPdf] = useState<{ name: string; file: File } | null>(null);

  function pickFile(f: File) {
    if (f.type === 'application/pdf' || /\.pdf$/i.test(f.name)) {
      setError(null);
      setCsv(null);
      setPdf({ name: f.name, file: f });
      setAlias(f.name.replace(/\.[^.]+$/, '').slice(0, 30));
      if (file.current) file.current.value = '';
      return;
    }
    pickCsv(f);
  }

  async function addPdf() {
    if (!pdf) return;
    setError(null);
    const name = alias.trim();
    if (!name) { setError('Give this account a name.'); return; }
    if (statements.some((s) => s.account_id === name)) { setError('Give each account a different name.'); return; }
    setBusy('Reading the statement…');
    try {
      const r = parseStatement(await pdfTextItems(pdf.file), name);
      if (r.problems.length) {
        setError(`This statement couldn't be read reliably, so it wasn't added. ${r.problems.slice(0, 3).join(' ')}${r.problems.length > 3 ? ` (and ${r.problems.length - 3} more)` : ''} You can add the CSV export instead.`);
        return;
      }
      const opening = openBal.trim() ? Number(openBal.replace(/,/g, '')) : r.opening_balance;
      if (opening === null || Number.isNaN(opening)) { setError(`Enter the balance on ${START}: the statement doesn't show it.`); return; }
      const closing = closeBal.trim() ? Number(closeBal.replace(/,/g, '')) : r.closing_balance ?? opening;
      const outside = r.transactions.filter((t) => t.date < FIRST || t.date > LAST).length;
      if (outside) { setError(`${outside} of ${r.transactions.length} postings are outside tax year ${year} (${START} – ${END}). Choose the tax year the statement belongs to, or a statement for this year.`); return; }
      setStatements([...statements, { account_id: name, opening_balance: opening, closing_balance: closing, transactions: r.transactions }]);
      setPdf(null); setAlias(''); setOpenBal(''); setCloseBal(''); setResult(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not read this PDF.');
    } finally { setBusy(null); }
  }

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
      setError(`This CSV has no Balance column, so enter the balance on ${START} and at the closing date.`); return;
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

  async function run(next: Record<string, Decision> = decisions, spent: OffStatement[] = cashSpent,
    costs: Record<string, { asset: string; cost: number }> = saleCosts, own: string[] = ownCash) {
    const seq = ++runSeq.current;
    setError(null);
    setBusy(aiCache.current ? 'Updating…' : 'Balancing your wealth statement… (the first time, SAHARA\'s AI looks at the postings the rules could not sort)');
    try {
      const amounts = Object.fromEntries(statements.flatMap((s) => s.transactions)
        .filter((t) => own.includes(t.id)).map((t) => [t.id, t.credit]));
      const r = await analyseWealth(statements, snapshot(openCash, openAssets, openDebts),
        snapshot(closeCash, closeAssets, closeDebts), closingDate, taxpayer, next, spent, year,
        { saleCosts: Object.fromEntries(Object.entries(costs).map(([id, c]) => [id, c.cost])), ownCash: own,
          ownCashAmounts: amounts, ai: aiCache.current });
      if (seq !== runSeq.current) return;                 // a newer click is on its way: drop this answer
      if (aiCache.current === null) aiCache.current = r.ai_suggestions ?? {};
      setResult(r);
      setSent(false);
    } catch (e) {
      if (seq !== runSeq.current) return;
      setError(e instanceof Error ? e.message : 'Nisaab could not balance this.');
    } finally { if (seq === runSeq.current) setBusy(null); }
  }

  function decide(id: string, fingerprint: string, category: string) {
    // "My own cash put in the bank": still money in, but a move from the pocket to the bank, not income
    const own = category === OWN_CASH;
    const nextOwn = own ? [...ownCash.filter((x) => x !== id), id] : ownCash.filter((x) => x !== id);
    const next = { ...decisions, [id]: { category: own ? 'other_in' : category, evidence_id: own ? `own-cash-${id}` : 'confirmed-in-nisaab', expected_posting: fingerprint } };
    const costs = category === 'asset_sale_proceeds' ? saleCosts : Object.fromEntries(Object.entries(saleCosts).filter(([k]) => k !== id));
    setDecisions(next);
    setOwnCash(nextOwn);
    setSaleCosts(costs);
    run(next, cashSpent, costs, nextOwn);
  }

  function setSold(id: string, asset: string, cost: number) {
    const costs = { ...saleCosts, [id]: { asset, cost } };
    setSaleCosts(costs);
    run(decisions, cashSpent, costs);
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

  // Suggested answers for a posting to confirm: the model's two, without those that cannot fit (a salaried person
  // has no business receipts; "Salary" only for a narration that says so), and for a large credit with no
  // purpose the usual big ones first: a sale, a loan, a gift (a plot sale's cheque was offered "Salary").
  function choicesFor(p: { narration: string; amount: number; review_options?: { category: string }[] }, credit: boolean) {
    let c = (p.review_options ?? []).map((o) => o.category).filter((x) => x !== 'own_transfer');
    if (taxpayer === 'salaried') c = c.filter((x) => x !== 'business_receipt');
    if (!/\b(SAL|SALARY|PAYROLL|PAY ROLL|WAGES)\b/i.test(p.narration)) c = c.filter((x) => x !== 'salary');
    if (credit && p.amount >= 100000) c = ['asset_sale_proceeds', 'loan_received', 'gift_received', ...c];
    return [...new Set(c)].slice(0, 4);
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
      }, year);
      saveHandover(data.user.id, handover);
      setSent(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not send this to Sahara.');
    }
  }

  // Balanced: send it to Sahara straight away (decided 2026-12-02: Nisaab hands the balanced statement to Sahara).
  // Any change that re-runs the analysis clears `sent`, so a new balanced result is sent again.
  const autoSend = useRef<Analysis | null>(null);
  useEffect(() => {
    if (!result || !balanced || result.period.interim || year !== SAHARA_YEAR || autoSend.current === result) return;
    autoSend.current = result;
    sendToSahara();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result, balanced, year]);

  return (
    <main className={styles.main}>
      <h1 className={styles.title}>Nisaab · Balance my wealth statement</h1>
      <p className={styles.sub}>
        Add your bank statements and what you owned at the start and end of the tax year ({START} – {END}).
        Nisaab sorts every posting, finds transfers between your own accounts, and checks that your wealth statement
        balances. Nothing is saved: your statements stay in this page.
      </p>
      {service && (
        <p className={service.running ? styles.note : styles.error}>
          {!service.running && "Nisaab's service isn't running. Start it with: cd services/nisaab, then uvicorn app:app --port 8003"}
          {service.running && service.ai && 'AI suggestions: on. Postings the rules cannot sort are suggested by SAHARA’s own reader on Modal (narration and amount only); you confirm each one.'}
          {service.running && !service.ai && 'AI suggestions: off. Add SAHARA_READER_URL and SAHARA_READER_TOKEN to frontend/.env.local and restart Nisaab’s service to switch them on.'}
        </p>
      )}


      <div className={styles.inline}>
        <label className={styles.field}>Tax year
          <select value={year} disabled={statements.length > 0}
            onChange={(e) => { const y = Number(e.target.value); setYear(y); setClosingDate(yearDates(y).last); setResult(null); }}>
            <option value={2026}>2026 (1 July 2025 – 30 June 2026): the return Sahara files</option>
            <option value={2027}>2027 (1 July 2026 – 30 June 2027): this year, to date</option>
          </select>
        </label>
        {statements.length > 0 && <span className={styles.note}>Remove the statements to change the year.</span>}
      </div>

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
        {!csv && !pdf && (
          <div className={styles.drop} role="button" tabIndex={0} onClick={() => file.current?.click()}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && file.current?.click()}>
            Add a bank statement: the PDF from your bank or wallet app, or a CSV export
          </div>
        )}
        <input ref={file} type="file" hidden accept=".csv,text/csv,application/pdf,.pdf" onChange={(e) => { const f = e.target.files?.[0]; if (f) pickFile(f); }} />
        {pdf && (
          <div className={styles.mapping}>
            <p className={styles.note}>{pdf.name}: read here in your browser, row by row; every balance is checked against the one before.</p>
            <label className={styles.field}>Account name
              <input value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="e.g. NayaPay wallet" />
            </label>
            <label className={styles.field}>Balance on {START}
              <input inputMode="decimal" value={openBal} onChange={(e) => setOpenBal(e.target.value)} placeholder="Blank = worked out from the statement" />
            </label>
            <label className={styles.field}>Balance at the closing date
              <input inputMode="decimal" value={closeBal} onChange={(e) => setCloseBal(e.target.value)} placeholder="Blank = the last balance on the statement" />
            </label>
            <div className={styles.actions}>
              <button className={styles.primary} onClick={addPdf} disabled={!!busy}>Add statement</button>
              <button className={styles.link} onClick={() => setPdf(null)}>Cancel</button>
            </div>
          </div>
        )}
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
            <input type="date" min={FIRST} max={LAST} value={closingDate} onChange={(e) => setClosingDate(e.target.value)} />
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
            {balanced && !result.period.interim && year === SAHARA_YEAR && (
              <div className={styles.actions}>
                {sent
                  ? <span className={styles.note}>Sent to Sahara. <Link href="/dashboard/chat">Open Sahara →</Link> Your wealth statement section fills in from it (anything you typed there stays).</span>
                  : <button className={styles.primary} onClick={sendToSahara}>Send to Sahara</button>}
              </div>
            )}
          </section>

          {/* 4. postings to confirm */}
          {result.review_queue.posting_count > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>4. Confirm {result.review_queue.posting_count} posting{result.review_queue.posting_count === 1 ? '' : 's'}</h2>
              <p className={styles.note}>Nisaab wasn&apos;t sure about these. Choose what each one was; the reconciliation updates straight away.</p>
              {result.review_queue.groups.flatMap((g) => g.postings).map((p) => {
                const credit = result.ledger.find((r) => r.transaction.id === p.transaction_id)?.transaction.credit;
                const options = choicesFor(p, !!credit);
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
                        {!!credit && <option value={OWN_CASH}>My own cash put in the bank (not income)</option>}
                      </select>
                      {!!credit && /\bCASH\b/i.test(p.narration) && (
                        <button className={styles.choice} onClick={() => decide(p.transaction_id, p.posting_fingerprint, OWN_CASH)}>My own cash put in the bank</button>
                      )}
                    </div>
                  </div>
                );
              })}
            </section>
          )}

          {/* 4b. what was sold: its cost, so the gain or loss is right (without it Nisaab counts the gain as zero) */}
          {result.ledger.some((r) => r.category === 'asset_sale_proceeds') && (
            <section className={styles.card}>
              <h2 className={styles.h2}>Things you sold</h2>
              <p className={styles.note}>For each sale, choose what was sold. Its cost (from what you owned on {START}) is taken
                off the sale money: the rest is your gain (or loss).</p>
              {result.ledger.filter((r) => r.category === 'asset_sale_proceeds').map((r) => {
                const id = r.transaction.id;
                const chosen = saleCosts[id];
                const sold = openAssets.filter((a) => a.name.trim() && a.value.trim());
                return (
                  <div key={id} className={styles.posting}>
                    <div><b>{r.transaction.narration}</b> <span className={styles.muted}>{r.transaction.date} · in {money(r.transaction.credit)}</span></div>
                    <div className={styles.sold}>
                      <select value={chosen ? (sold.some((a) => a.name.trim() === chosen.asset) ? chosen.asset : '__other') : ''}
                        onChange={(e) => {
                          const v = e.target.value;
                          const a = sold.find((x) => x.name.trim() === v);
                          if (a) setSold(id, a.name.trim(), Number(a.value) || 0);
                          else if (v === '__other') setOtherCost({ ...otherCost, [id]: otherCost[id] ?? '' });
                        }}>
                        <option value="" disabled>What did you sell?</option>
                        {sold.map((a) => <option key={a.name} value={a.name.trim()}>{a.name} (cost {money(Number(a.value) || 0)})</option>)}
                        <option value="__other">Something not in the list</option>
                      </select>
                      {(otherCost[id] !== undefined || (chosen && !sold.some((a) => a.name.trim() === chosen.asset))) && (
                        <>
                          <input className={styles.amount} inputMode="decimal" placeholder="What it cost you (Rs)"
                            value={otherCost[id] ?? String(chosen?.cost ?? '')} onChange={(e) => setOtherCost({ ...otherCost, [id]: e.target.value })} />
                          <button className={styles.choice} onClick={() => { const c = Number(otherCost[id]); if (c >= 0) setSold(id, 'other', c); }}>Use this cost</button>
                        </>
                      )}
                      {chosen && <span className={styles.muted}>{(r.transaction.credit - chosen.cost) >= 0 ? 'Gain' : 'Loss'} {money(Math.abs(r.transaction.credit - chosen.cost))}</span>}
                    </div>
                    {!chosen && <div className={styles.warn}>Until you choose, Nisaab counts no gain or loss on this sale.</div>}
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
                <p>Tax taken from you that Nisaab found in your statements (by section of the law):</p>
                <table className={styles.table}><tbody>
                  {Object.entries(result.withholding.deductions.reduce((acc, d) => {
                    const k = d.section ? `s.${d.section}` : 'Section not shown';
                    const g = acc[k] ?? (acc[k] = { amount: 0, count: 0, kind: d.kind, treatment: d.treatment });
                    g.amount += d.amount; g.count += 1;
                    return acc;
                  }, {} as Record<string, { amount: number; count: number; kind: string; treatment: string }>)).map(([k, g]) => (
                    <tr key={k}><td>{k} · {TAX_KINDS[g.kind] ?? g.kind.replace(/_/g, ' ')}{g.count > 1 ? ` (${g.count} postings)` : ''}
                      <div className={styles.muted}>{treatmentText(g.kind, g.treatment)}</div></td><td>{money(g.amount)}</td></tr>
                  ))}
                </tbody></table>
                <p className={styles.note}>Confirmed as claimable from documents: <b>{money(result.withholding.claimable)}</b>. Sahara uses
                  your tax certificates for the return; these bank postings help check them.</p>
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
