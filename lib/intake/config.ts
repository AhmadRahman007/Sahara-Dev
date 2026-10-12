// SAHARA intake questionnaire — proof-of-concept scope.
// Target: a single, resident, working person with one employer all year,
// income only from salary and bank profit, who may own property or a vehicle.
// Tax Year 2026 = 1 July 2025 to 30 June 2026.
//
// Everything the questionnaire asks lives in this file. To add, remove or
// reword a question, a document or a field, edit it here; the pages read from it.

export const TAX_YEAR_LABEL = "Tax Year 2026 (1 July 2025 – 30 June 2026)";

// ───────────────────────── Screening questions ─────────────────────────

export type Answer = "yes" | "no";

export type QuestionId = "P1" | "P2" | "P3" | "P4" | "P5" | "P6" | "P7" | "P8" | "P9";

export type Answers = Partial<Record<QuestionId, Answer>>;

export interface ScreeningQuestion {
  id: QuestionId;
  text: string;
  help?: string;
  /** If the user gives this answer, they are outside the PoC scope. */
  outOfScopeIf?: Answer;
  outOfScopeReason?: string;
  /** Only ask this question when the condition holds. */
  showIf?: (a: Answers) => boolean;
}

export const SCREENING_QUESTIONS: ScreeningQuestion[] = [
  {
    id: "P1",
    text: "Did you live in Pakistan for 183 days or more between 1 July 2025 and 30 June 2026?",
    outOfScopeIf: "no",
    outOfScopeReason: "Non-residents follow different rules.",
  },
  {
    id: "P2",
    text: "Are you single, with no children or other dependants?",
    outOfScopeIf: "no",
    outOfScopeReason: "Returns for married people and families aren't supported yet.",
  },
  {
    id: "P3",
    text: "Are you retired, or did you receive a pension during the year?",
    outOfScopeIf: "yes",
    outOfScopeReason: "Pension income isn't supported yet.",
  },
  {
    id: "P4",
    text: "Did you work for one employer for the whole year, and did they deduct tax from your salary?",
    help: "Answer No if you changed jobs, had two jobs, or your employer paid you without deducting tax.",
    outOfScopeIf: "no",
    outOfScopeReason: "More than one employer, or salary without tax deducted, isn't supported yet.",
  },
  {
    id: "P5",
    text: "Was your only income your salary and profit on your bank account?",
    help: "Answer No if you earned rent, freelance or side income, dividends, or any income from abroad.",
    outOfScopeIf: "no",
    outOfScopeReason: "Income other than salary and bank profit isn't supported yet.",
  },
  {
    id: "P6",
    text: "Did you file an income tax return last year?",
  },
  {
    id: "P7",
    text: "Do you own any property — a plot, house, flat, shop or land?",
    help: "Include property owned jointly with family.",
  },
  {
    id: "P8",
    text: "Do you own a car, motorcycle or other vehicle?",
  },
  {
    id: "P9",
    text: "Did you buy any of that property or a vehicle between 1 July 2025 and 30 June 2026?",
    showIf: (a) => a.P7 === "yes" || a.P8 === "yes",
  },
];

// ───────────────────────── Sections ─────────────────────────

export type SectionId = "you" | "salary" | "bank" | "assets" | "expenses";

export interface Section {
  id: SectionId;
  title: string;
  description: string;
}

export const SECTIONS: Section[] = [
  { id: "you", title: "You", description: "Your identity and last year's filing." },
  { id: "salary", title: "Salary", description: "What your employer paid you and the tax they deducted." },
  { id: "bank", title: "Bank accounts", description: "Balances, profit and tax deducted by your bank." },
  { id: "assets", title: "Property and vehicles", description: "What you own, and how anything new was paid for." },
  { id: "expenses", title: "Household expenses", description: "What you spent during the year." },
];

// ───────────────────────── Fill-in inputs ─────────────────────────

export type InputType = "text" | "amount" | "number" | "date" | "select" | "email" | "tel";

export interface InputDef {
  key: string;
  label: string;
  type: InputType;
  required?: boolean;
  options?: string[];
  placeholder?: string;
  hint?: string;
  /** Pre-filled value for a new row. */
  defaultValue?: string;
}

// ───────────────────────── Document readers ─────────────────────────

/** Which reader pulls figures out of an uploaded document. */
export type ExtractorId =
  | "salary-certificate"
  | "bank-statement"
  | "bank-tax-certificate"
  | "wealth-statement"
  | "attach-only";

const PDF_OR_IMAGE = "application/pdf,.pdf,image/*";
const PDF_IMAGE_OR_SHEET = "application/pdf,.pdf,image/*,.xlsx,.xls,.csv";

// ───────────────────────── Checklist items ─────────────────────────

interface BaseItem {
  id: string;
  section: SectionId;
  label: string;
  detail: string;
  showIf?: (a: Answers) => boolean;
}

export interface UploadItem extends BaseItem {
  kind: "upload";
  extractor: ExtractorId;
  accept: string;
  /** More than one file allowed (e.g. one statement per bank account). */
  multiple?: boolean;
  addLabel?: string;
}

export interface FieldItem extends BaseItem {
  kind: "field";
  inputs: InputDef[];
  /** The user can add several rows (e.g. one per property). */
  repeatable?: boolean;
  addLabel?: string;
  /** Filled from the signup profile instead of typed. */
  prefill?: "profile";
}

export type ChecklistItem = UploadItem | FieldItem;

export const CHECKLIST_ITEMS: ChecklistItem[] = [
  // ── You ──
  {
    id: "identity",
    section: "you",
    kind: "field",
    label: "Name and CNIC",
    detail: "Taken from your account. Your CNIC is your tax number.",
    prefill: "profile",
    inputs: [
      { key: "name", label: "Full name (as on CNIC)", type: "text", required: true },
      { key: "cnic", label: "CNIC number", type: "text", required: true, placeholder: "xxxxx-xxxxxxx-x" },
    ],
  },
  {
    id: "last-wealth-statement",
    section: "you",
    kind: "upload",
    label: "Last year's wealth statement",
    detail: "This year's opening figures must match last year's closing figures. Download it from IRIS as a PDF.",
    extractor: "wealth-statement",
    accept: PDF_OR_IMAGE,
    showIf: (a) => a.P6 === "yes",
  },
  {
    id: "iris-registration",
    section: "you",
    kind: "field",
    label: "Registration details",
    detail: "Needed to register you on IRIS. The mobile number must be registered in your own name.",
    showIf: (a) => a.P6 === "no",
    inputs: [
      { key: "mobile", label: "Mobile number", type: "tel", required: true, placeholder: "03xx-xxxxxxx" },
      { key: "email", label: "Email address", type: "email", required: true },
      { key: "address", label: "Home address", type: "text", required: true },
    ],
  },

  // ── Salary ──
  {
    id: "salary-certificate",
    section: "salary",
    kind: "upload",
    label: "Annual salary certificate",
    detail: "From your employer, covering July 2025 to June 2026. It shows your gross salary, the tax deducted and the employer's NTN.",
    extractor: "salary-certificate",
    accept: PDF_OR_IMAGE,
  },
  {
    id: "salary-breakdown",
    section: "salary",
    kind: "field",
    label: "Salary breakdown for the year",
    detail: "Annual totals, usually printed on the salary certificate. Leave a box empty if it doesn't apply.",
    inputs: [
      { key: "basic", label: "Basic salary (PKR)", type: "amount", required: true },
      { key: "houseRent", label: "House rent allowance (PKR)", type: "amount" },
      { key: "medical", label: "Medical allowance (PKR)", type: "amount" },
      { key: "otherAllowances", label: "Other allowances (PKR)", type: "amount" },
      { key: "bonus", label: "Bonus (PKR)", type: "amount" },
    ],
  },

  // ── Bank ──
  {
    id: "bank-statements",
    section: "bank",
    kind: "upload",
    label: "Bank statement for each account",
    detail: "1 July 2025 to 30 June 2026, one per account, including wallets such as JazzCash and Easypaisa. Download the PDF from your bank's app.",
    extractor: "bank-statement",
    accept: PDF_IMAGE_OR_SHEET,
    multiple: true,
    addLabel: "Add another account",
  },
  {
    id: "bank-tax-certificate",
    section: "bank",
    kind: "upload",
    label: "Bank's annual tax certificate",
    detail: "Shows profit paid, tax deducted on it and any Zakat deducted. One per bank; available from your bank or its app.",
    extractor: "bank-tax-certificate",
    accept: PDF_OR_IMAGE,
    multiple: true,
    addLabel: "Add another bank",
  },
  {
    id: "cash-in-hand",
    section: "bank",
    kind: "field",
    label: "Cash in hand on 30 June 2026",
    detail: "Cash you held at home or with you on that date. Enter 0 if none.",
    inputs: [{ key: "amount", label: "Cash in hand (PKR)", type: "amount", required: true }],
  },

  // ── Property and vehicles ──
  {
    id: "property-details",
    section: "assets",
    kind: "field",
    label: "Details of each property",
    detail: "Add one entry per property. Cost includes registry, stamp duty and transfer charges.",
    showIf: (a) => a.P7 === "yes",
    repeatable: true,
    addLabel: "Add another property",
    inputs: [
      { key: "type", label: "Type", type: "select", required: true, options: ["Plot", "House", "Flat", "Shop", "Agricultural land"] },
      { key: "location", label: "Location (area, city)", type: "text", required: true },
      { key: "size", label: "Size", type: "number", required: true },
      { key: "unit", label: "Unit", type: "select", required: true, options: ["Marla", "Kanal", "Sq yd", "Sq ft", "Acre"] },
      { key: "share", label: "Your share (%)", type: "number", required: true, defaultValue: "100" },
      { key: "acquiredHow", label: "How you got it", type: "select", required: true, options: ["Purchased", "Gift", "Inheritance"] },
      { key: "acquiredOn", label: "Date acquired", type: "date", required: true },
      { key: "cost", label: "Cost (PKR)", type: "amount", required: true, hint: "Purchase price plus charges. For a gift or inheritance, the value on the transfer documents." },
    ],
  },
  {
    id: "property-documents",
    section: "assets",
    kind: "upload",
    label: "Property ownership documents",
    detail: "Transfer deed, registry or allotment letter, one per property. Kept as a record; the details come from the form above.",
    extractor: "attach-only",
    accept: PDF_OR_IMAGE,
    multiple: true,
    addLabel: "Add another document",
    showIf: (a) => a.P7 === "yes",
  },
  {
    id: "vehicle-details",
    section: "assets",
    kind: "field",
    label: "Details of each vehicle",
    detail: "Add one entry per vehicle.",
    showIf: (a) => a.P8 === "yes",
    repeatable: true,
    addLabel: "Add another vehicle",
    inputs: [
      { key: "type", label: "Type", type: "select", required: true, options: ["Car", "Motorcycle", "Other"] },
      { key: "makeModel", label: "Make and model", type: "text", required: true, placeholder: "e.g. Suzuki Alto" },
      { key: "year", label: "Model year", type: "number", required: true },
      { key: "engineCc", label: "Engine (cc)", type: "number", required: true },
      { key: "registration", label: "Registration number", type: "text", required: true },
      { key: "acquiredOn", label: "Date acquired", type: "date", required: true },
      { key: "cost", label: "Cost (PKR)", type: "amount", required: true },
    ],
  },
  {
    id: "vehicle-documents",
    section: "assets",
    kind: "upload",
    label: "Vehicle registration book",
    detail: "One per vehicle; add the purchase invoice for any vehicle bought this year. Kept as a record.",
    extractor: "attach-only",
    accept: PDF_OR_IMAGE,
    multiple: true,
    addLabel: "Add another document",
    showIf: (a) => a.P8 === "yes",
  },
  {
    id: "purchase-funding",
    section: "assets",
    kind: "field",
    label: "How each new purchase was paid for",
    detail: "One entry for each property or vehicle bought between 1 July 2025 and 30 June 2026.",
    showIf: (a) => a.P9 === "yes",
    repeatable: true,
    addLabel: "Add another purchase",
    inputs: [
      { key: "item", label: "What you bought", type: "text", required: true, placeholder: "e.g. 5 marla plot, Bahria Town" },
      { key: "date", label: "Date of purchase", type: "date", required: true },
      { key: "price", label: "Price (PKR)", type: "amount", required: true },
      { key: "paidFrom", label: "Mainly paid from", type: "select", required: true, options: ["My own savings", "Bank loan", "Gift from family", "A mix of these"] },
      { key: "giftAmount", label: "Amount gifted by family (PKR)", type: "amount", hint: "Leave empty if no gift." },
      { key: "giftFrom", label: "Gift given by", type: "text", placeholder: "e.g. Father" },
      { key: "loanAmount", label: "Loan amount (PKR)", type: "amount", hint: "Leave empty if no loan." },
    ],
  },
  {
    id: "purchase-documents",
    section: "assets",
    kind: "upload",
    label: "Purchase and gift proof",
    detail: "Advance tax receipts from the purchase. If family paid: a gift deed and proof of the bank transfer. Kept as a record.",
    extractor: "attach-only",
    accept: PDF_OR_IMAGE,
    multiple: true,
    addLabel: "Add another document",
    showIf: (a) => a.P9 === "yes",
  },

  // ── Household expenses ──
  {
    id: "household-expenses",
    section: "expenses",
    kind: "field",
    label: "Household expenses for the year",
    detail: "Annual totals in PKR, in the categories IRIS uses. Enter 0 where you spent nothing. If you live with your parents, include what they paid for you under the last line.",
    inputs: [
      { key: "rent", label: "Rent", type: "amount", required: true },
      { key: "vehicle", label: "Vehicle running and maintenance", type: "amount", required: true },
      { key: "travel", label: "Travel", type: "amount", required: true },
      { key: "electricity", label: "Electricity", type: "amount", required: true },
      { key: "gas", label: "Gas", type: "amount", required: true },
      { key: "water", label: "Water", type: "amount", required: true },
      { key: "telephone", label: "Telephone and internet", type: "amount", required: true },
      { key: "medical", label: "Medical", type: "amount", required: true },
      { key: "education", label: "Education", type: "amount", required: true },
      { key: "functions", label: "Functions and gatherings", type: "amount", required: true },
      { key: "donations", label: "Donations and Zakat", type: "amount", required: true },
      { key: "other", label: "Other personal and household", type: "amount", required: true },
      { key: "familyContribution", label: "Paid for you by family members", type: "amount", required: true },
    ],
  },
];

// ───────────────────────── Helpers ─────────────────────────

/** Questions to show, given the answers so far. */
export function visibleQuestions(answers: Answers): ScreeningQuestion[] {
  return SCREENING_QUESTIONS.filter((q) => !q.showIf || q.showIf(answers));
}

/** Answers that put the user outside the PoC scope. */
export function outOfScopeReasons(answers: Answers): string[] {
  return visibleQuestions(answers)
    .filter((q) => q.outOfScopeIf && answers[q.id] === q.outOfScopeIf)
    .map((q) => q.outOfScopeReason ?? "This case isn't supported yet.");
}

export function isScreeningComplete(answers: Answers): boolean {
  return visibleQuestions(answers).every((q) => answers[q.id] !== undefined);
}

/** Drop answers to questions that are no longer shown (e.g. P9 after P7 and P8 become No). */
export function pruneAnswers(answers: Answers): Answers {
  const visible = new Set(visibleQuestions(answers).map((q) => q.id));
  const pruned: Answers = {};
  for (const [id, value] of Object.entries(answers) as [QuestionId, Answer][]) {
    if (visible.has(id)) pruned[id] = value;
  }
  return pruned;
}

/** The user's personal checklist, grouped by section, empty sections removed. */
export function buildChecklist(answers: Answers): { section: Section; items: ChecklistItem[] }[] {
  return SECTIONS.map((section) => ({
    section,
    items: CHECKLIST_ITEMS.filter(
      (item) => item.section === section.id && (!item.showIf || item.showIf(answers))
    ),
  })).filter((group) => group.items.length > 0);
}

/** A blank row for a fill-in item, with any default values. */
export function emptyRow(item: FieldItem): Record<string, string> {
  const row: Record<string, string> = {};
  for (const input of item.inputs) row[input.key] = input.defaultValue ?? "";
  return row;
}
