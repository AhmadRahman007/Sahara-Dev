// FILE: frontend/lib/nisaabHints.ts | NISAAB: WHAT IT DID, WHAT IT STILL NEEDS, AND HOW TO BALANCE (PLAIN CODE)
// The wealth page used to list every posting that might matter, once per reason. This turns Nisaab's analysis into:
//   - a headline: what Nisaab did by itself (postings sorted, transfers paired, tax found) and how many questions are
//     left;
//   - questions grouped: the same payment every month ("12 x to Bilal Ahmed") is one question, answered once;
//   - "how to balance": the few concrete things that would close the gap, worked out from the figures, each one a
//     click (cash spent from withdrawals, a debt that is really money owed to you, one asset under two names, a
//     question whose answer would close the gap).
// Nothing here decides for the user: every hint is a suggestion they accept or not. No browser APIs: tested in
// tests/nisaabHints.test.mjs.

export interface HintRow { name: string; head: string; value: string }
export interface HintPosting {
  transaction_id: string; date: string; narration: string; amount: number; reason: string; category: string;
  suggested_category?: string; alternative?: string; review_options: { category: string }[]; posting_fingerprint: string;
}
export interface HintLedgerRow {
  transaction: { id: string; account_id?: string; date: string; narration: string; debit: number; credit: number };
  category: string; source: string; review_required: boolean; matched_with?: string | null;
}
export interface HintAnalysis {
  ledger: HintLedgerRow[];
  review_queue: { groups: { postings: HintPosting[] }[] };
  reconciliation: { gap: number };
  withholding: { deductions: { amount: number }[] };
}

const num = (s: string) => Number(String(s).replace(/,/g, '')) || 0;
const words = (s: string) => s.toUpperCase().replace(/[^A-Z ]+/g, ' ').split(/\s+/).filter((w) => w.length > 1);

/** What Nisaab did by itself. */
export function headline(r: HintAnalysis, statementCount: number, questionCount: number) {
  const total = r.ledger.length;
  const byItself = r.ledger.filter((x) => x.source !== 'user' && !x.review_required).length;
  const answered = r.ledger.filter((x) => x.source === 'user').length;
  const pairs = r.ledger.filter((x) => x.matched_with).length / 2;
  const tax = r.withholding.deductions.reduce((s, d) => s + d.amount, 0);
  return { total, byItself, answered, pairs, tax, statements: statementCount, questions: questionCount };
}

/** The words that say who or what a posting was with: digits, dates, references and app boilerplate removed, so the
 *  same payment every month gives the same key. */
export function counterpartyKey(narration: string, credit: boolean, keep: Set<string> = new Set()): string {
  const noise = new Set(['TRANSACTION', 'ID', 'REF', 'SERVICE', 'FEE', 'FEES', 'CHARGES', 'RS', 'PK', 'VISA', 'XXXX']);
  // numbers are references and dates, except those in `keep`: an account, IBAN, card or consumer number seen on more
  // than one posting is who the money went to ("IBFT OUTWARD 0113 0045667788" every month: the school)
  const ids = (narration.toUpperCase().match(/\b[A-Z0-9]*\d[A-Z0-9]*\b/g) ?? []).filter((t) => keep.has(t));
  return (credit ? 'IN ' : 'OUT ') + [...words(narration.replace(/\b[A-Z0-9]*\d[A-Z0-9]*\b/gi, ' ')).filter((w) => !noise.has(w)), ...ids].join(' ');
}

/** The numbers that appear on more than one posting (accounts, IBANs, cards, consumer numbers): they identify a party. */
export function repeatedIds(narrations: string[]): Set<string> {
  const seen = new Map<string, number>();
  for (const n of narrations) for (const t of new Set(n.toUpperCase().match(/\b[A-Z0-9]*\d[A-Z0-9]*\b/g) ?? []))
    if (t.replace(/\D/g, '').length >= 6) seen.set(t, (seen.get(t) ?? 0) + 1);
  return new Set([...seen].filter(([, n]) => n > 1).map(([t]) => t));
}

export interface QuestionGroup {
  key: string; credit: boolean; postings: HintPosting[]; total: number; each: number | null;
  narration: string; reason: string; options: string[];
}

/** One question per counterparty and direction; biggest money first. */
export function groupQuestions(r: HintAnalysis): QuestionGroup[] {
  const credit = new Map(r.ledger.map((x) => [x.transaction.id, x.transaction.credit > 0]));
  const groups = new Map<string, QuestionGroup>();
  const keep = repeatedIds(r.ledger.map((x) => x.transaction.narration));
  for (const p of r.review_queue.groups.flatMap((g) => g.postings)) {
    const c = !!credit.get(p.transaction_id);
    const key = counterpartyKey(p.narration, c, keep);
    const g = groups.get(key) ?? { key, credit: c, postings: [], total: 0, each: null, narration: p.narration,
      reason: p.reason, options: [] };
    g.postings.push(p);
    g.total += p.amount;
    for (const o of p.review_options ?? []) if (!g.options.includes(o.category)) g.options.push(o.category);
    groups.set(key, g);
  }
  for (const g of groups.values()) {
    g.each = g.postings.every((p) => p.amount === g.postings[0].amount) ? g.postings[0].amount : null;
    g.postings.sort((a, b) => a.date.localeCompare(b.date));
  }
  return [...groups.values()].sort((a, b) => b.total - a.total);
}

export type Hint =
  | { kind: 'cash_spent'; text: string; amount: number; withdrawals: { id: string; date: string; amount: number }[] }
  | { kind: 'debt_is_asset'; text: string; name: string }
  | { kind: 'same_asset'; text: string; from: string; to: string }
  | { kind: 'question_closes_gap'; text: string; key: string }
  | { kind: 'answer_first'; text: string };

/** The few things that would close the gap, most useful first. */
export function balanceHints(r: HintAnalysis, regs: {
  openCash: string; closeCash: string; openAssets: HintRow[]; closeAssets: HintRow[]; openDebts: HintRow[];
  closeDebts: HintRow[]; cashSpent: { id: string; amount: number }[];
  ownCashIn?: number;    // the user's own cash put back in the bank (cash deposits answered "my own cash")
}, groups: QuestionGroup[]): Hint[] {
  const hints: Hint[] = [];
  const gap = r.reconciliation.gap;
  if (Math.abs(gap) < 1) return hints;
  const money = (x: number) => 'Rs ' + Math.round(x).toLocaleString('en-US');

  // 1. A debt named after someone she paid, or "Loan to ...": money owed TO her, not by her
  // (instalments paid to a bank or a lender are the debt being repaid, not money lent)
  const paidTo = r.ledger.filter((x) => x.transaction.debit > 0 && !/INSTAL|REPAY|\bEMI\b|LOAN\s+(PAYMENT|REPAYMENT)/i.test(x.transaction.narration))
    .map((x) => words(x.transaction.narration));
  for (const d of regs.closeDebts.filter((d) => d.name.trim() && num(d.value) > 0)) {
    const name = words(d.name).filter((w) => !['LOAN', 'TO', 'FROM', 'GIVEN', 'MR', 'MRS'].includes(w));
    const lender = /\b(BANK|FINANCE|LEASING|MODARABA)\b/i.test(d.name);
    const lent = /\bLOAN\s+(TO|GIVEN)\b/i.test(d.name) || (!lender &&
      name.length >= 2 && paidTo.some((n) => name.every((w) => n.includes(w))));
    if (lent) {
      hints.push({ kind: 'debt_is_asset', name: d.name.trim(),
        text: `"${d.name.trim()}" is under debts (money you owe), but you sent this person money. If they owe it to ` +
          `you, it is an asset: moving it changes the difference by ${money(2 * num(d.value))}.` });
    }
  }

  // 2. One asset under two names (same value at the start and the end, no money moved for it)
  const openNames = new Set(regs.openAssets.map((a) => a.name.trim()));
  const closeNames = new Set(regs.closeAssets.map((a) => a.name.trim()));
  for (const o of regs.openAssets.filter((a) => a.name.trim() && !closeNames.has(a.name.trim()))) {
    const c = regs.closeAssets.find((a) => a.name.trim() && !openNames.has(a.name.trim()) && num(a.value) === num(o.value)
      && a.head === o.head);
    if (c) {
      hints.push({ kind: 'same_asset', from: o.name.trim(), to: c.name.trim(),
        text: `"${o.name.trim()}" (1 July) and "${c.name.trim()}" (closing) have the same value. If they are the same ` +
          'thing, give them one name: otherwise Nisaab reads it as one sold and another bought.' });
    }
  }

  // 3. Cash: what was withdrawn, less the extra cash in hand at the end, less what is already recorded, was spent
  const withdrawals = r.ledger.filter((x) => x.category === 'cash_withdrawal' && x.transaction.debit > 0)
    .map((x) => ({ id: x.transaction.id, date: x.transaction.date, amount: x.transaction.debit }))
    .sort((a, b) => a.date.localeCompare(b.date));
  const withdrawn = withdrawals.reduce((s, w) => s + w.amount, 0);
  const recorded = regs.cashSpent.reduce((s, e) => s + e.amount, 0);
  const deposited = regs.ownCashIn ?? 0;
  const spent = num(regs.openCash) + withdrawn - deposited - num(regs.closeCash) - recorded;
  // A cash deposit still unanswered may be cash from these withdrawals put back: answer it first
  const openDeposit = groups.find((g) => g.credit && /\bCASH\s*(DEP|DEPOSIT)\b/i.test(g.narration));
  if (withdrawals.length && openDeposit) {
    hints.push({ kind: 'answer_first', text: `First say what the cash deposit "${openDeposit.narration}" ` +
      `(${money(openDeposit.total)}) was: if it was your own cash put back in the bank, it was not spent, and the cash ` +
      'you spent is worked out after that.' });
  } else if (withdrawals.length && spent > 0) {
    const free = withdrawals.filter((w) => !regs.cashSpent.some((e) => e.id === `cash-spent-${w.id}`));
    hints.push({ kind: 'cash_spent', amount: Math.round(spent * 100) / 100, withdrawals: free,
      text: `You withdrew ${money(withdrawn)} in cash (${withdrawals.length} withdrawals). With ${money(num(regs.openCash))} ` +
        `in hand on 1 July and ${money(num(regs.closeCash))} at the end` +
        (deposited ? `, ${money(deposited)} put back in the bank` : '') +
        (recorded ? `, and ${money(recorded)} already recorded` : '') +
        `, about ${money(spent)} of it was spent in cash. Record that, if it is right.` });
  }

  // 4. A question whose answer would close the gap: its money currently counts as plain spending / income
  for (const g of groups) {
    if (Math.abs(Math.abs(gap) - g.total) < 1 && !g.credit) {
      hints.push({ kind: 'question_closes_gap', key: g.key,
        text: `The difference (${money(Math.abs(gap))}) is exactly the money in "${g.narration}". If that was an asset ` +
          'you bought or a loan you gave, saying so closes the gap.' });
    }
  }
  if (groups.length && !hints.some((h) => h.kind === 'question_closes_gap')) {
    hints.push({ kind: 'answer_first', text: `Answer the ${groups.length} question${groups.length === 1 ? '' : 's'} ` +
      'above: until then those postings count as plain money in or out, and buying an asset or lending money looks ' +
      'like spending.' });
  }
  return hints;
}

/** Spread a cash amount over the withdrawals, oldest first, no more than each one. */
export function spreadCash(amount: number, withdrawals: { id: string; date: string; amount: number }[]) {
  const out: { id: string; date: string; amount: number }[] = [];
  let left = Math.round(amount * 100) / 100;
  for (const w of withdrawals) {
    if (left <= 0) break;
    const take = Math.min(w.amount, left);
    out.push({ id: w.id, date: w.date, amount: take });
    left = Math.round((left - take) * 100) / 100;
  }
  return { parts: out, left };
}

// ------------------------------------------------------------------------------------- "Accept all suggestions"
// The same lists as lib/nisaab.ts (this file has no imports, so its tests can load it on its own)
const IN = ['salary', 'business_receipt', 'bank_profit', 'dividend', 'asset_sale_proceeds', 'gift_received', 'loan_received',
  'foreign_remittance', 'refund', 'other_in'];
const OUT = ['household_expense', 'utility_bill', 'tax_paid', 'zakat', 'donation', 'asset_purchase', 'gift_given',
  'loan_given_or_repaid', 'investment', 'cash_withdrawal', 'other_out'];
/** Below this, a payment out with no suggestion is guessed as household spending; above it the user decides. */
export const SMALL_PAYMENT = 50000;

export interface Guess { category: string; why: string }

/**
 * Nisaab's best guess for a question, or null when it is the user's call. The AI's (or the rules') category when
 * every posting in the group got the same real one; with none, a small payment out is household spending. Money in
 * with no suggestion, a large payment out, "between my own accounts" (that is confirmed as a pair) and a guess
 * that cannot fit (business money for a salaried person, "Salary" for a narration that does not say so) are left.
 */
export function bestGuess(g: QuestionGroup, taxpayer: 'salaried' | 'sole_proprietor' = 'salaried'): Guess | null {
  const fits = g.credit ? IN : OUT;
  const said = [...new Set(g.postings.map((p) => p.suggested_category ?? p.category))];
  const c = said.length === 1 ? said[0] : null;
  const vague = !c || c === 'other_in' || c === 'other_out' || c === 'own_transfer' || !fits.includes(c)
    || (taxpayer === 'salaried' && c === 'business_receipt')
    || (c === 'salary' && !/\b(SAL|SALARY|PAYROLL|PAY ROLL|WAGES)\b/i.test(g.narration));
  if (!vague) return { category: c, why: 'suggested by SAHARA’s reader' };
  const biggest = Math.max(...g.postings.map((p) => p.amount));
  if (!g.credit && biggest < SMALL_PAYMENT && !/\bCASH\b|\bATM\b/i.test(g.narration)) {
    return { category: 'household_expense', why: 'a small payment, usually personal spending' };
  }
  return null;
}
