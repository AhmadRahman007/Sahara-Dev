// FILE: frontend/lib/voice/extract.ts | SAHARA VOICE: READ THE ANSWER OUT OF WHAT WAS SAID (plain code, word lists, no model)
//
// Whisper turns speech into text (English, Urdu script, or Roman Urdu). This file turns that text into the answer
// Sahara asked for: yes/no, taxpayer type, an amount, a month, or a count. Rules:
//   * Only explicit words count. Anything unclear, contradictory or unmatched is "not_sure": never a guess.
//   * A silent or very short clip with no match is "no_answer" (Whisper invents words on silence).
//   * The user always confirms the result before it is filled in; "not_sure" asks them to say it again or type.

import { FRACTION_MODIFIERS, MULTIPLIERS, NUMBER_WORDS, STANDALONE_FRACTIONS, englishCompound, toDigits, toEnglishWords, toUrduWords } from './numbers';

export type AnswerKind = 'yes_no' | 'taxpayer_type' | 'amount' | 'month' | 'count';
export type TaxpayerType = 'salaried' | 'business' | 'both';

export type Extracted =
  | { status: 'ok'; kind: AnswerKind; value: boolean | TaxpayerType | number | string; english: string; urdu: string; fillText: string; heard: string }
  | { status: 'not_sure'; kind: AnswerKind; reason: string; heard: string }
  | { status: 'no_answer'; kind: AnswerKind; heard: string };

/** Clips shorter than this with no match are treated as "no answer heard". */
export const SHORT_CLIP_SECONDS = 1.0;

/** The questions voice is offered for in the chat (decision 2026-11-28, from the question-set test): yes / no and
 *  taxpayer type. Amounts, months and counts are typed; their readers below stay for the test page only. */
export const VOICE_KINDS = ['yes_no', 'taxpayer_type'] as const;
export type VoiceKind = (typeof VOICE_KINDS)[number];

// ------------------------------------------------------------------ normalising text from Whisper
const URDU_DIGITS = /[۰-۹٠-٩]/g;   // Urdu (Extended Arabic-Indic) and Arabic-Indic digits
function asciiDigit(ch: string): string {
  const c = ch.charCodeAt(0);
  return String(c >= 0x06f0 ? c - 0x06f0 : c - 0x0660);
}

/** Lower case, unify Urdu letter forms, drop diacritics and punctuation, digits to 0-9, "1,50,000" -> "150000". */
export function normalizeAnswer(text: string): string[] {
  let t = text.toLowerCase().normalize('NFC');
  t = t.replace(URDU_DIGITS, asciiDigit);
  t = t.replace(/[ً-ْٰٕٔ]/g, '');          // harakat, superscript alef, hamza marks
  t = t.replace(/[يى]/g, 'ی').replace(/ك/g, 'ک').replace(/[ةۃ]/g, 'ہ').replace(/ه(?=\s|$)/g, 'ہ').replace(/ۂ/g, 'ہ');
  t = t.replace(/(\d)[,٬،](?=\d)/g, '$1');                            // thousands separators inside numbers
  t = t.replace(/(\d)\.(\d+)/g, '$1§$2');                             // keep decimal points: 2.5 lakh
  t = t.replace(/(\d+)\s*k\b/g, '$1 k');                              // 50k -> 50 k
  t = t.replace(/-/g, ' ');
  t = t.replace(/[^\p{L}\p{N}§\s']/gu, ' ').replace(/§/g, '.');
  return t.split(/\s+/).filter(Boolean).flatMap(splitMergedHazar);
}

/** Whisper often writes "pachaas hazar" as one word: "پچاسزار" / "پچاسہزار". Split only when the front part is a number word. */
function splitMergedHazar(t: string): string[] {
  const m = /^(.+?)ہ?زار$/.exec(t);
  if (!m || t === 'ہزار' || !NUMBER_WORDS.has(m[1])) return [t];
  return [m[1], 'ہزار'];
}

function hasPhrase(tokens: string[], phrase: string): boolean {
  const p = phrase.split(' ');
  for (let i = 0; i + p.length <= tokens.length; i++) if (p.every((w, j) => tokens[i + j] === w)) return true;
  return false;
}
const anyPhrase = (tokens: string[], phrases: string[]) => phrases.some((p) => hasPhrase(tokens, p));

// ------------------------------------------------------------------ question or answer?
// The user always chooses ("Use this answer" or "Ask Sahara this"); this check only decides which choice comes first.
const QUESTION_WORDS = ['why', 'how', 'what', 'which', 'when', 'where', 'who', 'whom', 'whose',
  'kyun', 'kyon', 'kyoon', 'kaise', 'kaisay', 'kesay', 'kab', 'kahan', 'kitna', 'kitni', 'kitne', 'kaun', 'kon', 'konsa',
  'کیوں', 'کیسے', 'کب', 'کہاں', 'کتنا', 'کتنی', 'کتنے', 'کون', 'کونسا', 'کونسی', 'مطلب', 'matlab'];
// words that make a question only at the very start ("kya mujhe...", "Do I...", "Is my..."); "do" alone is also "two"
const QUESTION_STARTS = ['kya', 'kia', 'کیا', 'agar', 'اگر', 'can', 'should', 'could', 'would', 'will', 'does', 'did', 'shall'];
const AUX_PRONOUN: Record<string, string[]> = {
  do: ['i', 'you', 'we', 'they', 'my', 'people'], is: ['it', 'this', 'that', 'there', 'my', 'a', 'the'],
  are: ['you', 'there', 'my', 'these', 'those', 'we', 'they'], am: ['i'],
};

// in English mode these open a question; in Urdu mode "is" (this) and "do" (two) are everyday Roman Urdu words
const ENGLISH_AUX = ['is', 'are', 'am', 'do', 'was', 'were', 'has', 'have', 'may', 'must'];

export function looksLikeQuestion(text: string, lang?: 'en' | 'ur'): boolean {
  if (/[?؟]\s*$/.test(text.trim())) return true;
  const tokens = normalizeAnswer(text);
  if (tokens.length === 0) return false;
  if (QUESTION_STARTS.includes(tokens[0])) return true;
  if (lang === 'en' && ENGLISH_AUX.includes(tokens[0]) && tokens.length > 2) return true;
  if (AUX_PRONOUN[tokens[0]]?.includes(tokens[1] ?? '')) return true;
  return tokens.some((t) => QUESTION_WORDS.includes(t));
}

// ------------------------------------------------------------------ yes / no
const UNSURE = ["don't know", 'dont know', 'not sure', 'no idea', 'maybe', 'perhaps', 'i think', 'i forgot', "don't remember",
  'پتا نہیں', 'پتہ نہیں', 'معلوم نہیں', 'یاد نہیں', 'شاید', 'pata nahi', 'pata nahin', 'maloom nahi', 'yaad nahi', 'shayad'];
const NO_PHRASES = ['جی نہیں', 'بالکل نہیں', 'ji nahi', 'jee nahi', 'ji nahin', 'jee nahin', 'bilkul nahi', 'no no', 'not at all'];
const YES_PHRASES = ['جی ہاں', 'ہاں جی', 'ji haan', 'jee haan', 'ji han', 'haan ji', 'han ji', 'of course'];
const NO_WORDS = ['no', 'nope', 'nah', 'never', 'not', "didn't", 'didnt', "don't", 'dont', "haven't", 'havent', "wasn't",
  "isn't", "doesn't", 'نہیں', 'نہ', 'نا', 'nahi', 'nahin', 'nai', 'nahee', 'na', 'جینہیں'];
const YES_WORDS = ['yes', 'yeah', 'yep', 'yup', 'yea', 'sure', 'correct', 'right', 'ہاں', 'جی', 'بالکل', 'درست', 'ٹھیک',
  'haan', 'han', 'haa', 'ji', 'jee', 'bilkul', 'theek', 'durust',
  'جیہاں', 'ہانجی', 'حانجی', 'ہاںجی'];                                   // "ji haan" / "haan ji" written as one word

export function readYesNo(tokens: string[]): boolean | null {
  if (anyPhrase(tokens, UNSURE)) return null;
  const no = anyPhrase(tokens, NO_PHRASES), yes = anyPhrase(tokens, YES_PHRASES);
  if (no && !yes) return false;
  if (yes && !no) {
    // "ji haan" with a later negation ("ji haan, nahi") is a contradiction
    return tokens.some((t) => NO_WORDS.includes(t)) ? null : true;
  }
  if (yes && no) return null;
  const hasNo = tokens.some((t) => NO_WORDS.includes(t));
  const hasYes = tokens.some((t) => YES_WORDS.includes(t));
  if (hasNo && !hasYes) return false;
  if (hasYes && !hasNo) return true;
  if (hasYes && hasNo) {
    // the first word decides only when the answer opens with it: "No, I didn't..." / "Yes, but not..." is still unclear
    const first = tokens[0];
    if (NO_WORDS.includes(first) && !tokens.slice(1).some((t) => YES_WORDS.includes(t) && t !== 'right')) return false;
    return null;
  }
  return null;
}

// ------------------------------------------------------------------ taxpayer type
const SALARIED = ['salary', 'salaried', 'job', 'employee', 'employed', 'employer', 'naukri', 'mulazmat', 'mulazim', 'tankhwah',
  'tankhwa', 'نوکری', 'ملازمت', 'ملازم', 'تنخواہ', 'سیلری', 'جاب'];
const BUSINESS = ['business', 'shop', 'store', 'trader', 'trade', 'karobar', 'kaarobar', 'dukan', 'dukaan', 'beopar', 'biopar',
  'کاروبار', 'دکان', 'بزنس', 'بیوپار', 'تجارت'];
const BOTH = ['both', 'دونوں', 'donon', 'dono', 'donoon'];
const NEGATORS = ['no', 'not', 'nahi', 'nahin', 'nai', 'نہیں', 'نہ', 'koi', 'کوئی', "don't", 'dont', 'without', 'بغیر', 'baghair'];

const AFFIRM = ['only', 'just', 'sirf', 'bas', 'صرف', 'بس'];

/** Split at commas and full stops (Urdu and English), so a negation stays in its own part of the sentence. */
export function clauses(text: string): string[][] {
  return text.split(/[,،.۔;!?؟]+/).map(normalizeAnswer).filter((c) => c.length > 0);
}

/** A class word counts if "only / sirf" stands just before it, or if no negation sits within 3 words of it
 *  in the same part of the sentence ("mera koi business nahi hai, sirf salary hai" -> salary only). */
function mentioned(parts: string[][], words: string[]): boolean {
  return parts.some((tokens) => tokens.some((t, i) => {
    if (!words.includes(t)) return false;
    if (tokens.slice(Math.max(0, i - 2), i).some((a) => AFFIRM.includes(a))) return true;
    const lo = Math.max(0, i - 3);
    return !tokens.slice(lo, i + 4).some((n, j) => NEGATORS.includes(n) && lo + j !== i);
  }));
}

export function readTaxpayerType(text: string): TaxpayerType | null {
  const tokens = normalizeAnswer(text);
  if (anyPhrase(tokens, UNSURE)) return null;
  if (tokens.some((t) => BOTH.includes(t))) return 'both';
  const parts = clauses(text);
  const s = mentioned(parts, SALARIED), b = mentioned(parts, BUSINESS);
  if (s && b) return 'both';
  if (s) return 'salaried';
  if (b) return 'business';
  return null;
}

// ------------------------------------------------------------------ amounts and counts
const CURRENCY = ['rupees', 'rupee', 'rupay', 'rupaye', 'rupe', 'rs', 'pkr', 'روپے', 'روپیہ', 'روپئے'];
const FILLER = ['about', 'around', 'approximately', 'approx', 'roughly', 'takreeban', 'taqreeban', 'taqriban', 'تقریبا', 'تقریباً',
  'only', 'sirf', 'صرف', 'just', 'total', 'kul', 'کل', 'the', 'was', 'is', 'hai', 'tha', 'thi', 'ہے', 'تھا', 'تھی', 'of', 'and', 'aur', 'اور'];
const COUNT_NOUNS = ['children', 'child', 'kids', 'kid', 'sons', 'son', 'daughters', 'daughter', 'bachay', 'bachey', 'bache',
  'bachche', 'bacha', 'beta', 'betay', 'bete', 'beti', 'betiyan', 'بچے', 'بچہ', 'بچیاں', 'بچیں', 'بیٹا', 'بیٹے', 'بیٹی', 'بیٹیاں', 'اولاد'];
const CONNECTORS = ['and', 'aur', 'اور', 'o'];

type NumTok = { kind: 'num'; value: number; fromDigits: boolean } | { kind: 'mult'; value: number }
  | { kind: 'frac'; value: number } | { kind: 'mod'; value: number } | null;

function classify(t: string): NumTok {
  if (/^\d+(\.\d+)?$/.test(t)) return { kind: 'num', value: Number(t), fromDigits: true };
  if (t in MULTIPLIERS) return { kind: 'mult', value: MULTIPLIERS[t] };
  if (t in STANDALONE_FRACTIONS) return { kind: 'frac', value: STANDALONE_FRACTIONS[t] };
  if (t in FRACTION_MODIFIERS) return { kind: 'mod', value: FRACTION_MODIFIERS[t] };
  if (NUMBER_WORDS.has(t)) return { kind: 'num', value: NUMBER_WORDS.get(t)!, fromDigits: false };
  return null;
}

/** Runs of number-ish tokens (connectors like "and" may sit inside a run). */
function numberRuns(tokens: string[]): { start: number; end: number }[] {
  const runs: { start: number; end: number }[] = [];
  let i = 0;
  while (i < tokens.length) {
    if (!classify(tokens[i]) || (tokens[i] === 'k' && i === 0)) { i++; continue; }
    const start = i;
    let end = i;
    let j = i + 1;
    while (j < tokens.length) {
      if (classify(tokens[j])) { end = j; j++; continue; }
      if (CONNECTORS.includes(tokens[j]) && j + 1 < tokens.length && classify(tokens[j + 1])) { j++; continue; }
      break;
    }
    runs.push({ start, end });
    i = end + 1;
  }
  return runs;
}

/** Value of one run, e.g. ["do","lakh","pachaas","hazar"] -> 250000; null when the run does not form a number. */
function runValue(toks: string[]): number | null {
  let total = 0, current = 0, pendingMod = 0, seenAny = false;
  for (let i = 0; i < toks.length; i++) {
    const t = toks[i];
    if (CONNECTORS.includes(t)) continue;
    const c = classify(t);
    if (!c) return null;
    if (c.kind === 'num') {
      const next = toks[i + 1];
      const compound = next ? englishCompound(t, next) : null;   // "twenty five"
      const v = compound ?? c.value;
      if (compound) i++;
      if (current && current % 100 === 0 && v < 100) current += v;     // "one hundred fifty"
      else if (current) return null;                                   // two plain numbers in a row: "2 5"
      else current = v + pendingMod;
      pendingMod = 0;
      seenAny = true;
    } else if (c.kind === 'frac') {
      if (current) return null;
      current = c.value;
      seenAny = true;
    } else if (c.kind === 'mod') {
      if (current) return null;
      pendingMod = c.value;
    } else {
      const base = current || (pendingMod ? 1 + pendingMod : 1);     // "lakh" alone = 1 lakh; "sawa lakh" = 1.25 lakh
      pendingMod = 0;
      if (c.value === 100) current = base * 100;
      else { total += base * c.value; current = 0; }
      seenAny = true;
    }
  }
  if (!seenAny || pendingMod) return null;
  return total + current;
}

const URDU_AMBIGUOUS = ['دو', 'ایک', 'نو', 'سو'];   // give, a / an, nine or new, hundred or sleep

/** A word-number counts only next to another number word, a multiplier, a currency or count word, or alone. */
function anchored(tokens: string[], run: { start: number; end: number }): boolean {
  const toks = tokens.slice(run.start, run.end + 1);
  if (toks.some((t) => /^\d/.test(t)) || toks.length > 1) return true;
  const near = [tokens[run.start - 1], tokens[run.end + 1]].filter(Boolean) as string[];
  if (near.some((t) => CURRENCY.includes(t) || COUNT_NOUNS.includes(t))) return true;
  // Urdu-script number words have no everyday second meaning, except the few in URDU_AMBIGUOUS
  if (/^[\u0600-\u06FF]+$/.test(toks[0]) && !URDU_AMBIGUOUS.includes(toks[0])) return true;
  const rest = tokens.filter((t, i) => (i < run.start || i > run.end) && !CURRENCY.includes(t) && !FILLER.includes(t));
  return rest.length === 0;
}

const KNOWN_NEAR = (t: string) => CURRENCY.includes(t) || FILLER.includes(t) || CONNECTORS.includes(t) || classify(t) !== null;

/** For money: "12 لاف رپی" (lakh misheard) must not become Rs 12, and "پن 3000" (paintees misheard) must not
 *  become Rs 3,000. So: an unknown word straight after a number under 1,000 with no multiplier, or a one- or
 *  two-letter fragment straight before or after a number, means the number may be incomplete. */
function mayBeIncomplete(tokens: string[], run: { start: number; end: number }): boolean {
  const toks = tokens.slice(run.start, run.end + 1);
  const after = tokens[run.end + 1], before = tokens[run.start - 1];
  const small = !toks.some((t) => classify(t)?.kind === 'mult') && (runValue(toks) ?? 0) < 1000;
  if (small && after && !KNOWN_NEAR(after)) return true;
  const fragment = (t?: string) => !!t && !KNOWN_NEAR(t) && [...t].length <= 2;
  if (fragment(before) || fragment(after)) return true;
  return false;
}

export function readNumber(tokens: string[], money = false): number | null {
  if (anyPhrase(tokens, UNSURE)) return null;
  const runs = numberRuns(tokens).filter((r) => anchored(tokens, r));
  if (runs.length !== 1) return null;                         // none, or two different numbers: ask again
  if (money && mayBeIncomplete(tokens, runs[0])) return null;
  const v = runValue(tokens.slice(runs[0].start, runs[0].end + 1));
  return v == null || !Number.isFinite(v) || v < 0 ? null : Math.round(v);
}

// ------------------------------------------------------------------ months
const MONTHS: [string, string, string[]][] = [
  ['January', 'جنوری', ['january', 'jan', 'janwari', 'jannuary']],
  ['February', 'فروری', ['february', 'feb', 'farwari', 'farvari', 'februari']],
  ['March', 'مارچ', ['march', 'mar', 'maarch', 'مارج']],
  ['April', 'اپریل', ['april', 'apr', 'aprail', 'aprel']],
  ['May', 'مئی', ['may', 'mayi', 'mai']],
  ['June', 'جون', ['june', 'jun', 'joon']],
  ['July', 'جولائی', ['july', 'jul', 'julai', 'jolai']],
  ['August', 'اگست', ['august', 'aug', 'agast', 'agust']],
  ['September', 'ستمبر', ['september', 'sep', 'sept', 'sitambar', 'sitamber']],
  ['October', 'اکتوبر', ['october', 'oct', 'aktubar', 'aktoobar', 'oktober']],
  ['November', 'نومبر', ['november', 'nov', 'nawambar', 'novamber']],
  ['December', 'دسمبر', ['december', 'dec', 'disambar', 'dasambar']],
];
const MONTH_URDU_VARIANTS: Record<string, string> = { 'مئ': 'مئی', 'جولائ': 'جولائی', 'اپرىل': 'اپریل', 'جنوري': 'جنوری' };

export function readMonth(tokens: string[]): number | null {
  if (anyPhrase(tokens, UNSURE)) return null;
  const found = new Set<number>();
  for (const raw of tokens) {
    const t = MONTH_URDU_VARIANTS[raw] ?? raw;
    MONTHS.forEach(([, ur, roman], i) => {
      // "mai" is also Roman Urdu for "I / in": only accepted when it is the whole answer
      if (t === 'mai' && tokens.length > 1) return;
      if (t === ur || roman.includes(t)) found.add(i);
    });
  }
  return found.size === 1 ? [...found][0] : null;
}

// ------------------------------------------------------------------ one entry point
const TYPE_LABEL: Record<TaxpayerType, [string, string]> = {
  salaried: ['Salaried', 'تنخواہ دار'], business: ['Business', 'کاروبار'], both: ['Both salary and business', 'تنخواہ اور کاروبار دونوں'],
};

export function extractAnswer(kind: AnswerKind, heard: string, clip: { seconds: number; silent: boolean }): Extracted {
  const tokens = normalizeAnswer(heard);
  const notSure = (reason: string): Extracted =>
    clip.silent || clip.seconds < SHORT_CLIP_SECONDS || tokens.length === 0
      ? { status: 'no_answer', kind, heard }
      : { status: 'not_sure', kind, reason, heard };

  if (kind === 'yes_no') {
    const v = readYesNo(tokens);
    if (v == null) return notSure('no clear yes or no');
    return { status: 'ok', kind, value: v, english: v ? 'Yes' : 'No', urdu: v ? 'جی ہاں' : 'جی نہیں', fillText: v ? 'Yes' : 'No', heard };
  }
  if (kind === 'taxpayer_type') {
    const v = readTaxpayerType(heard);
    if (v == null) return notSure('no clear salaried or business');
    return { status: 'ok', kind, value: v, english: TYPE_LABEL[v][0], urdu: TYPE_LABEL[v][1], fillText: TYPE_LABEL[v][0], heard };
  }
  if (kind === 'month') {
    const m = readMonth(tokens);
    if (m == null) return notSure('no single month');
    return { status: 'ok', kind, value: MONTHS[m][0], english: MONTHS[m][0], urdu: MONTHS[m][1], fillText: MONTHS[m][0], heard };
  }
  const n = readNumber(tokens, kind === 'amount');
  if (n == null) return notSure(kind === 'count' ? 'no single number' : 'no single amount');
  if (kind === 'count') {
    if (n > 30) return notSure('count out of range');
    return { status: 'ok', kind, value: n, english: `${n} (${toEnglishWords(n)})`, urdu: toUrduWords(n), fillText: String(n), heard };
  }
  return { status: 'ok', kind, value: n, english: `Rs ${toDigits(n)} (${toEnglishWords(n)} rupees)`,
           urdu: `${toUrduWords(n)} روپے`, fillText: `Rs ${toDigits(n)}`, heard };
}
