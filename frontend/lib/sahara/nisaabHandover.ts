// FILE: frontend/lib/sahara/nisaabHandover.ts | NISAAB -> SAHARA: THE BALANCED WEALTH STATEMENT, IN IRIS'S HEADS
// When Nisaab's reconciliation balances, the user sends it to Sahara. It travels in this browser only (session
// storage, per account), never through a database: Sahara's board fills the wealth statement from it, and the user
// checks it there. Plain functions, no browser code except save/load: tested in tests/sahara.test.mjs.

export type Obj = Record<string, unknown>;

/** IRIS asset heads (tax-Calculations/wealth.py ASSET_HEADS). */
export const ASSET_HEADS: { value: string; label: string }[] = [
  { value: 'property', label: 'Property' },
  { value: 'motor_vehicle', label: 'Motor vehicle' },
  { value: 'precious_possession', label: 'Gold / jewellery' },
  { value: 'investment', label: 'Investment (shares, funds, certificates, prize bonds, loans given)' },
  { value: 'household_effects', label: 'Household effects' },
  { value: 'personal_items', label: 'Personal items' },
  { value: 'equipment', label: 'Equipment' },
  { value: 'animal', label: 'Animal' },
  { value: 'cash', label: 'Cash / another bank account' },
  { value: 'in_others_name', label: "In spouse's / children's name" },
  { value: 'other', label: 'Any other asset' },
];

export const LIABILITY_HEADS: { value: string; label: string }[] = [
  { value: 'loan', label: 'Loan / borrowing' },
  { value: 'mortgage', label: 'Mortgage' },
  { value: 'payable', label: 'Credit card / payable' },
  { value: 'advance_received', label: 'Advance received' },
];

/** IRIS personal-expense heads (tax-Calculations/wealth.py EXPENSE_HEADS) + family contribution. */
export const EXPENSE_KEYS = ['rent', 'rates_taxes', 'vehicle', 'travel', 'electricity', 'water', 'gas', 'telephone',
  'insurance_security', 'medical', 'education', 'club', 'functions', 'annuity_insurance_other', 'other', 'family_contribution'];

/** Nisaab's spending categories -> IRIS expense head. Spending whose bank line names the payee (IESCO, SNGPL, a
 *  school...) goes to that head (SPENT_ON); the rest stays in "other" for the user to split on the board. Tax, Zakat and donations are not expenses here: the
 *  return service adds them from the form. Asset purchases, investments, loans and own transfers change assets. */
const EXPENSE_OF: Record<string, string> = {
  household_expense: 'other', cash_expense: 'other', utility_bill: 'other', other_out: 'other',
};

/** Payees on Pakistani bank lines -> the IRIS expense head they belong to (first match wins). */
const SPENT_ON: [string, RegExp][] = [
  ['electricity', /\b(IESCO|LESCO|FESCO|GEPCO|MEPCO|PESCO|HESCO|SEPCO|QESCO|TESCO|K-?ELECTRIC|ELECTRICITY)\b/i],
  ['gas', /\b(SNGPL|SSGC|SUI\s+GAS|GAS\s+BILL)\b/i],
  ['water', /\b(WASA|WATER\s+(BILL|BOARD|CHARGES))\b/i],
  ['telephone', /\b(PTCL|NAYATEL|STORM\s*FIBER|WATEEN|JAZZ|ZONG|TELENOR|UFONE|INTERNET|BROADBAND|TOP\s*-?\s*UP|MOBILE\s+LOAD|RECHARGE)\b/i],
  ['education', /\b(SCHOOL|COLLEGE|UNIVERSITY|TUITION|BEACONHOUSE)\b/i],
  ['medical', /\b(HOSPITAL|CLINIC|PHARMACY|MEDICAL|LABORATORY|CHUGHTAI)\b/i],
  ['vehicle', /\b(PSO|SHELL|TOTAL\s+PARCO|ATTOCK\s+PETROLEUM|PETROLEUM|PETROL|FUEL|CNG|TOKEN\s+TAX|HASCOL|BYCO|GAS\s+STATION|FILLING\s+STATION|SERVICE\s+STATION|PUMP)\b/i],
  ['travel', /\b(PIA|AIRBLUE|SERENE\s+AIR|AIR\s*SIAL|DAEWOO|CAREEM|UBER|INDRIVE|BOOKME)\b/i],
  ['club', /\bCLUB\b/i],
];

/** The expense head a bank line's payee belongs to, if it names one. */
export function expenseHeadOf(narration: string): string | undefined {
  return SPENT_ON.find(([, re]) => re.test(narration))?.[0];
}

export interface Item { name: string; head: string; opening: number; closing: number }
export interface NisaabInput {
  accounts: { account_id: string; opening_balance: number; closing_balance: number }[];
  cash: { opening: number; closing: number };
  assets: Item[];
  liabilities: Item[];
  reconciliation: { gap: number; inflows_by_category: Record<string, number>; outflows_by_category: Record<string, number> };
  /** The spending postings (category as answered): those naming a payee move from "other" to their head. */
  spending?: { narration: string; category: string; amount: number }[];
  /** What each bill with no company name is, by its consumer number (the user confirms Nisaab's guess). */
  billHeads?: Record<string, string>;
  /** Of the card spending, how much was fuel (the user's own figure): moved from "other" to vehicle running. */
  fuel?: number;
}

export interface Handover {
  tax_year: number;
  sentAt: string;
  wealth: { assets: Obj[]; liabilities: Obj[]; expenses: Record<string, number> };
  /** Figures Nisaab saw that belong elsewhere in the return (filled only where the user's answers open them). */
  found: Record<string, number>;
}

const r2 = (n: number) => Math.round(n * 100) / 100;

/** Build the hand-off. Refuses an unbalanced statement: only a balanced one goes to Sahara. */
export function buildHandover(n: NisaabInput, taxYear: number, sentAt = new Date().toISOString()): Handover {
  if (Math.abs(n.reconciliation.gap) >= 1) throw new Error('Only a balanced wealth statement can go to Sahara.');
  const assets: Obj[] = n.accounts.map((a) => ({ head: 'cash', description: `${a.account_id} (bank account)`,
    opening: r2(a.opening_balance), closing: r2(a.closing_balance) }));
  if (n.cash.opening || n.cash.closing) assets.push({ head: 'cash', description: 'Cash in hand', opening: r2(n.cash.opening), closing: r2(n.cash.closing) });
  for (const a of n.assets) assets.push({ head: a.head, description: a.name, opening: r2(a.opening), closing: r2(a.closing) });
  const liabilities: Obj[] = n.liabilities.map((l) => ({ head: l.head, description: l.name, opening: r2(l.opening), closing: r2(l.closing) }));

  const expenses: Record<string, number> = Object.fromEntries(EXPENSE_KEYS.map((k) => [k, 0]));
  for (const [cat, v] of Object.entries(n.reconciliation.outflows_by_category)) {
    const head = EXPENSE_OF[cat];
    if (head) expenses[head] = r2(expenses[head] + v);
  }
  for (const p of n.spending ?? []) {
    const billHead = p.category === 'utility_bill'
      ? Object.entries(n.billHeads ?? {}).find(([num, h]) => h !== 'other' && p.narration.replace(/\D/g, '').includes(num.replace(/\D/g, '')))?.[1] : undefined;
    const head = EXPENSE_OF[p.category] === 'other' && p.category !== 'cash_expense' ? expenseHeadOf(p.narration) ?? billHead : undefined;
    const move = head ? Math.min(p.amount, expenses.other) : 0;
    if (head && move > 0) { expenses[head] = r2(expenses[head] + move); expenses.other = r2(expenses.other - move); }
  }
  if (n.fuel && n.fuel > 0) {
    const move = Math.min(n.fuel, expenses.other);
    expenses.vehicle = r2(expenses.vehicle + move); expenses.other = r2(expenses.other - move);
  }
  const out = n.reconciliation.outflows_by_category, inn = n.reconciliation.inflows_by_category;
  // A refund (a returned purchase) cancels part of the spending: net it off, as Nisaab's own balance does.
  if (inn.refund) expenses.other = r2(Math.max(0, expenses.other - inn.refund));
  const found: Record<string, number> = {};
  const put = (k: string, v: number | undefined) => { if (v) found[k] = r2(v); };
  put('zakat_deducted', out.zakat);
  put('donations', out.donation);
  put('gifts_given', out.gift_given);
  put('gifts_received', inn.gift_received);
  put('remittances', inn.foreign_remittance);
  // VPS: the bank line is only an "investment", so take it from the pension account in the register (what was paid
  // in this year), never more than Nisaab saw invested.
  const vps = n.assets.filter((a) => a.head === 'investment' && /\b(vps|pension)\b/i.test(a.name))
    .reduce((t, a) => t + Math.max(0, a.closing - a.opening), 0);
  put('vps_contribution', Math.min(vps, out.investment ?? vps));
  return { tax_year: taxYear, sentAt, wealth: { assets, liabilities, expenses }, found };
}

/** Nisaab's register rows ("Plot in G-13" at the start and at the end) joined into one item per name. */
export function joinRegisters(opening: { name: string; head: string; value: string }[],
  closing: { name: string; head: string; value: string }[]): Item[] {
  const items = new Map<string, Item>();
  const take = (rows: typeof opening, side: 'opening' | 'closing') => {
    for (const r of rows) {
      const name = r.name.trim();
      if (!name || !r.value.trim()) continue;
      const key = name.toLowerCase();
      const it = items.get(key) ?? { name, head: r.head || 'other', opening: 0, closing: 0 };
      it[side] += Number(r.value.replace(/,/g, '')) || 0;
      if (r.head) it.head = r.head;
      items.set(key, it);
    }
  };
  take(opening, 'opening');
  take(closing, 'closing');
  return [...items.values()];
}

const KEY = (uid: string) => `sahara.nisaab.handover.${uid}`;

export function saveHandover(uid: string, h: Handover) {
  sessionStorage.setItem(KEY(uid), JSON.stringify(h));
}

export function loadHandover(uid: string, taxYear: number): Handover | null {
  try {
    const h = JSON.parse(sessionStorage.getItem(KEY(uid)) ?? 'null') as Handover | null;
    return h && h.tax_year === taxYear ? h : null;
  } catch {
    return null;
  }
}
