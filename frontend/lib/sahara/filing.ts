// FILE: frontend/lib/sahara/filing.ts | SAHARA'S FILING LOGIC: QUESTIONS, UPLOAD SLOTS AND THE DRAFT RETURN
// Plain functions with no browser or network code, so they can be tested on their own (tests/sahara.test.mjs).
// Scope: tax year 2027 (1 July 2026 – 30 June 2027), salaried people and small business owners only.

export type Answers = Record<string, string>;

export interface Question {
  id: string;
  ask: string;
  why: string; // shown under the question: why Sahara needs to know
  kind: 'choice' | 'yesno' | 'amount';
  options?: { value: string; label: string }[];
  showIf?: (a: Answers) => boolean;
}

const yes = (a: Answers, id: string) => a[id] === 'yes';

export const QUESTIONS: Question[] = [
  { id: 'kind', kind: 'choice', ask: 'Are you salaried, or do you run a small business?',
    why: 'Salaried people and business owners are taxed on different rate tables and need different documents.',
    options: [{ value: 'salaried', label: 'Salaried' }, { value: 'business', label: 'I run a small business' }] },
  { id: 'employers', kind: 'choice', showIf: (a) => a.kind === 'salaried',
    ask: 'How many employers paid you a salary between 1 July 2026 and 30 June 2027?',
    why: 'Each employer gives you a salary certificate showing your pay and the tax they already deducted (section 149). That tax counts towards your bill.',
    options: [{ value: '1', label: 'One' }, { value: '2', label: 'Two' }, { value: '3', label: 'Three' }] },
  { id: 'profit', kind: 'amount', showIf: (a) => a.kind === 'business',
    ask: "What was your business's net profit for the year (income minus business expenses), in rupees?",
    why: 'Your tax is worked out on this profit. Your accounts or accountant can tell you; you can change it later.' },
  { id: 'bank_profit', kind: 'yesno', ask: 'Did any of your bank accounts pay you profit (a savings account or term deposit)?',
    why: 'The bank deducted tax on that profit (section 151) and may have deducted Zakat. Both belong in your return.' },
  { id: 'phone', kind: 'yesno', ask: 'Do you have a mobile or internet connection in your own name?',
    why: 'The company collects advance income tax with your bills (section 236). You can claim it; their yearly tax certificate shows the total.' },
  { id: 'electricity', kind: 'yesno', ask: 'Is the electricity bill for your home in your own name?',
    why: 'Income tax is collected on larger electricity bills (section 235) and can be claimed against your tax.' },
  { id: 'vehicle', kind: 'yesno', ask: 'Do you own a car or motorbike registered in your name?',
    why: 'Advance tax is collected with the token tax (section 234). You can claim it.' },
  { id: 'vps', kind: 'yesno', ask: 'Did you put money into a voluntary pension fund (VPS) this year?',
    why: 'Pension contributions earn a tax credit (section 63), up to 20% of your taxable income.' },
  { id: 'donation', kind: 'yesno', ask: 'Did you donate to an approved charity this year, with a receipt?',
    why: 'Donations to approved organisations earn a tax credit (section 61), up to 30% of your taxable income.' },
  { id: 'paid_tax', kind: 'yesno', ask: 'Did you pay any income tax yourself to FBR this year (with a CPR or PSID)?',
    why: 'Tax you paid in advance counts against your bill.' },
  { id: 'dividends', kind: 'yesno', ask: 'Did you receive dividends or mutual-fund profit?',
    why: 'Tax is deducted on them (section 150) and they are taxed separately from your salary or business.' },
];

/** The next unanswered question that applies, or null when the interview is complete. */
export function nextQuestion(a: Answers): Question | null {
  return QUESTIONS.find((q) => (!q.showIf || q.showIf(a)) && !(q.id in a)) ?? null;
}

/** Answers that no longer apply (e.g. after changing "salaried" to "business") are dropped. */
export function cleanAnswers(a: Answers): Answers {
  const out: Answers = {};
  for (const q of QUESTIONS) if (q.id in a && (!q.showIf || q.showIf(out))) out[q.id] = a[q.id];
  return out;
}

export interface Slot {
  id: string;
  docType: string; // the type sent to the reader, so it reads exactly this document's fields
  title: string;
  why: string;
  many?: boolean; // several documents can go in this slot (e.g. one per month)
}

export function slotsFor(a: Answers): Slot[] {
  const s: Slot[] = [];
  if (a.kind === 'salaried') {
    const n = Math.max(1, Math.min(3, Number(a.employers) || 1));
    for (let i = 1; i <= n; i++) {
      s.push({ id: `salary_${i}`, docType: 'salary_certificate', title: n > 1 ? `Salary certificate from employer ${i}` : 'Salary certificate',
        why: 'Your yearly pay and the tax your employer deducted.' });
    }
  }
  if (yes(a, 'bank_profit')) s.push({ id: 'bank', docType: 'bank_tax_certificate', many: true, title: 'Bank profit / tax certificate',
    why: 'Profit paid, tax deducted on it, and Zakat. One per bank.' });
  if (yes(a, 'phone')) s.push({ id: 'phone', docType: 'wht_certificate', many: true, title: 'Mobile / internet tax certificate',
    why: "Your telecom company's yearly certificate of tax collected (section 236). In the app or on their website." });
  if (yes(a, 'electricity')) s.push({ id: 'electricity', docType: 'electricity_bill', many: true, title: 'Electricity bills',
    why: 'Each month that shows income tax. Add as many months as you have.' });
  if (yes(a, 'vehicle')) s.push({ id: 'vehicle', docType: 'token_tax_receipt', many: true, title: 'Vehicle token tax receipt',
    why: 'The advance income tax paid with your token tax.' });
  if (yes(a, 'vps')) s.push({ id: 'vps', docType: 'insurance_certificate', many: true, title: 'Pension fund (VPS) contribution certificate',
    why: 'What you contributed this year, for the section 63 credit.' });
  if (yes(a, 'donation')) s.push({ id: 'donation', docType: 'donation_receipt', many: true, title: 'Donation receipts',
    why: 'Approved organisations only, for the section 61 credit.' });
  if (yes(a, 'paid_tax')) s.push({ id: 'paid', docType: 'tax_payment_receipt', many: true, title: 'Tax payment receipts (CPR / PSID)',
    why: 'Tax you paid to FBR yourself.' });
  if (yes(a, 'dividends')) s.push({ id: 'dividends', docType: 'dividend_certificate', many: true, title: 'Dividend / mutual fund certificates',
    why: 'Dividends and the tax deducted on them.' });
  return s;
}

/** A document the user added to a slot: the values they confirmed (the reader's values, possibly corrected). */
export interface Doc { name: string; fields: Record<string, string>; confirmed: boolean }
export type Board = Record<string, Doc[]>;

/** "Rs. 1,234.50/-" -> 1234.5; anything that isn't a plain amount -> 0. */
export function amountOf(s: string | undefined): number {
  if (!s) return 0;
  const t = s.replace(/^(rs\.?|pkr)\s*/i, '').replace(/\/-\s*$/, '').replace(/,/g, '').trim();
  return /^\d+(\.\d+)?$/.test(t) ? Number(t) : 0;
}

const sum = (docs: Doc[] | undefined, field: string) =>
  (docs ?? []).filter((d) => d.confirmed).reduce((n, d) => n + amountOf(d.fields[field]), 0);

export interface TaxLine { label: string; amount: number; ref: string }

/** What goes into the tax calculation (services/planner /tax), worked out from the answers and confirmed documents. */
export interface DraftInputs {
  kind: 'salaried' | 'business';
  income: number;
  incomeLines: TaxLine[]; // how the income figure was reached
  zakat: number;
  vps: number;
  donation: number;
  adjustable: TaxLine[]; // tax already deducted or paid that counts against the bill
  separate: TaxLine[]; // income taxed separately at source (shown, not added to the slab income)
  missing: string[]; // slots with no confirmed document
}

/** Salary that counts as income: gross pay less the medical allowance that is exempt (up to 10% of basic pay). */
export function taxableSalary(f: Record<string, string>): { amount: number; exemptMedical: number } {
  const gross = amountOf(f.GROSS), basic = amountOf(f.BASIC), medical = amountOf(f.MEDICAL);
  const exemptMedical = basic > 0 ? Math.min(medical, 0.1 * basic) : 0;
  return { amount: Math.max(0, gross - exemptMedical), exemptMedical };
}

export function draftInputs(a: Answers, board: Board): DraftInputs {
  const slots = slotsFor(a);
  const kind = a.kind === 'business' ? 'business' : 'salaried';
  const incomeLines: TaxLine[] = [];
  const adjustable: TaxLine[] = [];
  const separate: TaxLine[] = [];
  let income = 0;

  if (kind === 'salaried') {
    for (const slot of slots.filter((s) => s.docType === 'salary_certificate')) {
      for (const d of (board[slot.id] ?? []).filter((x) => x.confirmed)) {
        const { amount, exemptMedical } = taxableSalary(d.fields);
        income += amount;
        const who = d.fields.ISSUER || slot.title;
        incomeLines.push({ label: `Salary from ${who}`, amount: amountOf(d.fields.GROSS), ref: 's.12' });
        if (exemptMedical) incomeLines.push({ label: 'Less exempt medical allowance (up to 10% of basic pay)', amount: -exemptMedical, ref: 'Second Schedule, Part I, cl.(139)' });
        const tax = amountOf(d.fields.TAX);
        if (tax) adjustable.push({ label: `Tax deducted from salary by ${who}`, amount: tax, ref: 's.149' });
      }
    }
  } else {
    income = amountOf(a.profit);
    incomeLines.push({ label: 'Net business profit (as you entered it)', amount: income, ref: 's.18' });
  }

  const add = (slotId: string, label: (d: Doc) => string, ref: (d: Doc) => string, field = 'TAX') => {
    for (const d of (board[slotId] ?? []).filter((x) => x.confirmed)) {
      const v = amountOf(d.fields[field]);
      if (v) adjustable.push({ label: label(d), amount: v, ref: ref(d) });
    }
  };
  add('phone', (d) => `Advance tax on phone / internet (${d.fields.ISSUER || 'telecom'})`, (d) => `s.${d.fields.SECTION || '236'}`);
  add('electricity', (d) => `Income tax on electricity bill ${d.fields.PERIOD || ''}`.trim(), () => 's.235');
  add('vehicle', () => 'Advance tax with vehicle token tax', () => 's.234');
  add('paid', (d) => `Tax paid to FBR${d.fields.REF ? ` (${d.fields.REF})` : ''}`, (d) => (d.fields.SECTION ? `s.${d.fields.SECTION}` : 'paid'));

  for (const d of (board.bank ?? []).filter((x) => x.confirmed)) {
    const profit = amountOf(d.fields.PROFIT), tax = amountOf(d.fields.TAX);
    if (profit || tax) separate.push({ label: `Bank profit from ${d.fields.ISSUER || 'bank'} (tax deducted: Rs ${tax.toLocaleString('en-PK')})`, amount: profit, ref: 's.151' });
  }
  for (const d of (board.dividends ?? []).filter((x) => x.confirmed)) {
    const amt = amountOf(d.fields.AMOUNT), tax = amountOf(d.fields.TAX);
    if (amt || tax) separate.push({ label: `Dividend from ${d.fields.ISSUER || 'company / fund'} (tax deducted: Rs ${tax.toLocaleString('en-PK')})`, amount: amt, ref: 's.150' });
  }

  return {
    kind, income, incomeLines, adjustable, separate,
    zakat: sum(board.bank, 'ZAKAT') + sum(board.dividends, 'ZAKAT'),
    vps: sum(board.vps, 'AMOUNT'),
    donation: sum(board.donation, 'AMOUNT'),
    missing: slots.filter((s) => !(board[s.id] ?? []).some((d) => d.confirmed)).map((s) => s.title),
  };
}

/** The bottom line: tax on the slab income (from /tax) less what was already deducted or paid. */
export function bottomLine(totalTax: number, inputs: DraftInputs): { alreadyPaid: number; payable: number; refund: number } {
  const alreadyPaid = inputs.adjustable.reduce((n, l) => n + l.amount, 0);
  const diff = Math.round((totalTax - alreadyPaid) * 100) / 100;
  return { alreadyPaid, payable: Math.max(0, diff), refund: Math.max(0, -diff) };
}
