// Reading every transaction from a bank statement, and sorting it, entirely in the browser.
//
// A statement row is: date, description, an amount, and the running balance. Banks lay out the
// debit and credit columns differently, so the direction of each row is worked out from the
// running balance (balance went up = money in) rather than from the column it sits in.
//
// Sorting is plain rules on the description. Every row can be re-sorted by the user; rows the rules
// can't place, and large ones that matter for the wealth statement, are flagged for review.
// No figure here is sent anywhere until the user asks John Days to check the statement, and then
// only totals and the flagged rows (with account numbers and names removed).

import { amountsIn, findBank } from "@/lib/intake/extract/parsers";

export type Category =
  // money in
  | "salary"
  | "bank_profit"
  | "rent_received"
  | "gift_received"
  | "remittance"
  | "loan_received"
  | "asset_sale"
  | "refund"
  | "other_income"
  | "unexplained_in"
  // money out: spending, under the IRIS expense heads
  | "exp_rent"
  | "exp_rates_taxes"
  | "exp_vehicle"
  | "exp_travel"
  | "exp_electricity"
  | "exp_water"
  | "exp_gas"
  | "exp_telephone"
  | "exp_insurance_security"
  | "exp_medical"
  | "exp_education"
  | "exp_club"
  | "exp_functions"
  | "exp_annuity_insurance_other"
  | "exp_other"
  | "cash_withdrawal"
  // money out: not spending
  | "tax_paid"
  | "zakat"
  | "donation"
  | "pension"
  | "markup"
  | "asset_purchase"
  | "loan_repayment"
  | "loan_given"
  | "gift_given"
  | "unexplained_out"
  // either way
  | "own_transfer";

export const CATEGORY_LABELS: Record<Category, string> = {
  salary: "Salary",
  bank_profit: "Bank profit",
  rent_received: "Rent received",
  gift_received: "Gift received",
  remittance: "Remittance from abroad",
  loan_received: "Loan received",
  asset_sale: "Sale of an asset",
  refund: "Refund / reversal",
  other_income: "Other income",
  unexplained_in: "Not explained yet",
  exp_rent: "Rent paid",
  exp_rates_taxes: "Rates, taxes, token tax",
  exp_vehicle: "Vehicle running (fuel, repairs)",
  exp_travel: "Travelling",
  exp_electricity: "Electricity",
  exp_water: "Water",
  exp_gas: "Gas",
  exp_telephone: "Phone and internet",
  exp_insurance_security: "Asset insurance, security",
  exp_medical: "Medical",
  exp_education: "Education",
  exp_club: "Club",
  exp_functions: "Functions and gatherings",
  exp_annuity_insurance_other: "Life insurance, annuity",
  exp_other: "Household and other spending",
  cash_withdrawal: "Cash withdrawn (spent as cash)",
  tax_paid: "Tax paid (challan / PSID)",
  zakat: "Zakat deducted",
  donation: "Donation",
  pension: "Pension fund contribution",
  markup: "Markup / interest paid",
  asset_purchase: "Bought an asset",
  loan_repayment: "Loan repayment",
  loan_given: "Loan given to someone",
  gift_given: "Gift given",
  unexplained_out: "Not explained yet",
  own_transfer: "Transfer between my accounts",
};

export const IN_CATEGORIES: Category[] = [
  "salary", "bank_profit", "rent_received", "gift_received", "remittance", "loan_received", "asset_sale", "refund",
  "other_income", "own_transfer", "unexplained_in",
];
export const OUT_CATEGORIES: Category[] = [
  "exp_other", "cash_withdrawal", "exp_rent", "exp_rates_taxes", "exp_vehicle", "exp_travel", "exp_electricity",
  "exp_water", "exp_gas", "exp_telephone", "exp_insurance_security", "exp_medical", "exp_education", "exp_club",
  "exp_functions", "exp_annuity_insurance_other", "tax_paid", "zakat", "donation", "pension", "markup",
  "asset_purchase", "loan_repayment", "loan_given", "gift_given", "own_transfer", "unexplained_out",
];

export interface Transaction {
  id: string;
  account: string;
  date: string; // YYYY-MM-DD
  description: string;
  amount: number; // always positive
  direction: "in" | "out";
  balance: number;
  category: Category;
  /** Sorted by the rules (true) or by the user (false). */
  auto: boolean;
  /** Why this row needs the user's attention (empty when it doesn't). */
  flag?: string;
  /** For own transfers: the matching row in the other account. */
  pairId?: string;
}

export interface Statement {
  id: string;
  account: string; // e.g. "Meezan Bank ••6702"
  bank: string;
  fileName: string;
  from?: string;
  to?: string;
  opening: number;
  closing: number;
  transactions: Transaction[];
  warnings: string[];
}

// ───────────────────────── reading ─────────────────────────
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const LEAD_DATE =
  /^(\d{1,2})[-/. ](\d{1,2}|[A-Za-z]{3,9})[-/. ,]{1,2}(\d{2,4})\b|^([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})\b/;

function iso(y: number, m: number, d: number): string | null {
  if (m < 0 || m > 11 || d < 1 || d > 31) return null;
  return `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** A date at the start of a line, and where it ends. */
export function leadingDate(line: string): { date: string; end: number } | null {
  const m = line.match(LEAD_DATE);
  if (!m) return null;
  let y: number, mo: number, d: number;
  if (m[1]) {
    d = Number(m[1]);
    mo = /^\d+$/.test(m[2]) ? Number(m[2]) - 1 : MONTHS.indexOf(m[2].slice(0, 3).toLowerCase());
    y = Number(m[3]);
  } else {
    mo = MONTHS.indexOf(m[4].slice(0, 3).toLowerCase());
    d = Number(m[5]);
    y = Number(m[6]);
  }
  if (y < 100) y += 2000;
  const date = iso(y, mo, d);
  return date ? { date, end: m[0].length } : null;
}

const OPENING = /opening balance|balance b\/?f|brought forward|previous balance/i;
const CLOSING = /closing balance|balance c\/?f|carried forward|ending balance/i;

function maskAccount(text: string): string {
  const iban = text.match(/\bPK\d{2}\s?[A-Z]{4}((?:\s?\d){16})\b/i);
  if (iban) return "••" + iban[1].replace(/\s/g, "").slice(-4);
  const acc = text.match(/(?:account|a\/c)\s*(?:no\.?|number|#)?\s*[:\-]?\s*([\d][\d -]{6,22}\d)/i);
  return acc ? "••" + acc[1].replace(/\D/g, "").slice(-4) : "";
}

let seq = 0;
const nextId = () => `t${Date.now().toString(36)}${(seq++).toString(36)}`;

/** Every transaction in a statement's text, with its direction worked out from the running balance. */
export function readStatement(text: string, fileName: string): Statement {
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.replace(/\s+/g, " ").trim())
    .filter(Boolean);
  const bank = findBank(text)?.value ?? "Bank";
  const account = `${bank} ${maskAccount(text)}`.trim();
  const warnings: string[] = [];

  let opening: number | null = null;
  let closingLine: number | null = null;
  let prev: number | null = null;
  const txns: Transaction[] = [];

  for (const line of lines) {
    const lead = leadingDate(line);
    const nums = amountsIn(lead ? line.slice(lead.end) : line).map(Number);
    if (OPENING.test(line) && nums.length) {
      opening = opening ?? nums[nums.length - 1];
      prev = prev ?? opening;
      continue;
    }
    if (CLOSING.test(line) && nums.length) {
      closingLine = nums[nums.length - 1];
      continue;
    }
    if (!lead) {
      // a wrapped description line: add it to the row above
      if (txns.length && !nums.length && line.length < 80) txns[txns.length - 1].description += " " + line;
      continue;
    }
    if (nums.length < 2) continue;
    const balance = nums[nums.length - 1];
    const amount = Math.abs(nums[nums.length - 2]);
    if (!amount) continue;
    let direction: "in" | "out";
    if (prev !== null && Math.abs(prev + amount - balance) < 1) direction = "in";
    else if (prev !== null && Math.abs(prev - amount - balance) < 1) direction = "out";
    else direction = /\bcr\b|credit|deposit|received/i.test(line) ? "in" : "out";
    if (prev === null) opening = direction === "in" ? balance - amount : balance + amount;
    prev = balance;
    const description = line
      .slice(lead.end)
      .replace(/\(?-?\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?\)?|\b\d+\.\d{2}\b/g, " ")
      .replace(/\b(?:dr|cr)\b/gi, " ")
      .replace(/\s+/g, " ")
      .trim();
    txns.push({
      id: nextId(), account, date: lead.date, description, amount, direction, balance,
      category: "unexplained_in", auto: true,
    });
  }

  const closing = closingLine ?? (txns.length ? txns[txns.length - 1].balance : opening ?? 0);
  if (!txns.length) warnings.push("No transactions could be read from this statement. Check it's the full statement, not a summary.");
  const from = txns[0]?.date;
  const to = txns[txns.length - 1]?.date;
  if (from && from > "2025-07-07") warnings.push("This statement starts after 1 July 2025, so money in or out before that is missing.");
  if (to && to < "2026-06-20") warnings.push("This statement ends before 30 June 2026, so the year-end balance may be wrong.");
  if (closingLine !== null && txns.length && Math.abs(closingLine - txns[txns.length - 1].balance) > 1) {
    warnings.push("The closing balance printed on the statement doesn't match the last row, so some rows may not have been read.");
  }

  return {
    id: nextId(), account, bank, fileName, from, to,
    opening: opening ?? 0, closing,
    transactions: txns.map((t) => ({ ...t, ...classify(t) })),
    warnings,
  };
}

// ───────────────────────── sorting ─────────────────────────
type Rule = [RegExp, Category];

const IN_RULES: Rule[] = [
  [/salary|payroll|\bsal\b|pay ?roll|wages/i, "salary"],
  [/profit|interest|return on|markup credit|dividend/i, "bank_profit"],
  [/\brent\b|tenant/i, "rent_received"],
  [/home remittance|remittance|western union|moneygram|\brda\b|roshan digital|swift|inward/i, "remittance"],
  [/loan disburs|financing disburs|loan credit/i, "loan_received"],
  [/refund|reversal|reversed|cashback/i, "refund"],
];

const OUT_RULES: Rule[] = [
  [/zakat/i, "zakat"],
  [/\batm\b|cash withdrawal|cash wdl|cash w\/d|cash with/i, "cash_withdrawal"],
  [/\bwht\b|withholding|income tax|\bfbr\b|psid|\bcpr\b|challan/i, "tax_paid"],
  [/k-?electric|lesco|iesco|fesco|mepco|gepco|pesco|hesco|qesco|sepco|tesco|wapda|electric/i, "exp_electricity"],
  [/sngpl|ssgc|sui gas|\bgas bill/i, "exp_gas"],
  [/wasa|kwsc|water/i, "exp_water"],
  [/ptcl|jazz|zong|telenor|ufone|mobilink|nayatel|storm ?fiber|wateen|internet|broadband|top ?up|recharge|mobile bill/i, "exp_telephone"],
  [/school|university|college|academy|tuition|beaconhouse|city school|lums|nust|fast\b/i, "exp_education"],
  [/hospital|clinic|pharmac|medical|\blab\b|chughtai|shaukat khanum hosp|aga khan|doctor/i, "exp_medical"],
  [/edhi|shaukat khanum|sktm|akhuwat|saylani|charity|donation|welfare|trust\b|zakat foundation/i, "donation"],
  [/pension fund|\bvps\b|voluntary pension/i, "pension"],
  [/life (?:insurance|assurance)|state life|efu life|jubilee life|adamjee life/i, "exp_annuity_insurance_other"],
  [/insurance|takaful|\befu\b|jubilee|adamjee|\btpl\b|security services/i, "exp_insurance_security"],
  [/markup|interest charged|finance charge/i, "markup"],
  [/loan repay|installment|instalment|\bemi\b|financing repay|car finance|auto loan/i, "loan_repayment"],
  [/excise|token tax|property tax|\bcess\b/i, "exp_rates_taxes"],
  [/\bpso\b|shell|total parco|attock petrol|\bfuel|petrol|cng\b|m-?tag|motorway|toll|car wash|auto (?:workshop|repair)/i, "exp_vehicle"],
  [/careem|uber|indrive|bykea|airline|\bpia\b|airblue|serene|fly ?jinnah|travel|booking\.com|hotel|daewoo|railway/i, "exp_travel"],
  [/club|gymkhana|\bgym\b|fitness/i, "exp_club"],
  [/wedding|marquee|banquet|caterer|catering|event/i, "exp_functions"],
  [/\brent\b|landlord/i, "exp_rent"],
  [/\bpos\b|purchase|daraz|imtiaz|metro\b|carrefour|al-?fatah|chase ?up|naheed|restaurant|foodpanda|cafe|store|mart\b|bakery|grocery|pharmacy/i, "exp_other"],
];

const TRANSFER = /ibft|transfer|funds? tr|\bft\b|raast|\btrf\b|own account|self/i;
export const LARGE_IN = 100_000;
export const LARGE_OUT = 300_000;
export const REVIEW_TRANSFER = 50_000;

/** Sort one row by its description. */
export function classify(t: Pick<Transaction, "description" | "direction" | "amount">): {
  category: Category;
  flag?: string;
  auto: boolean;
} {
  const d = t.description;
  const rules = t.direction === "in" ? IN_RULES : OUT_RULES;
  for (const [re, cat] of rules) {
    if (re.test(d)) {
      if (cat === "loan_repayment") return { category: cat, auto: true, flag: "Is part of this markup (interest)? Markup is spending; the rest repays the loan." };
      if (cat === "remittance" && t.amount >= LARGE_IN)
        return { category: cat, auto: true, flag: "Keep the bank's certificate for this remittance (s.111(4))." };
      return { category: cat, auto: true };
    }
  }
  if (TRANSFER.test(d)) {
    if (t.direction === "in")
      return t.amount >= REVIEW_TRANSFER
        ? { category: "unexplained_in", auto: true, flag: "Money received by transfer: from whom, and why? (gift, loan, sale, your own account)" }
        : { category: "other_income", auto: true };
    return t.amount >= REVIEW_TRANSFER
      ? { category: "unexplained_out", auto: true, flag: "Money sent by transfer: to whom, and why? (spending, gift, loan given, purchase, your own account)" }
      : { category: "exp_other", auto: true };
  }
  if (t.direction === "in") {
    return t.amount >= LARGE_IN
      ? { category: "unexplained_in", auto: true, flag: "A large amount came in. Where did it come from?" }
      : { category: "other_income", auto: true };
  }
  return t.amount >= LARGE_OUT
    ? { category: "unexplained_out", auto: true, flag: "A large payment. Was it a purchase of an asset (plot, car, gold), a gift, a loan given, or spending?" }
    : { category: "exp_other", auto: true };
}

/** Transfers between the user's own uploaded accounts: same amount out of one and into another within 3 days. */
export function pairOwnTransfers(statements: Statement[]): Statement[] {
  const all = statements.flatMap((s) => s.transactions);
  const used = new Set<string>();
  const pairs = new Map<string, string>();
  for (const out of all.filter((t) => t.direction === "out")) {
    const match = all.find(
      (t) =>
        t.direction === "in" &&
        t.account !== out.account &&
        !used.has(t.id) &&
        Math.abs(t.amount - out.amount) < 1 &&
        Math.abs(Date.parse(t.date) - Date.parse(out.date)) <= 3 * 864e5
    );
    if (match) {
      used.add(match.id);
      pairs.set(out.id, match.id);
      pairs.set(match.id, out.id);
    }
  }
  return statements.map((s) => ({
    ...s,
    transactions: s.transactions.map((t) =>
      pairs.has(t.id) && t.auto ? { ...t, category: "own_transfer", flag: undefined, pairId: pairs.get(t.id) } : t
    ),
  }));
}

/** Change a row's category (by the user). */
export function recategorize(statements: Statement[], id: string, category: Category): Statement[] {
  return statements.map((s) => ({
    ...s,
    transactions: s.transactions.map((t) => (t.id === id ? { ...t, category, auto: false, flag: undefined } : t)),
  }));
}

export function totalsByCategory(statements: Statement[]): Partial<Record<Category, number>> {
  const out: Partial<Record<Category, number>> = {};
  for (const t of statements.flatMap((s) => s.transactions)) {
    if (t.category === "own_transfer" && t.pairId) continue; // both sides uploaded: cancels out
    const key: Category = t.category === "own_transfer" ? (t.direction === "in" ? "unexplained_in" : "unexplained_out") : t.category;
    out[key] = (out[key] ?? 0) + t.amount;
  }
  return out;
}

/** Rows that still need the user: flagged rows, and transfers to "own accounts" that aren't uploaded. */
export function needsReview(statements: Statement[]): Transaction[] {
  return statements
    .flatMap((s) => s.transactions)
    .filter((t) => t.flag || t.category === "unexplained_in" || t.category === "unexplained_out" || (t.category === "own_transfer" && !t.pairId));
}

/** Descriptions with account numbers, CNICs and long numbers removed (before anything leaves the browser). */
export function redactDescription(d: string): string {
  return d
    .replace(/\bPK\d{2}\s?[A-Z]{4}(?:\s?\d){16}\b/gi, "[IBAN]")
    .replace(/\b\d{5}-?\d{7}-?\d\b/g, "[CNIC]")
    .replace(/\b03\d{2}-?\d{7}\b/g, "[PHONE]")
    .replace(/\d{6,}/g, "[NUMBER]")
    .slice(0, 80);
}
