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
  'SERVICE', 'FEE', 'FEES', 'CHARGES', 'RS', 'PK', 'VISA', 'XXXX', 'THE', 'OF', 'FOR', 'A', 'AN', 'AND', '1LINK']);

/** The person or shop a line is with: channel words, numbers and references taken out ("" if nothing is left). */
export function partyOf(narration: string): string {
  return narration.toUpperCase().replace(/\b[A-Z0-9]*\d[A-Z0-9]*\b/g, ' ').split(/[^A-Z&]+/)
    .filter((w) => w.length > 1 && !CHANNEL.has(w)).join(' ');
}

/** The key a remembered answer is kept under: direction + party (a person paid and paying back are different). */
export function rememberKey(g: { credit: boolean; narration: string }): string | null {
  const p = partyOf(g.narration);
  return p ? `${g.credit ? 'IN' : 'OUT'} ${p}` : null;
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
    if (/\bBILL\s*PAYMENT\b|\bUTILITY\b/i.test(g.narration) || ['electricity', 'gas', 'water', 'telephone'].includes(expenseHeadOf(g.narration) ?? ''))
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
