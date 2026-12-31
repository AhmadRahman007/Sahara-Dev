// FILE: frontend/app/dashboard/wealth/page.tsx | NISAAB: BALANCE MY WEALTH STATEMENT
// Add bank statements (CSV exports) and what you owned at the start and end of the tax year. Nisaab sorts every
// posting, matches transfers between your own accounts, and shows whether the wealth reconciliation balances,
// what is left unexplained, and what evidence would explain it. Nothing is stored: statements stay in this page.
'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { supabase } from '@/lib/supabaseClient';
import { buildHandover, joinRegisters, saveHandover } from '@/lib/sahara/nisaabHandover';
import { cashInHandForNisaab, kindLabel, listBills, listSavedAssets, savedAssetsForNisaab, soldAssetForSale, billDigits, type SavedAsset } from '@/lib/sahara/savedAssets';
import { parseStatement, pdfTextItems } from '@/lib/statementPdf';
import { nisaabStatus,
  analyseWealth, CATEGORY_NAMES, csvHeaders, guessColumns, importCsv, INFLOWS, money, OUTFLOWS,
  type Analysis, type CsvMapping, type Decision, type OffStatement, type Snapshot, type Statement,
} from '@/lib/nisaab';
import { balanceHints, bestGuess, groupQuestions, headline, spreadCash, type Hint, type QuestionGroup } from '@/lib/nisaabHints';
import { autoAnswer, BILL_HEADS, billAccounts, loadRemembered, ownTransferPairs, remember, rememberKey, SMALL_PAYMENT, type AutoAnswer } from '@/lib/nisaabAuto';
import { Upload } from 'lucide-react';
import { CountUp, page as pg } from '@/components/ui';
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
const toMap = (rows: Rows) => Object.fromEntries(rows.filter((r) => r.name.trim() && r.value.trim()).map((r) => [r.name.trim(), Number(r.value) || 0]));
const snapshot = (cash: string, assets: Rows, liabilities: Rows): Snapshot => ({ cash: Number(cash) || 0, assets: toMap(assets), liabilities: toMap(liabilities) });

/** What My assets holds on one date, read-only: Nisaab no longer takes these by hand (they are kept in My assets). */
function Holdings({ title, rows }: { title: string; rows: Rows }) {
  const shown = rows.filter((r) => r.name.trim() && r.value.trim());
  return (
    <div className={styles.register}>
      <div className={styles.label}>{title}</div>
      {shown.length ? (
        <ul className={styles.holdings}>
          {shown.map((r) => <li key={r.name}><span>{r.name} <span className={styles.muted}>({kindLabel(r.head).replace(/ \(.*/, '')})</span></span>
            <span>Rs {Math.round(Number(r.value) || 0).toLocaleString('en-PK')}</span></li>)}
        </ul>
      ) : <p className={styles.muted}>None</p>}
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
  // Real statements say who the money went to, not what it was for: answer what can be answered without asking
  // (lib/nisaabAuto.ts: remembered people, matches with My assets, bill payments, small amounts) and list it all.
  const [uid, setUid] = useState<string | null>(null);
  useEffect(() => { supabase.auth.getUser().then(({ data }) => setUid(data.user?.id ?? null)); }, []);
  const [autoDone, setAutoDone] = useState<{ group: QuestionGroup; answer: AutoAnswer }[]>([]);
  const autoTried = useRef(new Set<string>());
  // bills with no company name, by consumer number -> expense head (guessed, then the user's choice); card fuel
  const [billHeads, setBillHeads] = useState<Record<string, string>>({});
  const [myBills, setMyBills] = useState<SavedAsset[]>([]); // My bills: reference number -> kind of bill
  const [fuel, setFuel] = useState('');
  const [ownPairsOff, setOwnPairsOff] = useState(false); // the user said those transfers are not between their accounts
  const [cashSpent, setCashSpent] = useState<OffStatement[]>([]);
  const [spendInput, setSpendInput] = useState<Record<string, string>>({});
  const [cashInput, setCashInput] = useState('');
  const [result, setResult] = useState<Analysis | null>(null);
  // What was sold, and its cost (by posting ID): the gain or loss is the sale money minus this cost.
  const [saleCosts, setSaleCosts] = useState<Record<string, { asset: string; cost: number }>>({});
  const [otherCost, setOtherCost] = useState<Record<string, string>>({});
  // Cash deposits that were the user's own cash (not income)
  const [ownCash, setOwnCash] = useState<string[]>([]);
  const [assetNote, setAssetNote] = useState<string | null>(null);
  // The AI's answers for these statements: asked once, reused on every re-run while the user decides
  const aiCache = useRef<Record<string, unknown> | null>(null);
  // Only the latest run's answer is shown: an older one arriving late must not overwrite it
  const runSeq = useRef(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [service, setService] = useState<{ running: boolean; ai: boolean } | null>(null);
  useEffect(() => { nisaabStatus().then(setService); }, []);
  // The user's own name, as on the CNIC and as signed up: a transfer to or from it is suggested as their own account
  const [holderNames, setHolderNames] = useState<string[]>([]);
  // The name as the banks print it (it may differ from the CNIC: "Ahmad" / "Ahmed"); starts as the profile name
  const [statementName, setStatementName] = useState('');
  useEffect(() => {
    (async () => {
      const { data: { user } } = await supabase.auth.getUser();
      if (!user) return;
      const { data } = await supabase.from('profiles').select('full_name_on_cnic, first_name, last_name')
        .eq('id', user.id).maybeSingle();
      const m = user.user_metadata ?? {};
      const names = [data?.full_name_on_cnic ?? m.full_name_on_cnic,
        [data?.first_name ?? m.first_name, data?.last_name ?? m.last_name].filter(Boolean).join(' ')];
      const found = [...new Set(names.filter((n): n is string => typeof n === 'string' && n.trim().split(/\s+/).length >= 2))];
      setHolderNames(found);
      setStatementName((v) => v || found[0] || '');
    })().catch(() => setHolderNames([]));
  }, []);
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

  async function balanceWealthStatement(next: Record<string, Decision> = decisions, spent: OffStatement[] = cashSpent,
    costs: Record<string, { asset: string; cost: number }> = saleCosts, own: string[] = ownCash) {
    const seq = ++runSeq.current;
    setError(null);
    setBusy(aiCache.current ? 'Updating…' : 'Balancing your wealth statement… (the first time, SAHARA\'s AI looks at the postings the rules could not sort)');
    try {
      const amounts = Object.fromEntries(statements.flatMap((s) => s.transactions)
        .filter((t) => own.includes(t.id)).map((t) => [t.id, t.credit]));
      // transfers between the user's own accounts that carry no name: the same amount out of one statement and into
      // another, every month (lib/nisaabAuto.ts); a posting the user answered themselves is left out
      const pairs = ownPairsOff ? [] : ownTransferPairs(statements).filter((x) => !next[x.debit_id] && !next[x.credit_id]);
      const r = await analyseWealth(statements, snapshot(openCash, openAssets, openDebts),
        snapshot(closeCash, closeAssets, closeDebts), closingDate, taxpayer, next, spent, year,
        { saleCosts: Object.fromEntries(Object.entries(costs).map(([id, c]) => [id, c.cost])), ownCash: own,
          ownCashAmounts: amounts, ai: aiCache.current, confirmedTransfers: pairs,
          holderNames: [...new Set([statementName.trim(), ...holderNames].filter((n) => n.split(/\s+/).length >= 2))] });
      if (seq !== runSeq.current) return;                 // a newer click is on its way: drop this answer
      // Keep the AI's answers only if it gave some: an empty answer (Modal still starting, or unreachable) is asked
      // again on the next click instead of being kept for good
      if (aiCache.current === null && r.ai_suggestions && Object.keys(r.ai_suggestions).length) aiCache.current = r.ai_suggestions;
      setResult(r);
      setSent(false);
    } catch (e) {
      if (seq !== runSeq.current) return;
      setError(e instanceof Error ? e.message : 'Nisaab could not balance this.');
    } finally { if (seq === runSeq.current) setBusy(null); }
  }

  // One answer for a whole group ("12 payments to Bilal Ahmed"): every posting in it gets the same category.
  // Several groups at once for "Accept all suggestions": one run of the analysis, not one per question.
  function decideGroups(answers: [QuestionGroup, string][], auto = false) {
    // What the user answers for a person or shop is kept (in this browser), so the next statement does not ask again
    if (!auto && uid) remember(uid, answers.filter(([g, c]) => c !== OWN_CASH && rememberKey(g))
      .map(([g, c]) => [rememberKey(g)!, c] as [string, string]));
    if (!auto) setAutoDone((done) => done.filter((d) => !answers.some(([g]) => g.key === d.group.key)));
    const next = { ...decisions };
    let nextOwn = ownCash;
    for (const [g, category] of answers) {
      const own = category === OWN_CASH;
      for (const p of g.postings) {
        next[p.transaction_id] = { category: own ? 'other_in' : category, evidence_id: own ? `own-cash-${p.transaction_id}` : 'confirmed-in-nisaab',
          expected_posting: p.posting_fingerprint };
        nextOwn = own ? [...nextOwn.filter((x) => x !== p.transaction_id), p.transaction_id] : nextOwn.filter((x) => x !== p.transaction_id);
      }
    }
    setDecisions(next);
    setOwnCash(nextOwn);
    balanceWealthStatement(next, cashSpent, saleCosts, nextOwn);
  }
  const decideGroup = (g: QuestionGroup, category: string) => decideGroups([[g, category]]);


  // "How to balance" fixes that change what the user entered in section 2: applied, then the analysis runs again
  const rerunAfterEdit = useRef(false);
  useEffect(() => {
    if (!rerunAfterEdit.current) return;
    rerunAfterEdit.current = false;
    balanceWealthStatement();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openAssets, closeAssets, openDebts, closeDebts, ownPairsOff]);

  function applyHint(h: Hint) {
    if (h.kind === 'debt_is_asset') {
      const moved = (rows: Rows) => rows.filter((r) => r.name.trim() === h.name).map((r) => ({ ...r, head: 'investment' }));
      rerunAfterEdit.current = true;
      setCloseAssets([...closeAssets, ...moved(closeDebts)]);
      setCloseDebts(closeDebts.filter((r) => r.name.trim() !== h.name));
      if (openDebts.some((r) => r.name.trim() === h.name)) {
        setOpenAssets([...openAssets, ...moved(openDebts)]);
        setOpenDebts(openDebts.filter((r) => r.name.trim() !== h.name));
      }
    } else if (h.kind === 'same_asset') {
      rerunAfterEdit.current = true;
      setOpenAssets(openAssets.map((r) => (r.name.trim() === h.from ? { ...r, name: h.to } : r)));
    } else if (h.kind === 'cash_spent') {
      const amount = Number((cashInput || String(h.amount)).replace(/,/g, ''));
      if (!(amount > 0)) return;
      const { parts, left } = spreadCash(amount, h.withdrawals);
      // Spending beyond the withdrawals came from the cash at home, up to how much that fell (live test, 20 Dec 2026:
      // 480,000 withdrawn, cash at home 100,000 -> 60,000, so 520,000 spent)
      const amt = (v: string) => Number(String(v).replace(/,/g, '')) || 0;
      const fromHand = Math.max(0, amt(openCash) - amt(closeCash));
      if (left > fromHand + 0.5) { setError(`That is more than the cash withdrawn and the cash you had at home: Rs ${(left - fromHand).toLocaleString('en-US')} left over.`); return; }
      const next = [...cashSpent.filter((e) => !parts.some((p) => e.id === `cash-spent-${p.id}`) && e.id !== 'cash-spent-from-hand'),
        ...parts.map((p): OffStatement => ({ id: `cash-spent-${p.id}`, date: p.date, evidence_id: `cashbook-${p.id}`, amount: p.amount, kind: 'cash_expense' })),
        ...(left > 0 ? [{ id: 'cash-spent-from-hand', date: closingDate, evidence_id: 'cashbook-cash-in-hand', amount: left, kind: 'cash_expense' } as OffStatement] : [])];
      setCashSpent(next);
      setCashInput('');
      balanceWealthStatement(decisions, next);
    } else if (h.kind === 'question_closes_gap') {
      document.getElementById(`q-${h.key}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  // What the user owned and owed outside the bank accounts comes from My assets only (entered once there): it is
  // read when the page opens and whenever the tax year changes. Bank accounts come from the statements.
  const [saved, setSaved] = useState<SavedAsset[] | null>(null);
  useEffect(() => {
    listSavedAssets(supabase).then(setSaved).catch((e) => { setSaved([]); setAssetNote(e instanceof Error ? e.message : 'Could not read My assets.'); });
    listBills(supabase).then(setMyBills).catch(() => setMyBills([]));
  }, []);
  useEffect(() => {
    if (!saved) return;
    const empty = { openAssets: [], closeAssets: [], openDebts: [], closeDebts: [] };
    const next = savedAssetsForNisaab(saved, year, empty);
    setOpenAssets(next.openAssets); setCloseAssets(next.closeAssets); // eslint-disable-line react-hooks/set-state-in-effect
    setOpenDebts(next.openDebts); setCloseDebts(next.closeDebts);
    const cash = cashInHandForNisaab(saved, year);
    setOpenCash(String(cash.opening)); setCloseCash(String(cash.closing));
  }, [saved, year]);

  // A sale already recorded in My assets (sold that year for that price) is picked for the user: its cost comes
  // from what was owned on 1 July, so the gain is right without asking. They can still change it below.
  useEffect(() => {
    if (!result || !saved) return;
    const costs = { ...saleCosts };
    let picked = false;
    for (const r of result.ledger.filter((x) => x.category === 'asset_sale_proceeds' && !saleCosts[x.transaction.id])) {
      const a = soldAssetForSale(saved, year, r.transaction.credit);
      const open = a && openAssets.find((o) => o.name.trim() === a.name.trim());
      if (open) { costs[r.transaction.id] = { asset: open.name.trim(), cost: Number(open.value) || 0 }; picked = true; }
    }
    if (picked) { setSaleCosts(costs); balanceWealthStatement(decisions, cashSpent, costs); } // eslint-disable-line react-hooks/set-state-in-effect
  }, [result, saved]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!result) { autoTried.current.clear(); setAutoDone([]); return; } // eslint-disable-line react-hooks/set-state-in-effect
    if (!saved || busy) return;
    const remembered = uid ? loadRemembered(uid) : {};
    const found: { group: QuestionGroup; answer: AutoAnswer }[] = [];
    for (const g of groupQuestions(result)) {
      if (g.postings.some((p) => autoTried.current.has(p.transaction_id))) continue;
      g.postings.forEach((p) => autoTried.current.add(p.transaction_id));
      const answer = autoAnswer(g, { assets: saved, year, remembered });
      if (answer) found.push({ group: g, answer });
    }
    // A sale or loan in My assets wins over what the rules or the AI called that money ("business receipt" for the
    // plot's 4,800,000 cheque, live 20 Dec 2026): money in the user did not answer themselves is checked too
    for (const x of result.ledger) {
      const t = x.transaction;
      if (!(t.credit > 0) || x.source === 'user' || x.matched_with || autoTried.current.has(t.id)
        || ['asset_sale_proceeds', 'loan_received', 'own_transfer'].includes(x.category)) continue;
      const g = { key: `matched ${t.id}`, credit: true, narration: t.narration, total: t.credit, each: null, reason: '', options: [],
        postings: [{ transaction_id: t.id, date: t.date, amount: t.credit, narration: t.narration, reason: '',
          review_options: [], posting_fingerprint: x.posting_fingerprint }] } as unknown as QuestionGroup;
      const answer = autoAnswer(g, { assets: saved, year, remembered: {} });
      if (answer?.why === 'matched') { autoTried.current.add(t.id); found.push({ group: g, answer }); }
    }
    if (!found.length) return;
    setAutoDone((done) => [...done, ...found]);
    decideGroups(found.map((f) => [f.group, f.answer.category]), true);
  }, [result, saved, uid]); // eslint-disable-line react-hooks/exhaustive-deps

  function setSold(id: string, asset: string, cost: number) {
    const costs = { ...saleCosts, [id]: { asset, cost } };
    setSaleCosts(costs);
    balanceWealthStatement(decisions, cashSpent, costs);
  }

  function recordCashSpent(txId: string) {
    const amount = Number(spendInput[txId]);
    const tx = result?.ledger.find((r) => r.transaction.id === txId)?.transaction;
    if (!tx || !(amount > 0)) return;
    if (amount > tx.debit) { setError("You can't have spent more than was withdrawn."); return; }
    const entry: OffStatement = { id: `cash-spent-${txId}`, date: tx.date, evidence_id: `cashbook-${txId}`, amount, kind: 'cash_expense' };
    const next = [...cashSpent.filter((e) => e.id !== entry.id), entry];
    setCashSpent(next);
    balanceWealthStatement(decisions, next);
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
  const groups = result ? groupQuestions(result) : [];
  const ownPairCount = result && !ownPairsOff ? result.ledger.filter((x) => x.category === 'own_transfer' && x.transaction.debit > 0
    && ownTransferPairs(statements).some((p) => p.debit_id === x.transaction.id)).length : 0;
  const head = result ? headline(result, statements.length, groups.length) : null;
  // Each question's best guess, shown chosen; "Accept all suggestions" confirms them all in one go
  const guesses = new Map(groups.map((g) => [g.key, bestGuess(g, taxpayer)] as const));
  const guessed = groups.filter((g) => guesses.get(g.key));
  const ownCashIn = statements.flatMap((st) => st.transactions).filter((t) => ownCash.includes(t.id)).reduce((s, t) => s + t.credit, 0);
  const hints = result ? balanceHints(result, { openCash, closeCash, openAssets, closeAssets, openDebts, closeDebts, cashSpent, ownCashIn }, groups) : [];
  const asked = new Set(groups.flatMap((g) => g.postings.map((p) => p.transaction_id)));
  // "Before you file": one line per open question is already a question above, and the gap line is the box at the top
  const findings = (result?.risk.findings ?? []).filter((f) =>
    ![...asked].some((id) => f.reason.startsWith(`${id}:`)) && !/^Observed closing wealth differs/.test(f.reason));
  // Questions still open: a balance before they are answered can be luck (gold counted as spending, say)
  const open = groups.length > 0;
  // Already a question above, or covered by the cash hint: not listed again
  const moreChecks = (result?.gap_explanations.documentation ?? []).filter((d, i, all) =>
    d.kind !== 'cash_spent' && !(d.transaction_id && asked.has(d.transaction_id))
    && all.findIndex((x) => x.transaction_id === d.transaction_id && x.kind === d.kind) === i);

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
        spending: result?.ledger.filter((r) => r.transaction.debit > 0).map((r) => ({ narration: r.transaction.narration,
          category: r.category, amount: r.transaction.debit })),
        billHeads, fuel: Number(fuel.replace(/,/g, '')) || 0,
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
    if (!result || !balanced || open || result.period.interim || year !== SAHARA_YEAR || autoSend.current === result) return;
    autoSend.current = result;
    sendToSahara();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [result, balanced, year]);

  // Bills: one line per consumer number with Nisaab's guess (or what the user chose before); a change is sent again
  const bills = result ? billAccounts(result.ledger) : [];
  // the bill in My bills whose reference number is on this line (a statement may print it with spaces or dashes)
  const savedBillFor = (narration: string) => myBills.find((b) => {
    const d = billDigits(String(b.details.reference ?? ''));
    return d.length >= 6 && narration.replace(/\D/g, '').includes(d);
  });
  const cardSpent = result ? result.ledger.filter((x) => x.transaction.debit > 0 && x.category === 'household_expense'
    && /\b(CARD|POS|PURCHASE)\b/i.test(x.transaction.narration)).reduce((t, x) => t + x.transaction.debit, 0) : 0;
  useEffect(() => {
    if (!result) return;
    const remembered = uid ? loadRemembered(uid) : {};
    const missing = billAccounts(result.ledger).filter((b) => !billHeads[b.number]);
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (missing.length) setBillHeads((h) => ({ ...h, ...Object.fromEntries(missing.map((b) => [b.number,
      savedBillFor(b.narration)?.details.bill_type as string ?? remembered[`BILL ${b.number}`] ?? b.guess])) }));
  }, [result, uid, myBills]); // eslint-disable-line react-hooks/exhaustive-deps
  const resendOnSplit = useRef(false);
  useEffect(() => {
    if (!resendOnSplit.current) return;
    resendOnSplit.current = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (sent) sendToSahara();
  }, [billHeads, fuel]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <main className={`${pg.page} ${pg.wide}`}>
      <header className={pg.head}>
        <div className={pg.headText}>
          <span className={pg.eyebrow}>Nisaab <span className="ur" lang="ur">نصاب</span></span>
          <h1 className={pg.h1}>Balance my wealth statement</h1>
          <p className={pg.lede}>
            Add your bank statements and what you owned at the start and end of the tax year ({START} – {END}).
            Nisaab sorts every posting, finds transfers between your own accounts, and checks that your wealth statement
            balances. Nothing is saved: your statements stay in this page.
          </p>
        </div>
      </header>
      {service && (
        <p className={styles.service} data-state={!service.running ? 'off' : service.ai ? 'on' : 'plain'} role={service.running ? undefined : 'alert'}>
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
            <Upload size={20} strokeWidth={1.6} aria-hidden />
            <span className={styles.dropTitle}>Add a bank statement</span>
            <span className={styles.dropSub}>the PDF from your bank or wallet app, or a CSV export</span>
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
        <h2 className={styles.h2}>2. What you owned and owed (from My assets)</h2>
        <div className={styles.inline}>
          <label className={styles.field}>I am
            <select value={taxpayer} onChange={(e) => setTaxpayer(e.target.value as typeof taxpayer)}>
              <option value="salaried">Salaried</option><option value="sole_proprietor">A small business owner</option>
            </select>
          </label>
          <label className={styles.field}>Closing date
            <input type="date" min={FIRST} max={LAST} value={closingDate} onChange={(e) => setClosingDate(e.target.value)} />
          </label>
          <label className={styles.field}>Your name as on your statements
            <input value={statementName} onChange={(e) => setStatementName(e.target.value)} placeholder="e.g. Sana Iqbal"
              title="Transfers to or from this name are treated as moves between your own accounts" />
          </label>
        </div>
        <p className={styles.note}>These come from <Link href="/dashboard/assets">My assets</Link>: add, sell or change anything
          there, then come back. Bank accounts come from your statements above.
          {assetNote && <span role="alert"> {assetNote}</span>}</p>
        {saved && !saved.length && !assetNote && (
          <p className={styles.warn}>My assets is empty. If you own property, a vehicle, gold or investments, or owe a loan,
            add them in <Link href="/dashboard/assets">My assets</Link> first, or the wealth statement will not balance.</p>
        )}
        <div className={styles.columns}>
          <div>
            <h3 className={styles.h3}>On {START}</h3>
            <p className={styles.muted}>Cash in hand: Rs {Math.round(Number(openCash) || 0).toLocaleString('en-PK')}</p>
            <Holdings title="Assets (at cost)" rows={openAssets} />
            <Holdings title="Loans and other debts" rows={openDebts} />
          </div>
          <div>
            <h3 className={styles.h3}>On the closing date</h3>
            <p className={styles.muted}>Cash in hand: Rs {Math.round(Number(closeCash) || 0).toLocaleString('en-PK')}</p>
            <Holdings title="Assets (at cost)" rows={closeAssets} />
            <Holdings title="Loans and other debts" rows={closeDebts} />
          </div>
        </div>
        <button className={styles.primary} disabled={!statements.length || !!busy} onClick={() => balanceWealthStatement()}>Balance my wealth statement</button>
      </section>

      {busy && <p className={styles.status} aria-live="polite">{busy}</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}

      {result && rec && (
        <>
          {/* What Nisaab did by itself, in one line */}
          {head && (
            <section className={styles.card}>
              <p className={styles.headline}>
                Nisaab read <b>{head.total}</b> postings from {head.statements} statement{head.statements === 1 ? '' : 's'} and
                sorted <b>{head.byItself}</b> by itself{head.pairs > 0 && <>, paired <b>{head.pairs}</b> transfers between your own accounts</>}
                {head.tax > 0 && <> and found <b>{money(head.tax)}</b> of tax already taken from you</>}.
                {head.answered > 0 && <> You answered {head.answered}.</>}
                {' '}{head.questions > 0
                  ? <b>{head.questions} question{head.questions === 1 ? '' : 's'} left.</b>
                  : balanced ? <b>Nothing left to ask.</b> : null}
              </p>
            </section>
          )}

          {/* 3. the reconciliation */}
          <section className={styles.card}>
            <h2 className={styles.h2}>3. Your wealth reconciliation</h2>
            <div className={styles.recHero} data-state={balanced && !open ? 'ok' : balanced ? 'open' : 'gap'}>
              <span className={styles.recLabel}>Unexplained difference</span>
              <CountUp className={styles.recFigure} value={Math.abs(balanced ? 0 : rec.gap)} />
              <span className={styles.recState}>{balanced && !open ? 'Balanced' : balanced ? 'Balanced for now' : 'Action required'}</span>
            </div>
            <div className={balanced && !open ? styles.ok : styles.gap}>
              {balanced && !open ? 'Balanced: your wealth statement reconciles.'
                : balanced ? `It adds up for now, but ${groups.length} question${groups.length === 1 ? ' is' : 's are'} still open below: until you answer, those postings count as plain money in or out, so the answers can change this.`
                : `Unexplained difference: ${money(rec.gap)}. FBR expects this to be zero.`}
            </div>
            <table className={styles.table}><tbody>
              <tr><td>Net wealth on {START}</td><td>{money(rec.opening)}</td></tr>
              {Object.entries(rec.inflows_by_category).map(([k, v]) => <tr key={k}><td>+ {CATEGORY_NAMES[k] ?? k}</td><td>{money(v)}</td></tr>)}
              {Object.entries(rec.outflows_by_category).map(([k, v]) => <tr key={k}><td>− {CATEGORY_NAMES[k] ?? k}</td><td>{money(v)}</td></tr>)}
              <tr className={styles.total}><td>Expected net wealth at closing</td><td>{money(rec.closing_expected)}</td></tr>
              <tr><td>Net wealth you declared at closing</td><td>{money(rec.closing_actual)}</td></tr>
            </tbody></table>
            {!balanced && hints.length > 0 && (
              <div className={styles.hints}>
                <h3 className={styles.h3}>How to balance it</h3>
                {hints.map((h, i) => (
                  <div key={i} className={styles.hint}>
                    <div>{h.text}</div>
                    {h.kind === 'debt_is_asset' && <button className={styles.choice} onClick={() => applyHint(h)}>Move it to assets</button>}
                    {h.kind === 'same_asset' && <button className={styles.choice} onClick={() => applyHint(h)}>Same thing: use &ldquo;{h.to}&rdquo;</button>}
                    {h.kind === 'cash_spent' && (
                      <div className={styles.choices}>
                        <input className={styles.amount} inputMode="decimal" placeholder={String(h.amount)} value={cashInput}
                          onChange={(e) => setCashInput(e.target.value)} />
                        <button className={styles.choice} onClick={() => applyHint(h)}>I spent {cashInput ? 'this' : money(h.amount)} in cash</button>
                      </div>
                    )}
                    {h.kind === 'question_closes_gap' && <button className={styles.choice} onClick={() => applyHint(h)}>Show me that question</button>}
                  </div>
                ))}
              </div>
            )}
            {result.period.interim && <p className={styles.note}>Interim: the tax year isn&apos;t over, so these are figures to date.</p>}
            {balanced && !open && !result.period.interim && year === SAHARA_YEAR && (
              <div className={styles.actions}>
                {sent
                  ? <span className={styles.note}>Sent to Sahara. <Link href="/dashboard/chat">Open Sahara</Link> Your wealth statement section fills in from it (anything you typed there stays).</span>
                  : <button className={styles.primary} onClick={sendToSahara}>Send to Sahara</button>}
              </div>
            )}
          </section>

          {/* 4a. answered without asking: each can be changed */}
          {(autoDone.length > 0 || ownPairCount > 0 || ownPairsOff) && (
            <section className={styles.card}>
              <h2 className={styles.h2}>Answered for you</h2>
              <p className={styles.note}>
                {(() => {
                  const n = (w: string) => autoDone.filter((d) => d.answer.why === w).reduce((t, d) => t + d.group.postings.length, 0);
                  const parts = [
                    n('small') && `${n('small')} small posting${n('small') === 1 ? '' : 's'} (under ${money(SMALL_PAYMENT)} each) as household spending or other money in`,
                    n('remembered') && `${n('remembered')} posting${n('remembered') === 1 ? '' : 's'} with people or shops you named before`,
                    n('matched') && `${n('matched')} posting${n('matched') === 1 ? '' : 's'} that match My assets (a sale, a loan, its instalments)`,
                    n('channel') && `${n('channel')} posting${n('channel') === 1 ? '' : 's'} the bank's own words explain (bills, ATM, FBR, the same shop every month)`,
                  ].filter(Boolean);
                  if (ownPairCount) parts.unshift(`${ownPairCount} transfer${ownPairCount === 1 ? '' : 's'} between your own accounts (the same amount out of one statement and into another, month after month)`);
                  return `Bank statements say who the money went to, not what it was for. Nisaab answered ${parts.join('; ')}. Change any that are wrong.`;
                })()}
              </p>
              {ownPairCount > 0 && (
                <p className={styles.note}><button className={styles.link} disabled={!!busy}
                  onClick={() => { setOwnPairsOff(true); rerunAfterEdit.current = true; }}>Those transfers are not between my own accounts</button></p>)}
              {ownPairsOff && (
                <p className={styles.note}><button className={styles.link} disabled={!!busy}
                  onClick={() => { setOwnPairsOff(false); rerunAfterEdit.current = true; }}>Pair transfers between my own accounts again</button></p>)}
              <details>
                <summary className={styles.link}>Show them</summary>
                {autoDone.map(({ group: g, answer: a }) => (
                  <div key={g.key} className={styles.posting}>
                    <div><b>{g.narration}</b> <span className={styles.muted}>
                      {g.postings.length > 1 ? `${g.postings.length} times, ${money(g.total)} in all` : `${g.postings[0].date} · ${money(g.total)}`}</span></div>
                    <div className={styles.choices}>
                      <span>{CATEGORY_NAMES[a.category] ?? a.category} <span className={styles.muted}>({a.note})</span></span>
                      <select value="" onChange={(e) => e.target.value && decideGroup(g, e.target.value)}>
                        <option value="">Change to…</option>
                        {(g.credit ? INFLOWS : OUTFLOWS).filter((c) => c !== a.category).map((c) => <option key={c} value={c}>{CATEGORY_NAMES[c]}</option>)}
                      </select>
                    </div>
                  </div>
                ))}
              </details>
            </section>
          )}

          {/* 4b. what kind of bill each consumer number is, and how much of the card spending was fuel (IRIS heads) */}
          {(bills.length > 0 || cardSpent > 0) && (
            <section className={styles.card}>
              <h2 className={styles.h2}>Your bills and card spending</h2>
              <p className={styles.note}>IRIS lists household spending by kind. A statement shows a bill only by its number: Nisaab finds it
                in My bills, or guesses from its pattern (electricity is higher in summer, gas in winter). Check them. This changes only how your spending is split on the wealth
                statement, not the total.</p>
              {bills.map((b) => (
                <div key={b.number} className={styles.posting}>
                  <div><b>{b.narration}</b> <span className={styles.muted}>{b.count} bills, {money(b.total)}{savedBillFor(b.narration)
                    ? ` · ${savedBillFor(b.narration)!.name} in My bills` : b.why && ` · Nisaab's guess: ${b.why}`}</span></div>
                  <div className={styles.choices}>
                    <select value={billHeads[b.number] ?? b.guess} onChange={(e) => {
                      const head = e.target.value;
                      resendOnSplit.current = true;
                      setBillHeads({ ...billHeads, [b.number]: head });
                      if (uid) remember(uid, [[`BILL ${b.number}`, head]]);
                    }}>
                      {BILL_HEADS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  </div>
                </div>
              ))}
              {bills.some((b) => !savedBillFor(b.narration)) && (
                <p className={styles.note}>Add these numbers in <Link href="/dashboard/assets">My assets → My bills</Link> once,
                  and Nisaab will know them on every statement.</p>)}
              {cardSpent > 0 && (
                <div className={styles.posting}>
                  <div><b>Card payments</b> <span className={styles.muted}>{money(cardSpent)}{' '}in all. The statement doesn&apos;t say
                    where: if part of it was fuel, enter about how much (optional).</span></div>
                  <div className={styles.choices}>
                    <input inputMode="decimal" placeholder="Fuel, Rs" value={fuel}
                      onChange={(e) => { resendOnSplit.current = true; setFuel(e.target.value); }} />
                  </div>
                </div>
              )}
            </section>
          )}

          {/* 4. questions: one per counterparty ("12 payments to Bilal Ahmed" is one question) */}
          {groups.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>4. {groups.length} question{groups.length === 1 ? '' : 's'} for you</h2>
              <p className={styles.note}>Nisaab couldn&apos;t be sure what these were from the statement. Only you know: choose once for
                each, and the reconciliation updates straight away.{guessed.length > 0 && ' Where Nisaab has a best guess it is already picked (outlined): check them, then accept them together.'}</p>
              {guessed.length > 0 && (
                <div className={styles.acceptAll}>
                  <button className={styles.primary} disabled={!!busy}
                    onClick={() => decideGroups(guessed.map((g) => [g, guesses.get(g.key)!.category]))}>
                    Accept all {guessed.length} suggestion{guessed.length === 1 ? '' : 's'}
                  </button>
                  <span className={styles.muted}>
                    {groups.length - guessed.length > 0
                      ? `${groups.length - guessed.length} more ${groups.length - guessed.length === 1 ? 'needs' : 'need'} your answer: Nisaab has no good guess for ${groups.length - guessed.length === 1 ? 'it' : 'them'}.`
                      : 'Change any of them first by choosing another answer.'}
                  </span>
                </div>
              )}
              {groups.map((g) => {
                const p = g.postings[0];
                const guess = guesses.get(g.key);
                const offered = choicesFor({ narration: g.narration, amount: g.each ?? g.total, review_options: g.options.map((category) => ({ category })) }, g.credit);
                const options = guess && !offered.includes(guess.category) ? [guess.category, ...offered].slice(0, 4) : offered;
                const all = g.credit ? INFLOWS : OUTFLOWS;
                const many = g.postings.length > 1;
                return (
                  <div key={g.key} id={`q-${g.key}`} className={styles.posting}>
                    <div><b>{g.narration}</b></div>
                    <div className={styles.muted}>
                      {many ? `${g.postings.length} times, ${g.postings[0].date} to ${g.postings[g.postings.length - 1].date} · ` : `${p.date} · `}
                      {g.credit ? 'in' : 'out'} {many && g.each ? `${money(g.each)} each, ` : ''}{money(g.total)}{many ? ' in all' : ''}
                    </div>
                    {g.reason && !/insufficient evidence|No explicit purpose/i.test(g.reason) && <div className={styles.muted}>{g.reason}</div>}
                    <div className={styles.choices}>
                      {options.map((c) => (
                        <button key={c} className={`${styles.choice} ${guess?.category === c ? styles.guessed : ''}`} onClick={() => decideGroup(g, c)}
                          title={guess?.category === c ? `Nisaab's best guess: ${guess.why}` : undefined}>
                          {CATEGORY_NAMES[c] ?? c}{guess?.category === c ? ' (suggested)' : ''}
                        </button>
                      ))}
                      <select defaultValue="" onChange={(e) => e.target.value && decideGroup(g, e.target.value)}>
                        <option value="">Something else…</option>
                        {all.map((c) => <option key={c} value={c}>{CATEGORY_NAMES[c]}</option>)}
                        {g.credit && <option value={OWN_CASH}>My own cash put in the bank (not income)</option>}
                      </select>
                      {g.credit && /\bCASH\b/i.test(g.narration) && (
                        <button className={styles.choice} onClick={() => decideGroup(g, OWN_CASH)}>My own cash put in the bank</button>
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

          {!balanced && result.gap_explanations.alternatives.length === 0 && moreChecks.length > 0 && (
            <section className={styles.card}>
              <h2 className={styles.h2}>More things to check</h2>
              <p className={styles.note}>Check these. Add only what you can back up with receipts or your own records.</p>
              {moreChecks.map((d, i) => {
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
                    <td>{money(e.amount)} <button className={styles.link} onClick={() => { const next = cashSpent.filter((x) => x !== e); setCashSpent(next); balanceWealthStatement(decisions, next); }}>Remove</button></td></tr>
                ))}
              </tbody></table>
              <p className={styles.note}>Keep the receipts or a cashbook for these amounts: FBR can ask for them.</p>
            </section>
          )}

          {/* 6. risk and tax already paid */}
          <section className={styles.card}>
            <h2 className={styles.h2}>Before you file</h2>
            <p>Review level: <b className={result.risk.level === 'high' ? styles.warn : undefined}>{result.risk.level ?? 'low'}</b></p>
            {findings.length > 0 && <ul className={styles.list}>{findings.map((f, i) => <li key={i}><span className={styles.muted}>[{f.severity}]</span> {f.reason}</li>)}</ul>}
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
