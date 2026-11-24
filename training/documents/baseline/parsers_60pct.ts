// Pull the important figures out of a document's text.
//
// These are plain functions with no browser dependencies, so they can be
// tested on sample text. Every field the reader looks for is always returned
// (empty if not found) so the user can type in anything it missed.

import type { ExtractorId } from "../config";
import type { ExtractedField } from "../storage";

export interface FieldSpec {
  key: string;
  label: string;
  type: "amount" | "text";
  required: boolean;
}

/** The fields shown for review after each kind of document is read. */
export const EXTRACTOR_FIELDS: Record<Exclude<ExtractorId, "attach-only">, FieldSpec[]> = {
  "salary-certificate": [
    { key: "employerName", label: "Employer name", type: "text", required: true },
    { key: "employerNtn", label: "Employer NTN", type: "text", required: true },
    { key: "employeeCnic", label: "Your CNIC on the certificate", type: "text", required: false },
    { key: "period", label: "Period covered", type: "text", required: true },
    { key: "grossSalary", label: "Gross salary for the year (PKR)", type: "amount", required: true },
    { key: "basicSalary", label: "Basic salary for the year (PKR)", type: "amount", required: false },
    { key: "medicalAllowance", label: "Medical allowance for the year (PKR)", type: "amount", required: false },
    { key: "taxDeducted", label: "Tax deducted by employer (PKR)", type: "amount", required: true },
  ],
  "bank-statement": [
    { key: "bankName", label: "Bank", type: "text", required: true },
    { key: "account", label: "Account number or IBAN", type: "text", required: true },
    { key: "period", label: "Statement period", type: "text", required: true },
    { key: "openingBalance", label: "Opening balance (PKR)", type: "amount", required: false },
    { key: "closingBalance", label: "Closing balance on 30 June 2026 (PKR)", type: "amount", required: true },
  ],
  "bank-tax-certificate": [
    { key: "bankName", label: "Bank", type: "text", required: true },
    { key: "profit", label: "Profit paid during the year (PKR)", type: "amount", required: true },
    { key: "taxOnProfit", label: "Tax deducted on profit (PKR)", type: "amount", required: true },
    { key: "zakat", label: "Zakat deducted (PKR)", type: "amount", required: false },
  ],
  "wealth-statement": [
    { key: "taxYear", label: "Tax year of the statement", type: "text", required: true },
    { key: "netAssets", label: "Net assets at year end (PKR)", type: "amount", required: true },
  ],
};

export interface ParseContext {
  /** The CNIC on the user's account, to cross-check documents. */
  cnic?: string;
}

export interface ParseResult {
  fields: ExtractedField[];
  warnings: string[];
}

// ───────────────────────── Text helpers ─────────────────────────

function toLines(text: string): string[] {
  return text
    .split(/\r?\n/)
    .map((l) => l.replace(/\s+/g, " ").trim())
    .filter((l) => l.length > 0);
}

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const MONTH_WORD =
  "(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)";
// 30-06-2026 · 30/06/26 · 30-Jun-2026 · 30 June 2026 · June 30, 2026.
// Numeric dates use no spaces or commas, so runs of amounts like "500.00 477,800" are never mistaken for dates.
const DATE_TEXT =
  `(?<![\\d,.])\\d{1,2}[-/.]\\d{1,2}[-/.]\\d{2,4}(?![\\d,])` +
  `|(?<![\\d,.])\\d{1,2}[-/. ]${MONTH_WORD}\\.?[-/. ,]{1,2}\\d{2,4}(?![\\d,])` +
  `|\\b${MONTH_WORD}\\.? \\d{1,2},? \\d{4}\\b`;

/** Remove things that look like numbers but aren't money: dates, CNIC, NTN, IBAN, account numbers. */
function stripNonAmounts(line: string): string {
  return line
    .replace(/\bPK\d{2}\s?[A-Z]{4}(?:\s?\d){16}\b/gi, " ")
    .replace(/\b\d{5}-\d{7}-\d\b/g, " ")
    .replace(/\b[A-Z]?\d{6,7}-\d\b/g, " ")
    .replace(new RegExp(DATE_TEXT, "gi"), " ")
    .replace(new RegExp(`\\b${MONTH_WORD}[-' ]\\d{2}\\b`, "gi"), " ") // column headers like Jul-25
    .replace(/\b(?:u\/s|section|sec\.?)\s*\d+[A-Z]*\b/gi, " ") // "u/s 151" is a law section, not an amount
    .replace(/\b\d{4}-\d{2,4}\b/g, " ") // 2025-26
    .replace(/\b\d{9,}\b/g, " "); // long account numbers without separators
}

/** Money amounts on a line, in order, as plain digit strings (no commas). */
export function amountsIn(line: string): string[] {
  const cleaned = stripNonAmounts(line);
  const re = /\(?-?\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?\)?|\(?-?\d+(?:\.\d{1,2})?\)?/g;
  const out: string[] = [];
  for (const match of cleaned.matchAll(re)) {
    const raw = match[0];
    const negative = raw.startsWith("(") || raw.startsWith("-");
    const digits = raw.replace(/[(),\s-]/g, "");
    if (!digits) continue;
    // A bare 4-digit year is not an amount.
    if (!raw.includes(",") && !raw.includes(".") && /^(19|20)\d{2}$/.test(digits)) continue;
    // Tiny bare numbers (page numbers, serials) aren't useful amounts.
    if (!raw.includes(",") && !raw.includes(".") && digits.length < 3) continue;
    out.push(negative ? `-${digits}` : digits);
  }
  return out;
}

export interface Found {
  value: string;
  confidence: "high" | "low";
}

/**
 * Find the amount that belongs to a label. Patterns are tried in priority
 * order. On the matching line, the last amount after the label is taken (so a
 * row of monthly figures ending in a total gives the total). If the line has
 * no amount, the next line is tried, with low confidence.
 */
function findLabeledAmount(lines: string[], patterns: RegExp[], exclude?: RegExp): Found | null {
  for (const pattern of patterns) {
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const match = line.match(pattern);
      if (!match || match.index === undefined) continue;
      if (exclude && exclude.test(line)) continue;
      const after = line.slice(match.index + match[0].length);
      const sameLine = amountsIn(after);
      if (sameLine.length > 0) return { value: sameLine[sameLine.length - 1], confidence: "high" };
      const next = lines[i + 1];
      if (next) {
        const nextAmounts = amountsIn(next);
        if (nextAmounts.length > 0 && !/[A-Za-z]{4,}/.test(next.replace(/Rs|PKR|Cr|Dr/gi, ""))) {
          return { value: nextAmounts[nextAmounts.length - 1], confidence: "low" };
        }
      }
    }
  }
  return null;
}

/** Text that follows a label on the same line, e.g. "Employer Name: Acme Ltd". */
function findLabeledText(lines: string[], pattern: RegExp): string | null {
  for (const line of lines) {
    const match = line.match(pattern);
    if (match && match.index !== undefined) {
      const value = line
        .slice(match.index + match[0].length)
        .replace(/^[\s:.\-–]+/, "")
        .split(/\s{2,}|\s+(?:NTN|CNIC|Employee|Designation|Address)\b/i)[0]
        .trim();
      if (value.length > 1) return value;
    }
  }
  return null;
}

function digitsOnly(s: string): string {
  return s.replace(/\D/g, "");
}

function parseDate(text: string): Date | null {
  const t = text.trim().replace(/,/g, "");
  let m = t.match(/^(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{2,4})$/);
  if (m) {
    const year = m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3]);
    return new Date(year, Number(m[2]) - 1, Number(m[1]));
  }
  m = t.match(/^(\d{1,2})[-/. ]([A-Za-z]{3,9})[-/. ]{1,2}(\d{2,4})$/);
  if (m) {
    const month = MONTHS.indexOf(m[2].slice(0, 3).toLowerCase());
    const year = m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3]);
    if (month >= 0) return new Date(year, month, Number(m[1]));
  }
  m = t.match(/^([A-Za-z]{3,9})\.? (\d{1,2}) (\d{4})$/);
  if (m) {
    const month = MONTHS.indexOf(m[1].slice(0, 3).toLowerCase());
    if (month >= 0) return new Date(Number(m[3]), month, Number(m[2]));
  }
  return null;
}

function formatDate(d: Date): string {
  const name = MONTHS[d.getMonth()];
  return `${d.getDate()} ${name[0].toUpperCase()}${name.slice(1)} ${d.getFullYear()}`;
}

/** A "from X to Y" date range anywhere in the text. */
function findDateRange(lines: string[]): { from: Date; to: Date; line: string } | null {
  const re = new RegExp(`(${DATE_TEXT})\\s*(?:to|till|until|-|–|—)\\s*(${DATE_TEXT})`, "i");
  for (const line of lines) {
    const m = line.match(re);
    if (m) {
      const from = parseDate(m[1]);
      const to = parseDate(m[2]);
      if (from && to && to >= from) return { from, to, line };
    }
  }
  return null;
}

const TAX_YEAR_START = new Date(2025, 6, 1);
const TAX_YEAR_END = new Date(2026, 5, 30);

/** True when the text says it covers July 2025 – June 2026 in one of the usual ways. */
function mentionsTaxYear2026(text: string): boolean {
  return (
    /tax\s*year\s*[:\-]?\s*2026/i.test(text) ||
    /2025\s*[-–/]\s*(20)?26/.test(text) ||
    (/july?\s*,?\s*(\d{1,2}\s*,?\s*)?2025/i.test(text) && /june?\s*,?\s*(\d{1,2}\s*,?\s*)?2026/i.test(text))
  );
}

const KNOWN_BANKS: [RegExp, string][] = [
  [/\bHabib\s+Bank\b|\bHBL\b/i, "HBL"],
  [/\bMCB\b|Muslim\s+Commercial/i, "MCB Bank"],
  [/\bUBL\b|United\s+Bank/i, "UBL"],
  [/Meezan/i, "Meezan Bank"],
  [/Allied\s+Bank|\bABL\b/i, "Allied Bank"],
  [/Bank\s+Alfalah|\bAlfalah\b/i, "Bank Alfalah"],
  [/Bank\s+Al[\s-]?Habib/i, "Bank AL Habib"],
  [/Askari/i, "Askari Bank"],
  [/Faysal/i, "Faysal Bank"],
  [/Standard\s+Chartered/i, "Standard Chartered"],
  [/\bJS\s+Bank\b/i, "JS Bank"],
  [/Soneri/i, "Soneri Bank"],
  [/Bank\s+of\s+Punjab|\bBOP\b/i, "Bank of Punjab"],
  [/National\s+Bank\s+of\s+Pakistan|\bNBP\b/i, "National Bank of Pakistan"],
  [/Dubai\s+Islamic/i, "Dubai Islamic Bank"],
  [/BankIslami|Bank\s+Islami/i, "BankIslami"],
  [/Habib\s+Metro/i, "HabibMetro"],
  [/Silk\s?bank/i, "Silkbank"],
  [/Al\s+Baraka/i, "Al Baraka Bank"],
  [/JazzCash|Mobilink\s+Microfinance/i, "JazzCash"],
  [/Easypaisa|Telenor\s+Microfinance/i, "Easypaisa"],
  [/SadaPay/i, "SadaPay"],
  [/NayaPay/i, "NayaPay"],
];

export function findBank(text: string): Found | null {
  // Earliest mention wins: a statement's own bank appears in its header.
  let best: { index: number; name: string } | null = null;
  for (const [re, name] of KNOWN_BANKS) {
    const m = text.match(re);
    if (m && m.index !== undefined && (!best || m.index < best.index)) best = { index: m.index, name };
  }
  if (best) return { value: best.name, confidence: "high" };
  // A bank we don't know: take a heading line near the top that names a bank, for the user to check.
  const heading = toLines(text)
    .slice(0, 8)
    .find((l) => /\b(bank|microfinance)\b/i.test(l) && l.length <= 60 && !/statement|certificate|account/i.test(l));
  return heading ? { value: heading.replace(/\s{2,}.*/, ""), confidence: "low" } : null;
}

function build(
  extractor: Exclude<ExtractorId, "attach-only">,
  found: Record<string, Found | null>
): ExtractedField[] {
  return EXTRACTOR_FIELDS[extractor].map((spec) => ({
    key: spec.key,
    label: spec.label,
    type: spec.type,
    value: found[spec.key]?.value ?? "",
    confidence: found[spec.key]?.confidence ?? "low",
  }));
}

// ───────────────────────── Document readers ─────────────────────────

const TAX_EXCLUDE = /taxable|tax\s*year|before\s+tax|tax\s+rate|exempt|tax\s+credit|ntn/i;

function parseSalaryCertificate(text: string, ctx: ParseContext): ParseResult {
  const lines = toLines(text);
  const warnings: string[] = [];

  const ntnMatch = text.match(/\bNTN\b(?:\s*(?:No\.?|Number|#))?[^A-Za-z0-9]{0,15}([A-Z]?\d{6,7}-?\d)\b/i);
  const cnicMatch = text.match(/\b\d{5}-\d{7}-\d\b/);

  let employerName: Found | null = null;
  const labeled = findLabeledText(lines, /\b(?:employer|company|organi[sz]ation)(?:'s)?\s*(?:name)?\s*[:\-]/i);
  if (labeled) {
    employerName = { value: labeled, confidence: "high" };
  } else {
    const head = lines.slice(0, 15);
    const companyLine = head.find(
      (l) => /\b(limited|ltd\.?|\(pvt\)|pvt\.?|private|corporation|company|bank|inc\.?|llc)\b/i.test(l) && !/employee/i.test(l)
    );
    if (companyLine) employerName = { value: companyLine.replace(/\s{2,}.*/, ""), confidence: "low" };
  }

  let period: Found | null = null;
  const range = findDateRange(lines);
  if (range) {
    period = { value: `${formatDate(range.from)} to ${formatDate(range.to)}`, confidence: "high" };
    const coversYear =
      range.from.getTime() <= TAX_YEAR_START.getTime() + 31 * 864e5 &&
      range.to.getTime() >= TAX_YEAR_END.getTime() - 31 * 864e5;
    if (!coversYear) {
      warnings.push("The period on this certificate doesn't look like July 2025 – June 2026. Check you uploaded the right year.");
    }
  } else if (mentionsTaxYear2026(text)) {
    period = { value: "1 Jul 2025 to 30 Jun 2026", confidence: "low" };
  } else {
    warnings.push("Couldn't find the period this certificate covers. Check it's for July 2025 – June 2026.");
  }

  const gross = findLabeledAmount(lines, [
    /gross\s+(?:salary|pay|remuneration|emoluments|amount|income)/i,
    /total\s+(?:gross\s+)?(?:salary|emoluments|remuneration|earnings|pay)\b/i,
    /total\s+income\s+from\s+salary/i,
    /salary\s+income/i,
  ], /tax\s+(?:deducted|withheld)/i);

  const tax = findLabeledAmount(lines, [
    /total\s+(?:income\s+)?tax\s+(?:deducted|withheld|paid)/i,
    /(?:income\s+)?tax\s+(?:deducted|withheld|deduction|paid)/i,
    /withholding\s+tax/i,
    /total\s+(?:income\s+)?tax\b/i,
    /\bincome\s+tax\b/i,
  ], TAX_EXCLUDE);

  const basic = findLabeledAmount(lines, [/\bbasic\s+(?:salary|pay)\b/i, /\bbasic\b/i], /tax|gross|total/i);
  const medical = findLabeledAmount(lines, [/\bmedical\s+allowance\b/i, /\bmedical\b/i], /tax|reimburse/i);
  if (basic && gross && Number(basic.value) > Number(gross.value)) {
    warnings.push("The basic salary is larger than the gross salary, so one of them was probably misread.");
  }

  if (gross && tax && Number(tax.value) > Number(gross.value)) {
    warnings.push("The tax figure is larger than the gross salary, so one of them was probably misread.");
  }

  if (cnicMatch && ctx.cnic && digitsOnly(cnicMatch[0]) !== digitsOnly(ctx.cnic)) {
    warnings.push(`The CNIC on this certificate (${cnicMatch[0]}) doesn't match the one on your account.`);
  }

  return {
    fields: build("salary-certificate", {
      employerName,
      employerNtn: ntnMatch ? { value: ntnMatch[1], confidence: "high" } : null,
      employeeCnic: cnicMatch ? { value: cnicMatch[0], confidence: "high" } : null,
      period,
      grossSalary: gross,
      basicSalary: basic,
      medicalAllowance: medical,
      taxDeducted: tax,
    }),
    warnings,
  };
}

function parseBankStatement(text: string): ParseResult {
  const lines = toLines(text);
  const warnings: string[] = [];

  const bank = findBank(text);
  const iban = text.match(/\bPK\d{2}\s?[A-Z]{4}(?:\s?\d){16}\b/i);
  let account: Found | null = iban ? { value: iban[0].replace(/\s/g, "").toUpperCase(), confidence: "high" } : null;
  if (!account) {
    const acc = text.match(/(?:account|a\/c)\s*(?:no\.?|number|#)?\s*[:\-]?\s*([\d][\d -]{6,22}\d)/i);
    if (acc) account = { value: acc[1].trim(), confidence: "low" };
  }

  let period: Found | null = null;
  const range = findDateRange(lines);
  if (range) {
    period = { value: `${formatDate(range.from)} to ${formatDate(range.to)}`, confidence: "high" };
    const endsAtYearEnd = Math.abs(range.to.getTime() - TAX_YEAR_END.getTime()) <= 3 * 864e5;
    const startsAtYearStart = Math.abs(range.from.getTime() - TAX_YEAR_START.getTime()) <= 3 * 864e5;
    if (!endsAtYearEnd) {
      warnings.push("This statement doesn't end on 30 June 2026, so its closing balance isn't your year-end balance. Download the statement for 1 July 2025 – 30 June 2026.");
    } else if (!startsAtYearStart) {
      warnings.push("This statement doesn't start on 1 July 2025. A full-year statement is needed to estimate your expenses.");
    }
  } else {
    warnings.push("Couldn't find the statement period. Check it covers 1 July 2025 – 30 June 2026.");
  }

  const opening = findLabeledAmount(lines, [
    /opening\s+balance/i,
    /balance\s+(?:b\/?f|brought\s+forward)/i,
    /previous\s+balance/i,
  ]);

  let closing = findLabeledAmount(lines, [
    /closing\s+balance/i,
    /balance\s+as\s+(?:on|at|of)/i,
    /ending\s+balance/i,
    /balance\s+(?:c\/?f|carried\s+forward)/i,
  ]);
  if (!closing) {
    // Fall back to the running balance on the last transaction row.
    const dateStart = new RegExp(`^(?:${DATE_TEXT})`, "i");
    for (let i = lines.length - 1; i >= 0; i--) {
      if (dateStart.test(lines[i])) {
        const amounts = amountsIn(lines[i]);
        if (amounts.length >= 2) {
          closing = { value: amounts[amounts.length - 1], confidence: "low" };
          break;
        }
      }
    }
  }

  return {
    fields: build("bank-statement", {
      bankName: bank,
      account,
      period,
      openingBalance: opening,
      closingBalance: closing,
    }),
    warnings,
  };
}

function parseBankTaxCertificate(text: string): ParseResult {
  const lines = toLines(text);
  const warnings: string[] = [];
  const bank = findBank(text);

  const profit = findLabeledAmount(
    lines,
    [
      /total\s+(?:profit|return|interest)/i,
      /(?:gross\s+)?profit\s+(?:paid|amount|credited|earned)/i,
      /amount\s+of\s+(?:profit|return)/i,
      /profit\s+on\s+debt/i,
      /\b(?:profit|return|interest)\b/i,
    ],
    /\btax\b|zakat|rate/i
  );

  const tax = findLabeledAmount(
    lines,
    [
      /total\s+(?:income\s+)?tax/i,
      /tax\s+(?:deducted|withheld|collected)/i,
      /withholding\s+tax/i,
      /\bwht\b/i,
      /income\s+tax/i,
    ],
    TAX_EXCLUDE
  );

  const zakat = findLabeledAmount(lines, [/total\s+zakat/i, /zakat\s+(?:deducted|amount)?/i]);

  if (!mentionsTaxYear2026(text)) {
    warnings.push("Couldn't confirm this certificate is for July 2025 – June 2026. Check the year printed on it.");
  }
  if (profit && tax && Number(tax.value) > Number(profit.value)) {
    warnings.push("The tax figure is larger than the profit, so one of them was probably misread.");
  }

  return {
    fields: build("bank-tax-certificate", {
      bankName: bank,
      profit,
      taxOnProfit: tax,
      zakat,
    }),
    warnings,
  };
}

function parseWealthStatement(text: string): ParseResult {
  const lines = toLines(text);
  const warnings: string[] = [];

  const net = findLabeledAmount(
    lines,
    [/net\s+assets\s+(?:of\s+)?current\s+year/i, /net\s+assets\s+as\s+(?:on|at)/i, /\bnet\s+assets\b/i],
    /previous/i
  );

  const yearMatch = text.match(/tax\s*year\s*[:\-]?\s*(20\d{2})/i);
  const taxYear: Found | null = yearMatch ? { value: yearMatch[1], confidence: "high" } : null;
  if (taxYear && taxYear.value !== "2025") {
    warnings.push(`This is the wealth statement for tax year ${taxYear.value}. Last year's statement is for tax year 2025.`);
  }

  return { fields: build("wealth-statement", { taxYear, netAssets: net }), warnings };
}

export function parseDocument(
  extractor: Exclude<ExtractorId, "attach-only">,
  text: string,
  ctx: ParseContext = {}
): ParseResult {
  switch (extractor) {
    case "salary-certificate":
      return parseSalaryCertificate(text, ctx);
    case "bank-statement":
      return parseBankStatement(text);
    case "bank-tax-certificate":
      return parseBankTaxCertificate(text);
    case "wealth-statement":
      return parseWealthStatement(text);
  }
}
