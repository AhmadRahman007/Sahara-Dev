// FILE: frontend/lib/extract/checks.ts | DO THE FIGURES READ FROM A DOCUMENT MAKE SENSE?
// Plain rules after the model: they never change a value, they only flag one for the user to look at.

import type { DocType } from './schema';

export interface Check {
  /** the field the warning is about (or undefined for the whole document) */
  field?: string;
  message: string;
}

/** "2,450,000.00" / "Rs. 2450000/-" -> 2450000. Undefined if it isn't a number. */
export function toAmount(s: string | undefined): number | undefined {
  if (!s) return undefined;
  const clean = s.replace(/^(rs\.?|pkr)\s*/i, '').replace(/\/-$/, '').replace(/,/g, '').trim();
  if (!/^\d+(\.\d+)?$/.test(clean)) return undefined;
  return Math.round(Number(clean));
}

const TAX_YEAR_START = new Date(2025, 6, 1);
const TAX_YEAR_END = new Date(2026, 5, 30);
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];

/** The year and month of a date or bill month, if it can be read ("08-10-2025", "AUG-2025", "June 30, 2026"). */
export function yearMonth(s: string): { y: number; m: number } | undefined {
  const t = s.toLowerCase();
  let m = t.match(/\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b/);
  if (m) return { y: Number(m[3].length === 2 ? `20${m[3]}` : m[3]), m: Number(m[2]) };
  m = t.match(/\b(\d{1,2})\/(\d{4})\b/);
  if (m) return { y: Number(m[2]), m: Number(m[1]) };
  const name = MONTHS.findIndex((x) => t.includes(x));
  m = t.match(/\b(20\d{2}|\d{2})\b(?!.*\b20\d{2}\b)/);
  if (name >= 0 && m) return { y: Number(m[1].length === 2 ? `20${m[1]}` : m[1]), m: name + 1 };
  return undefined;
}

function inTaxYear(s: string | undefined): boolean | undefined {
  if (!s) return undefined;
  const ym = yearMonth(s);
  if (!ym) return undefined;
  const d = new Date(ym.y, ym.m - 1, 15);
  return d >= TAX_YEAR_START && d <= TAX_YEAR_END;
}

export function checkFields(type: DocType, f: Record<string, string>): Check[] {
  const out: Check[] = [];
  const a = (k: string) => toAmount(f[k]);
  const bigger = (small: string, big: string, msg: string) => {
    const s = a(small), b = a(big);
    if (s !== undefined && b !== undefined && s > b) out.push({ field: small, message: msg });
  };
  for (const [k, v] of Object.entries(f)) {
    if (['GROSS', 'BASIC', 'MEDICAL', 'TAX', 'PROFIT', 'ZAKAT', 'OPENING', 'CLOSING', 'AMOUNT', 'VALUE_EXCL', 'SALES_TAX', 'TOTAL', 'NET_ASSETS'].includes(k)
        && v && toAmount(v) === undefined) {
      out.push({ field: k, message: `"${v}" doesn't read as an amount. Check it against the document.` });
    }
  }
  if (f.ISSUER_NTN && !/^\d{7}(-?\d)?$|^\d{6}-\d$/.test(f.ISSUER_NTN.replace(/\s/g, ''))) {
    out.push({ field: 'ISSUER_NTN', message: 'An NTN has 7 digits (sometimes with a check digit). Check it.' });
  }
  switch (type) {
    case 'salary_certificate':
      bigger('BASIC', 'GROSS', 'The basic salary is larger than the gross salary, so one of them was misread.');
      bigger('MEDICAL', 'GROSS', 'The medical allowance is larger than the gross salary.');
      bigger('TAX', 'GROSS', 'The tax deducted is larger than the gross salary.');
      break;
    case 'bank_tax_certificate':
      bigger('TAX', 'PROFIT', 'The tax is larger than the profit, so one of them was misread.');
      break;
    case 'wht_certificate':
    case 'dividend_certificate':
      bigger('TAX', 'AMOUNT', 'The tax is larger than the amount it was deducted from.');
      break;
    case 'electricity_bill':
    case 'phone_bill':
      bigger('TAX', 'AMOUNT', 'The income tax is larger than the whole bill.');
      if (inTaxYear(f.PERIOD) === false) out.push({ field: 'PERIOD', message: 'This bill is not from July 2025 – June 2026, so its tax belongs to another year.' });
      break;
    case 'invoice': {
      const ex = a('VALUE_EXCL'), st = a('SALES_TAX'), tot = a('TOTAL');
      if (ex !== undefined && st !== undefined && tot !== undefined && Math.abs(ex + st - tot) > Math.max(2, tot * 0.06)) {
        out.push({ field: 'TOTAL', message: "Value + sales tax doesn't add up to the total. Check the three figures." });
      }
      if (ex && st !== undefined && (st / ex > 0.26 || st / ex < 0.01)) {
        out.push({ field: 'SALES_TAX', message: `Sales tax is ${Math.round((st / ex) * 100)}% of the value; the usual rate is 18%. Check it.` });
      }
      break;
    }
    case 'bank_statement':
      if (f.PERIOD && !/30[-/. ](0?6|jun)/i.test(f.PERIOD) && !/june 30|30th june/i.test(f.PERIOD)) {
        out.push({ field: 'PERIOD', message: "This statement doesn't seem to end on 30 June 2026, so its closing balance isn't your year-end balance." });
      }
      break;
    case 'tax_payment_receipt':
    case 'token_tax_receipt':
    case 'donation_receipt':
      if (inTaxYear(f.DATE) === false) out.push({ field: 'DATE', message: 'This payment is not from July 2025 – June 2026, so it counts in another year.' });
      break;
  }
  return out;
}
