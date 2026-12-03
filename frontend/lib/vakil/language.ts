// FILE: frontend/lib/vakil/language.ts | VAKIL: WHICH LANGUAGE A QUESTION IS IN, AND WHAT MAY LEAVE THE MACHINE
// Pure functions (no server or browser APIs), so tests/vakilLanguage.test.mjs can run them directly.
//
// Why: the law search (Laiba's retriever) was measured on English questions and did worse on Urdu and Roman Urdu.
// So /api/vakil/chat translates an Urdu or Roman Urdu question into English, searches in English, and has the
// model write the answer in the user's own language. English questions skip the translation (no extra call).

export type QuestionLanguage = 'en' | 'ur' | 'roman';

/** Common Roman Urdu words that are not also ordinary English words ("to", "main", "par", "se" are left out). */
const ROMAN_URDU = new Set([
  'hai', 'hain', 'hay', 'kya', 'kia', 'ka', 'ki', 'ke', 'ko', 'mein', 'mera', 'meri', 'mere', 'mujhe', 'apna', 'apni',
  'apne', 'kitna', 'kitni', 'kitne', 'kaise', 'kaisay', 'kese', 'kyun', 'kyon', 'kab', 'kahan', 'nahi', 'nahin',
  'aur', 'bhi', 'agar', 'chahiye', 'hota', 'hoti', 'hoga', 'hogi', 'karna', 'karni', 'karein', 'karo', 'sakta',
  'sakti', 'sakte', 'lagta', 'lagti', 'lagega', 'lagay', 'wala', 'wali', 'walay', 'liye', 'yeh', 'woh', 'tankhwah',
  'tankhwa', 'kamai', 'paisay', 'paise', 'raqam', 'kaun', 'konsa', 'konsi', 'jaye', 'jata', 'jati', 'diya', 'liya',
]);

/** 'ur' when the question is mostly in Urdu script (English words mixed in are fine), 'roman' when at least two
 *  Roman Urdu words appear, otherwise 'en'. */
export function questionLanguage(text: string): QuestionLanguage {
  const urdu = (text.match(/[؀-ۿ]/g) ?? []).length;
  const latin = (text.match(/[A-Za-z]/g) ?? []).length;
  if (urdu > 0 && urdu >= latin) return 'ur';
  const words = new Set(text.toLowerCase().match(/[a-z]+/g) ?? []);
  let hits = 0;
  for (const w of words) if (ROMAN_URDU.has(w)) hits++;
  return hits >= 2 ? 'roman' : urdu > 0 ? 'ur' : 'en';
}

/** How the answer model is told which language to write in. */
export const LANGUAGE_NAME: Record<QuestionLanguage, string> = {
  en: 'English',
  ur: 'Urdu, in Urdu script',
  roman: 'Roman Urdu (Urdu written in English letters)',
};

/** Personal identifiers never reach the language model (the same patterns as the old backend's redact()).
 *  Amounts with commas, section numbers and years are kept. */
const REDACTIONS: [RegExp, string][] = [
  [/\bPK\d{2}\s?[A-Z]{4}(?:\s?\d){16}\b/gi, '[IBAN]'],
  [/\b\d{5}-?\d{7}-?\d\b/g, '[CNIC]'],
  [/[\w.+-]+@[\w-]+\.[\w.-]+/g, '[EMAIL]'],
  [/(?:\+92|0092|\b0)3\d{2}[\s-]?\d{7}\b/g, '[PHONE]'],
  [/\bNTN\W{0,5}[A-Z]?\d{6,7}-?\d\b/gi, 'NTN [NTN]'],
  [/\b\d{10,}\b/g, '[NUMBER]'],
];

export function redact(text: string): string {
  let out = text;
  for (const [pattern, replacement] of REDACTIONS) out = out.replace(pattern, replacement);
  return out;
}
