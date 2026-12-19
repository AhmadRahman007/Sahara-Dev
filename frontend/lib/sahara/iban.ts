/**
 * What is wrong with a Pakistani IBAN or mobile wallet number typed for IRIS, or null when it looks right.
 * IBAN: PK, 2 check digits, a 4-letter bank code, 16 characters (24 in all), with valid check digits (mod 97).
 * A mobile wallet number (03XXXXXXXXX) is also accepted, as IRIS takes it in the same box.
 */
export function ibanProblem(raw: string): string | null {
  const v = raw.replace(/[\s-]/g, '').toUpperCase();
  if (!v || /^03\d{9}$/.test(v)) return null;
  if (!v.startsWith('PK')) return 'A Pakistani IBAN starts with PK (or type a mobile wallet number, 03XXXXXXXXX).';
  if (v.length !== 24) return `An IBAN has 24 characters; this has ${v.length}.`;
  if (!/^PK\d{2}[A-Z]{4}[A-Z0-9]{16}$/.test(v)) return 'After PK come 2 digits, the 4-letter bank code and 16 characters.';
  const moved = v.slice(4) + v.slice(0, 4);
  const digits = moved.replace(/[A-Z]/g, (c) => String(c.charCodeAt(0) - 55));
  let rest = 0;
  for (const d of digits) rest = (rest * 10 + Number(d)) % 97;
  return rest === 1 ? null : 'The check digits do not match: a character is probably mistyped.';
}
