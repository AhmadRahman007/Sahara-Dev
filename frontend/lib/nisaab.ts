// FILE: frontend/lib/nisaab.ts | CLIENT FOR THE NISAAB SERVICE (services/nisaab)
// Statements go to the service for one request and are not stored there.

export const NISAAB_URL = process.env.NEXT_PUBLIC_NISAAB_URL || 'http://localhost:8003';

export const CATEGORY_NAMES: Record<string, string> = {
  salary: 'Salary', business_receipt: 'Business receipt', bank_profit: 'Bank profit', dividend: 'Dividend',
  asset_sale_proceeds: 'Sale of an asset', gift_received: 'Gift received', loan_received: 'Loan received',
  foreign_remittance: 'Foreign remittance', refund: 'Refund / reversal', other_in: 'Other money in',
  household_expense: 'Household / personal spending', utility_bill: 'Utility bill', tax_paid: 'Tax paid / deducted',
  zakat: 'Zakat', donation: 'Donation', asset_purchase: 'Bought an asset', gift_given: 'Gift given',
  loan_given_or_repaid: 'Loan given / repaid', investment: 'Investment', cash_withdrawal: 'Cash withdrawal',
  other_out: 'Bank charges / other money out', own_transfer: 'Between my own accounts',
  // money outside the banks (off-statement entries)
  cash_expense: 'Cash spending (from withdrawals)', cash_income: 'Cash income', noncash_gift_received: 'Gift received (not money)',
  noncash_gift_given: 'Gift given (not money)', inheritance: 'Inheritance', business_profit: 'Business profit',
  business_loss: 'Business loss',
};
export const INFLOWS = ['salary', 'business_receipt', 'bank_profit', 'dividend', 'asset_sale_proceeds', 'gift_received',
  'loan_received', 'foreign_remittance', 'refund', 'other_in'];
export const OUTFLOWS = ['household_expense', 'utility_bill', 'tax_paid', 'zakat', 'donation', 'asset_purchase', 'gift_given',
  'loan_given_or_repaid', 'investment', 'cash_withdrawal', 'other_out'];

export interface Transaction { id: string; date: string; narration: string; debit: number; credit: number; balance?: number | null }
export interface Statement { account_id: string; opening_balance: number; closing_balance: number; transactions: Transaction[] }
export interface Snapshot { cash: number; assets: Record<string, number>; liabilities: Record<string, number> }
export interface Decision { category: string; evidence_id: string; expected_posting: string }
/** Money that moved outside the banks, e.g. cash from a withdrawal that was then spent. */
export interface OffStatement { id: string; date: string; evidence_id: string; amount: number; kind: 'cash_expense' | 'cash_income' }

export interface CsvMapping {
  date_format: string;
  order: 'oldest_first' | 'newest_first';
  columns: Partial<Record<'date' | 'narration' | 'debit' | 'credit' | 'balance' | 'id', string>>;
}

export interface LedgerRow {
  transaction: Transaction; category: string; confidence: number; source: string; reason: string;
  review_required: boolean; suggested_category?: string; alternative?: string;
  review_options?: { category: string }[]; posting_fingerprint: string; matched_with?: string | null;
}
export interface Analysis {
  ledger: LedgerRow[];
  review_queue: { posting_count: number; groups: { account_id: string; direction: string; postings: {
    transaction_id: string; date: string; narration: string; amount: number; reason: string; category: string;
    suggested_category?: string; alternative?: string; review_options: { category: string }[]; posting_fingerprint: string;
  }[] }[] };
  reconciliation: { opening: number; inflows_by_category: Record<string, number>; outflows_by_category: Record<string, number>;
    closing_expected: number; closing_actual: number; gap: number; review: string[] };
  withholding: { claimable: number; deductions: { section: string; kind: string; amount: number; treatment: string; note: string }[] };
  risk: { level: string; findings: { check: string; severity: string; reason: string }[] };
  gap_explanations: { observed_gap: number; alternatives: { remaining_gap: number; items: { kind: string; transaction_id?: string;
    effect: number; evidence: string }[] }[];
    documentation: { kind: string; transaction_id?: string; evidence: string; effect: number | null }[] };
  period: { tax_year: number; start: string; end: string; interim: boolean };
  /** The AI's answers this run used (send them back with the next run). */
  ai_suggestions?: Record<string, unknown>;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${NISAAB_URL}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  } catch {
    throw new Error("Nisaab's service isn't running. Start it with: cd services/nisaab, then uvicorn app:app --port 8003");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Nisaab could not process this.');
  return data as T;
}

export function importCsv(csv: string, mapping: CsvMapping, accountId: string, opening: string, closing: string) {
  return post<Statement>('/import-csv', { csv, mapping, account_id: accountId, opening, closing });
}

/** What the user settled besides categories: the cost of each thing sold (by posting ID), deposits of their own cash,
 *  and the AI's answers from the first run (sent back so the reader on Modal is asked once, not on every click). */
export interface Extras {
  saleCosts?: Record<string, number>;
  ownCash?: string[];
  ownCashAmounts?: Record<string, number>;
  ai?: Record<string, unknown> | null;
  holderNames?: string[];    // the user's own name(s), from the profile: transfers to / from them are their own accounts
  /** Pairs of postings that are one transfer between the user's own accounts (see ownTransferPairs). */
  confirmedTransfers?: { debit_id: string; credit_id: string; evidence_id: string }[];
}

export function analyseWealth(statements: Statement[], opening: Snapshot, closing: Snapshot, closingDate: string,
  taxpayerType: 'salaried' | 'sole_proprietor', decisions: Record<string, Decision>, offStatement: OffStatement[] = [],
  taxYear = 2026, extras: Extras = {}) {
  // A deposit of one's own cash moves money from the pocket to the bank: a capital allocation (no income).
  const allocations = Object.fromEntries((extras.ownCash ?? []).map((id) => [id,
    [{ amount: extras.ownCashAmounts?.[id] ?? 0, evidence_id: `own-cash-${id}`, kind: 'capital' }]]));
  return post<Analysis>('/analyse', {
    statements,
    opening_wealth: { opening, closing, closing_date: closingDate, taxpayer_type: taxpayerType, tax_year: taxYear,
      context: { category_decisions: decisions, off_statement_entries: offStatement,
        sale_costs: extras.saleCosts ?? {}, posting_allocations: allocations, holder_names: extras.holderNames ?? [],
        confirmed_transfers: extras.confirmedTransfers ?? [] } },
    documents: [],
    ai_suggestions: extras.ai ?? null,
  });
}

/** The CSV's header row, split the way the service's csv reader will see it (quotes respected). */
export function csvHeaders(text: string): string[] {
  const line = text.replace(/^﻿/, '').split(/\r?\n/)[0] ?? '';
  const out: string[] = [];
  let cur = '', quoted = false;
  for (const ch of line) {
    if (ch === '"') quoted = !quoted;
    else if (ch === ',' && !quoted) { out.push(cur.trim()); cur = ''; }
    else cur += ch;
  }
  out.push(cur.trim());
  return out.filter(Boolean);
}

/** Best guess of which header is which, from common Pakistani bank export names. The user can change each. */
export function guessColumns(headers: string[]): CsvMapping['columns'] {
  // Words of 3+ letters match inside a header; short ones ("dr", "cr") only as the whole header.
  const hit = (h: string, w: string) => (w.length < 3 ? h.trim().toLowerCase() === w : h.toLowerCase().includes(w));
  const find = (...words: string[]) => words.map((w) => headers.find((h) => hit(h, w))).find(Boolean);
  return {
    date: find('posting date', 'transaction date', 'txn date', 'value date', 'date'),
    narration: find('description', 'narration', 'particular', 'detail', 'remarks'),
    debit: find('debit', 'withdrawal', 'amount out', 'money out', 'paid out', 'out', 'dr'),
    credit: find('credit', 'deposit', 'amount in', 'money in', 'paid in', 'in', 'cr'),
    balance: find('balance'),
  };
}

export const money = (n: number) => 'Rs ' + n.toLocaleString('en-PK', { minimumFractionDigits: 0, maximumFractionDigits: 2 });

/** Is Nisaab's service running, and is it connected to SAHARA's reader on Modal for AI suggestions? */
export async function nisaabStatus(): Promise<{ running: boolean; ai: boolean }> {
  try {
    const res = await fetch(`${NISAAB_URL}/health`, { signal: AbortSignal.timeout(5000) });
    const d = await res.json();
    return { running: res.ok, ai: !!d.ai_suggestions };
  } catch {
    return { running: false, ai: false };
  }
}
