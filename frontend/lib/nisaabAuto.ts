/**
 * Answers Nisaab can give itself on a real bank statement, where a line says who the money went to or came from
 * ("Raast Out fund transfer to <name> easypaisa", "POS Paid to <shop>") but never what it was for.
 *
 * In order:
 *  1. remembered: the user already said what this person or shop is (saved in this browser per user);
 *  2. matched: the amount and date match something Sahara already knows (a sale or a loan in My assets, the
 *     instalments to a saved loan's lender);
 *  3. channel: the words every statement has ("Bill Payment", "Mobile Top-up", a utility company's name);
 *  4. small: payments under a limit count as household spending, small receipts as other money in: FBR looks at the
 *     big unexplained items, and a year of Rs 250 transfers would otherwise be hundreds of questions.
 * Everything answered here is listed for the user to change; nothing is hidden.
 */

import { expenseHeadOf } from './sahara/nisaabHandover';

export type AutoWhy = 'remembered' | 'matched' | 'channel' | 'small';
export interface AutoAnswer { category: string; why: AutoWhy; note: string }

/** What a group of postings needs here (QuestionGroup in nisaabHints has these). */
export interface AutoGroup { key: string; credit: boolean; narration: string; total: number;
  postings: { transaction_id: string; date: string; amount: number }[] }

/** The parts of a saved asset this needs (SavedAsset in savedAssets has these). */
export interface AutoAsset { kind: string; name: string; sold_on: string | null; sale_price: number | null;
  details: Record<string, string | number> }

/** Payments below this, each, count as household spending without a question. */
export const SMALL_PAYMENT = 5000;

const CHANNEL = new Set(['RAAST', 'IBFT', 'IN', 'OUT', 'FUND', 'FUNDS', 'TRANSFER', 'TRANSFERRED', 'TO', 'FROM', 'PAID',
  'SENT', 'RECEIVED', 'MONEY', 'POS', 'ONLINE', 'PAYMENT', 'VIA', 'BY', 'FT', 'INWARD', 'OUTWARD', 'INTERBANK', 'APP',
  'MOBILE', 'NAYAPAY', 'EASYPAISA', 'JAZZCASH', 'SADAPAY', 'WALLET', 'ACCOUNT', 'AC', 'REF', 'TRANSACTION', 'ID',
  'SERVICE', 'FEE', 'FEES', 'CHARGES', 'RS', 'PK', 'VISA', 'XXXX', 'THE', 'OF', 'FOR', 'A', 'AN', 'AND', '1LINK',
  'DR', 'CR', 'PMT', 'BILL', 'WDL', 'ATM', 'CHQ', 'CLEARING', 'PURCHASE', 'DEBIT', 'CARD', 'P2P', 'IBG', 'TRF', 'TFR']);

/** The person or shop a line is with: channel words, numbers and references taken out ("" if nothing is left). */
export function partyOf(narration: string): string {
  return narration.toUpperCase().replace(/\b[A-Z0-9]*\d[A-Z0-9]*\b/g, ' ').split(/[^A-Z&]+/)
    .filter((w) => w.length > 1 && !CHANNEL.has(w)).join(' ');
}

/** The key a remembered answer is kept under: direction + party (a person paid and paying back are different). */
export function rememberKey(g: { credit: boolean; narration: string; key?: string }): string | null {
  const p = partyOf(g.narration);
  if (p) return `${g.credit ? 'IN' : 'OUT'} ${p}`;
  // no name on the line: the account, IBAN or card number in the group's key says who (it repeats every time)
  return g.key && /\d{6}/.test(g.key) ? g.key : null;
}

const near = (a: number, b: number) => Math.abs(a - b) <= Math.max(1, b * 0.01);
const days = (a: string, b: string) => Math.abs(Date.parse(a) - Date.parse(b)) / 86400000;
const GENERIC = new Set(['LOAN', 'CAR', 'HOME', 'BANK', 'LTD', 'LIMITED', 'FINANCE', 'MORTGAGE', 'PERSONAL', 'AUTO',
  'FROM', 'THE', 'OF', 'MY']);

/** What Nisaab can answer for one group of postings, or null to ask the user. */
export function autoAnswer(g: AutoGroup, ctx: { assets: AutoAsset[]; year: number; remembered: Record<string, string> }):
  AutoAnswer | null {
  const key = rememberKey(g);
  if (key && ctx.remembered[key]) return { category: ctx.remembered[key], why: 'remembered', note: 'you answered this before' };

  const start = `${ctx.year - 1}-07-01`, end = `${ctx.year}-06-30`;
  const all = (f: (p: AutoGroup['postings'][number]) => boolean) => g.postings.length > 0 && g.postings.every(f);
  if (g.credit) {
    const sale = ctx.assets.find((a) => a.sold_on && a.sale_price && a.sold_on >= start && a.sold_on <= end
      && all((p) => near(p.amount, Number(a.sale_price)) && days(p.date, a.sold_on!) <= 60));
    if (sale) return { category: 'asset_sale_proceeds', why: 'matched', note: `the sale of ${sale.name} in My assets` };
    const loan = ctx.assets.find((a) => (a.kind === 'loan' || a.kind === 'mortgage') && Number(a.details.amount_taken) > 0
      && typeof a.details.taken_on === 'string'
      && all((p) => near(p.amount, Number(a.details.amount_taken)) && days(p.date, String(a.details.taken_on)) <= 45));
    if (loan) return { category: 'loan_received', why: 'matched', note: `${loan.name} in My assets` };
  } else {
    // instalments: the same amount, more than once, to a party named like a saved loan's lender
    const party = partyOf(g.narration);
    const lender = ctx.assets.find((a) => (a.kind === 'loan' || a.kind === 'mortgage') && a.name.toUpperCase().split(/[^A-Z]+/)
      .filter((w) => w.length > 2 && !GENERIC.has(w)).some((w) => party.split(' ').includes(w)));
    if (lender && g.postings.length > 1 && all((p) => near(p.amount, g.postings[0].amount)))
      return { category: 'loan_given_or_repaid', why: 'matched', note: `instalments on ${lender.name} in My assets` };
    if (/\bW\.?\s*H\.?\s*T(AX)?\b|\bWHT\b|\bWITHHOLDING\b|\bTAX\s+ON\s+PROFIT\b/i.test(g.narration))
      return { category: 'tax_paid', why: 'channel', note: 'tax the bank deducted' };
    if (/\bBILL\s*(PAYMENT|PMT|PAY)\b|\bUBP\b|\bUTILITY\b/i.test(g.narration) || ['electricity', 'gas', 'water', 'telephone'].includes(expenseHeadOf(g.narration) ?? ''))
      return { category: 'utility_bill', why: 'channel', note: 'a bill payment' };
    if (/\bTOP\s*-?\s*UP\b|\bMOBILE\s+LOAD\b|\bRECHARGE\b/i.test(g.narration))
      return { category: 'utility_bill', why: 'channel', note: 'a mobile top-up' };
    // banks shorten these ("ATM CASH WDL", "PSID PAYMENT FBR"): live test, 20 Dec 2026
    if (/\bATM\b|\bCASH\s+(WDL|WITHDRAWAL|W\/D)\b/i.test(g.narration))
      return { category: 'cash_withdrawal', why: 'channel', note: 'an ATM or cash withdrawal' };
    if (/\bPSID\b|\bFBR\b|\bINCOME\s+TAX\b/i.test(g.narration))
      return { category: 'tax_paid', why: 'channel', note: 'a payment to FBR' };
    // the same shop by card month after month is household spending (a one-off big card payment is still asked)
    if (/\bPOS\b|\bONLINE\b|\bPURCHASE\b/i.test(g.narration) && g.postings.length >= 3)
      return { category: 'household_expense', why: 'channel', note: 'card payments at the same shop, month after month' };
  }
  if (all((p) => p.amount < SMALL_PAYMENT))
    return g.credit ? { category: 'other_in', why: 'small', note: `under Rs ${SMALL_PAYMENT.toLocaleString('en-PK')} each` }
      : { category: 'household_expense', why: 'small', note: `under Rs ${SMALL_PAYMENT.toLocaleString('en-PK')} each` };
  return null;
}

const KEY = (uid: string) => `sahara.nisaab.people.${uid}`;

/** What the user said each person or shop is, kept in this browser. */
export function loadRemembered(uid: string): Record<string, string> {
  try { return JSON.parse(localStorage.getItem(KEY(uid)) ?? '{}') as Record<string, string>; } catch { return {}; }
}

export function remember(uid: string, entries: [string, string][]) {
  try {
    const all = { ...loadRemembered(uid), ...Object.fromEntries(entries) };
    localStorage.setItem(KEY(uid), JSON.stringify(all));
  } catch { /* full or blocked: it is asked again next time */ }
}

/** A posting of a statement, with the statement it came from. */
interface Posting { id: string; date: string; narration: string; debit: number; credit: number }

const RAIL = /\b(IBFT|RAAST|FT|IBG|TRF|TFR|TRANSFER|FUNDS?|OUTWARD|INWARD|P2P)\b/i;

/**
 * Transfers between the user's own accounts when the lines carry no name: money leaves one of their statements and the
 * same amount reaches another of their statements within 3 days, and that happens at least 3 times between the same
 * two accounts (one coincidence is possible; the same transfer every month is not). Each pair once, ambiguous ones
 * left to the service, which still asks.
 */
export function ownTransferPairs(statements: { transactions: Posting[] }[], minRepeats = 3) {
  const all = statements.flatMap((s, a) => s.transactions.map((t) => ({ ...t, account: a })));
  const credits = all.filter((t) => t.credit > 0 && RAIL.test(t.narration));
  const used = new Set<string>();
  const byAccounts = new Map<string, { debit_id: string; credit_id: string }[]>();
  for (const d of all.filter((t) => t.debit > 0 && RAIL.test(t.narration))) {
    const match = credits.filter((c) => c.account !== d.account && !used.has(c.id) && Math.abs(c.credit - d.debit) < 0.5
      && days(c.date, d.date) <= 3);
    if (match.length !== 1) continue;
    used.add(match[0].id);
    const k = `${d.account}>${match[0].account}`;
    byAccounts.set(k, [...(byAccounts.get(k) ?? []), { debit_id: d.id, credit_id: match[0].id }]);
  }
  return [...byAccounts.values()].filter((p) => p.length >= minRepeats).flat()
    .map((p) => ({ ...p, evidence_id: `own-accounts-${p.debit_id}` }));
}

/** The IRIS expense heads a bill can go to. */
export const BILL_HEADS: [string, string][] = [['electricity', 'Electricity'], ['gas', 'Gas'], ['water', 'Water'],
  ['telephone', 'Phone and internet'], ['other', 'Other']];

export interface BillAccount { number: string; narration: string; count: number; total: number; guess: string; why: string }

/**
 * Bills paid with no company name on the line ("1LINK BILL PMT 12141100234500"): one entry per consumer number, with a
 * guess at what it is from the pattern. Electricity bills peak in summer (May-September), gas bills in winter
 * (November-February); a landline number starts with 0 and its bill is about the same every month; a 14-digit
 * reference is how the electricity companies number their bills.
 */
export function billAccounts(rows: { transaction: { narration: string; date: string; debit: number }; category: string }[]): BillAccount[] {
  const by = new Map<string, { narration: string; posts: { date: string; amount: number }[] }>();
  for (const r of rows) {
    const t = r.transaction;
    if (!(t.debit > 0) || r.category !== 'utility_bill' || expenseHeadOf(t.narration)) continue;
    const num = (t.narration.match(/\b\d{8,16}\b/g) ?? []).sort((a, b) => b.length - a.length)[0];
    if (!num) continue;
    const e = by.get(num) ?? { narration: t.narration, posts: [] };
    e.posts.push({ date: t.date, amount: t.debit });
    by.set(num, e);
  }
  return [...by].filter(([, e]) => e.posts.length > 1).map(([number, e]) => {
    const total = e.posts.reduce((t, p) => t + p.amount, 0);
    const month = (d: string) => Number(d.slice(5, 7));
    const summer = e.posts.filter((p) => month(p.date) >= 5 && month(p.date) <= 9).reduce((t, p) => t + p.amount, 0);
    const winter = e.posts.filter((p) => month(p.date) >= 11 || month(p.date) <= 2).reduce((t, p) => t + p.amount, 0);
    const amounts = e.posts.map((p) => p.amount);
    const steady = Math.max(...amounts) - Math.min(...amounts) <= Math.max(...amounts) * 0.1;
    let guess = 'other', why = '';
    if (/^0\d{9,10}$/.test(number) && steady) { guess = 'telephone'; why = 'a landline number, about the same every month'; }
    else if (summer > winter * 1.3) { guess = 'electricity'; why = 'higher in summer'; }
    else if (winter > summer * 1.3) { guess = 'gas'; why = 'higher in winter'; }
    else if (steady) { guess = 'telephone'; why = 'about the same every month'; }
    else if (number.length === 14) { guess = 'electricity'; why = 'an electricity bill reference'; }
    return { number, narration: e.narration, count: e.posts.length, total, guess, why };
  }).sort((a, b) => b.total - a.total);
}
