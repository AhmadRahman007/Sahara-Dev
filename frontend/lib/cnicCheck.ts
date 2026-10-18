// FILE: frontend/lib/cnicCheck.ts | CNIC PHOTO CHECK (pure functions, no OCR here)
// Compares the text Tesseract read from a CNIC photo with what the user typed.
// Strict: the CNIC number must appear on the card exactly, and the full name must
// appear on the card as the same words in the same order.

export type CnicCheckResult = {
  ok: boolean;
  numberOk: boolean;
  nameOk: boolean;
  numbersOnCard: string[]; // formatted xxxxx-xxxxxxx-x, for the error message
};

// Characters OCR commonly reads instead of a digit on a CNIC.
const LOOKALIKE: Record<string, string> = {
  O: '0', o: '0', D: '0', Q: '0',
  I: '1', l: '1', i: '1', '|': '1', '!': '1',
  Z: '2', z: '2', S: '5', s: '5', B: '8',
};
const D = '[0-9OoDQIli|!ZzSsB]';
const SEP = '[ \\t]*[-–—_~.][ \\t]*';
const CNIC_ON_CARD = new RegExp(`(?<![0-9])${D}{5}${SEP}${D}{7}${SEP}${D}(?![0-9])`, 'g');
const BARE_13 = /(?<![0-9])[0-9]{13}(?![0-9])/g;

/** The typed CNIC as 13 digits, or null if it is not a valid CNIC. */
export function typedCnicDigits(typed: string): string | null {
  const t = typed.trim();
  if (!/^\d{5}-?\d{7}-?\d$/.test(t)) return null;
  return t.replace(/-/g, '');
}

export function formatCnic(digits: string): string {
  return `${digits.slice(0, 5)}-${digits.slice(5, 12)}-${digits.slice(12)}`;
}

/** Every CNIC-shaped number OCR found on the card, as 13 digits. */
export function cnicNumbersOnCard(ocrText: string): string[] {
  const found = new Set<string>();
  for (const m of ocrText.match(CNIC_ON_CARD) ?? []) {
    const digits = m.replace(/[ \t\-–—_~.]/g, '').split('').map((c) => LOOKALIKE[c] ?? c).join('');
    if (/^\d{13}$/.test(digits)) found.add(digits);
  }
  for (const m of ocrText.match(BARE_13) ?? []) found.add(m);
  return [...found];
}

function words(s: string): string[] {
  return s.toUpperCase().split(/[^A-Z]+/).filter(Boolean);
}

/** A line's words, without 1–2 letter OCR noise at either end (stray marks next to the name). */
function lineWords(line: string): string[] {
  const w = words(line);
  while (w.length && w[0].length <= 2) w.shift();
  while (w.length && w[w.length - 1].length <= 2) w.pop();
  return w;
}

/** True if some line on the card is exactly the typed name: same words, same order, nothing missing or extra. */
export function nameOnCard(fullName: string, ocrText: string): boolean {
  const want = words(fullName);
  if (want.length === 0) return false;
  return ocrText.split(/\r?\n/).some((line) => {
    const have = lineWords(line);
    return have.length === want.length && have.every((w, i) => w === want[i]);
  });
}

export function checkCnic(typedCnic: string, typedName: string, ocrText: string): CnicCheckResult {
  const typed = typedCnicDigits(typedCnic);
  const onCard = cnicNumbersOnCard(ocrText);
  const numberOk = typed !== null && onCard.includes(typed);
  const nameOk = nameOnCard(typedName, ocrText);
  return { ok: numberOk && nameOk, numberOk, nameOk, numbersOnCard: onCard.map(formatCnic) };
}
