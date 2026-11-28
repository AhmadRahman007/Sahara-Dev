// FILE: frontend/lib/extract/evaluate.ts | SCORING REAL DOCUMENTS IN THE BROWSER
// The same comparisons as training/documents/score.py, so real-document numbers sit next to the synthetic ones:
// amounts digit for digit (".00" ignored); NTN / STRN / account on digits; references on letters and digits; text
// fields lenient (case and punctuation ignored, containment allowed) and strict (no containment).
// Also: invented values (a figure filled in for a field the document doesn't have) and bootstrap 95% intervals.

import { AMOUNT_LABELS, type Label } from './schema';

const NUMBERS = new Set(['ISSUER_NTN', 'BUYER_NTN', 'STRN', 'ACCOUNT']);

export const digits = (s: string) => String(s).trim().replace(/\.0+$/, '').replace(/[^0-9]/g, '');
const loose = (s: string) => String(s).toLowerCase().replace(/[^a-z0-9]/g, '');

const amount = (s: string): number | null => {
  const t = String(s).replace(/[^0-9.]/g, '');
  if (!t || t === '.') return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
};

export function same(label: string, got: string | undefined, gold: string, strict = false): boolean {
  if (!got) return false;
  if (AMOUNT_LABELS.has(label as Label)) {  // same number counts ("0" = "00", "1,000" = "1000.00")
    const a = amount(got), b = amount(gold);
    return a !== null && b !== null && Math.abs(a - b) < 0.005;
  }
  if (NUMBERS.has(label)) return digits(got) === digits(gold);
  if (label === 'REF') return loose(got) === loose(gold);
  if (label === 'PERIOD') {  // "01 FEB 2024 to 03 MAY 2024" = "01 FEB 2024 - 03 MAY 2024"
    got = got.toLowerCase().replace(/\b(to|till|until)\b/g, ' ');
    gold = gold.toLowerCase().replace(/\b(to|till|until)\b/g, ' ');
  }
  const a = loose(got), b = loose(gold);
  if (strict) return a === b;
  return a === b || (a.length > 2 && (a.includes(b) || b.includes(a)));
}

export interface GoldDoc {
  id: string;
  docType: string;
  /** how the text was read: pdf-text, ocr, spreadsheet */
  method: string;
  /** what was uploaded: pdf or photo */
  kind: 'pdf' | 'photo' | 'other';
  /** the document's text with personal details masked */
  text: string;
  /** the right value of every field this kind of document has; null = not on the document */
  gold: Record<string, string | null>;
  addedAt: string;
}

interface DocScore {
  amount: [number, number];
  lenient: [number, number];
  strict: [number, number];
  absent: [number, number];
  fields: Record<string, boolean>;
}

export function scoreDoc(doc: GoldDoc, got: Record<string, string>): DocScore {
  const r: DocScore = { amount: [0, 0], lenient: [0, 0], strict: [0, 0], absent: [0, 0], fields: {} };
  for (const [label, gold] of Object.entries(doc.gold)) {
    if (gold === null || gold === '') {
      r.absent[1]++;
      if (got[label]) r.absent[0]++;
      continue;
    }
    const ok = same(label, got[label], gold);
    r.lenient[0] += +ok; r.lenient[1]++;
    r.strict[0] += +same(label, got[label], gold, true); r.strict[1]++;
    if (AMOUNT_LABELS.has(label as Label)) { r.amount[0] += +ok; r.amount[1]++; }
    r.fields[label] = ok;
  }
  return r;
}

const ratio = (ds: DocScore[], k: 'amount' | 'lenient' | 'strict' | 'absent') => {
  const a = ds.reduce((s, d) => s + d[k][0], 0), b = ds.reduce((s, d) => s + d[k][1], 0);
  return b ? a / b : null;
};

export interface Summary {
  documents: number;
  amounts: number | null;
  allFields: number | null;
  allFieldsStrict: number | null;
  inventedValues: number | null;
  ci95?: { amounts: [number, number]; allFields: [number, number] };
}

export function summarise(scores: DocScore[], seed = 1): Summary {
  const out: Summary = {
    documents: scores.length, amounts: ratio(scores, 'amount'), allFields: ratio(scores, 'lenient'),
    allFieldsStrict: ratio(scores, 'strict'), inventedValues: ratio(scores, 'absent'),
  };
  if (scores.length >= 5) {
    let x = seed;
    const rand = () => ((x = (x * 1103515245 + 12345) % 2147483648) / 2147483648);
    const a: number[] = [], f: number[] = [];
    for (let i = 0; i < 1000; i++) {
      const bs = scores.map(() => scores[Math.floor(rand() * scores.length)]);
      a.push(ratio(bs, 'amount') ?? 0);
      f.push(ratio(bs, 'lenient') ?? 0);
    }
    a.sort((p, q) => p - q); f.sort((p, q) => p - q);
    out.ci95 = { amounts: [a[25], a[974]], allFields: [f[25], f[974]] };
  }
  return out;
}

// ───────────────────────── Masking personal details before anything is stored ─────────────────────────

const HONORIFICS = new Set(['MR', 'MRS', 'MS', 'MISS', 'DR', 'SYED', 'SYEDA', 'MUHAMMAD', 'MOHAMMAD', 'MUHAMMED', 'MOHAMMED', 'BIN', 'BINT']);

/**
 * Masks the account holder's names, CNICs and long numbers (account, IBAN, phone, reference: 10+ digits keep only
 * their first and last two). Applied the same way to the text and to the right answers, so they still match.
 */
export function mask(s: string, ownerNames: string[]): string {
  let out = s
    .replace(/\b\d{5}[-–]\d{7}[-–]\d\b/g, '00000-0000000-0')
    .replace(/\bPK\d{2}\s?[A-Z]{4}(?:\s?\d){16}\b/gi, 'PK00XXXX0000000000000000')
    .replace(/\d{10,}/g, (m) => m.slice(0, 2) + '0'.repeat(m.length - 4) + m.slice(-2));
  const words = [...new Set(ownerNames.flatMap((n) => n.toUpperCase().split(/[^A-Z]+/)))].filter((w) => w.length >= 3 && !HONORIFICS.has(w));
  for (const w of words) out = out.replace(new RegExp(`\\b${w}\\b`, 'gi'), 'HOLDER');
  return out;
}
