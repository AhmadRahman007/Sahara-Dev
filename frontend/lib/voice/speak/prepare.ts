// FILE: frontend/lib/voice/speak/prepare.ts | SAHARA READ-ALOUD: WHICH LANGUAGE, AND TEXT READY TO SPEAK
//
// A Sahara reply is read in the language it is written in (Sahara answers in the user's language):
//   'en'    English            -> the browser's own on-device voice (browserVoice.ts)
//   'ur'    Urdu script        -> Nawa-TTS, an 8.6 MB on-device Urdu model (nawa.worker.ts)
//   'roman' Roman Urdu         -> no voice yet (see README: the only Roman Urdu model's text frontend has no licence)
// Plain code, no model: the same text always gives the same result.
//
// The Urdu normaliser and number words below are a TypeScript port of nawa/normalize.py and nawa/tokenizer.py
// from https://github.com/mwzkhalil/nawa-tts (MIT licence, Copyright (c) 2026 Mahwiz Khalil). They must match
// what the model was trained on, so change them only together with the model.

import { toEnglishWords } from '../numbers';

export type ReplyLang = 'en' | 'ur' | 'roman';

// ------------------------------------------------------------------ which language
// Roman Urdu words that are not also everyday English words ("to", "me", "is", "in", "do" are left out)
const ROMAN_WORDS = new Set(['hai', 'hain', 'hay', 'nahi', 'nahin', 'nahi', 'aap', 'ap', 'ka', 'ki', 'ke', 'ko', 'mein',
  'kya', 'kyun', 'kyon', 'agar', 'bhi', 'aur', 'yeh', 'ye', 'woh', 'wo', 'karna', 'karni', 'karein', 'karen', 'kar',
  'hoga', 'hogi', 'honge', 'wala', 'wali', 'wale', 'sirf', 'lekin', 'tha', 'thi', 'thay', 'hota', 'hoti', 'hotay',
  'apna', 'apni', 'apne', 'liye', 'saath', 'sath', 'kaise', 'kitna', 'kitni', 'chahiye', 'zaroori', 'zaruri', 'jab',
  'tak', 'mujhe', 'aapko', 'aapki', 'aapka', 'hum', 'humein', 'yahan', 'wahan', 'raha', 'rahi', 'gaya', 'gayi']);

export function replyLang(text: string): ReplyLang {
  const urdu = (text.match(/[؀-ۿ]/g) ?? []).length;
  const latin = (text.match(/[A-Za-z]/g) ?? []).length;
  if (urdu > 0 && urdu >= latin) return 'ur';
  const words = text.toLowerCase().match(/[a-z']+/g) ?? [];
  const roman = words.filter((w) => ROMAN_WORDS.has(w)).length;
  return words.length > 0 && roman / words.length >= 0.15 ? 'roman' : 'en';
}

// ------------------------------------------------------------------ English
/** "Rs 250,000" -> "two lakh fifty thousand rupees"; other numbers with grouping commas the same way, so a voice
 *  never reads "2,50,000" digit by digit. */
export function prepareEnglish(text: string): string {
  const words = (whole: string, frac?: string) => {
    const n = Number(whole.replace(/,/g, ''));
    const w = Number.isSafeInteger(n) ? toEnglishWords(n) : whole;
    return frac ? `${w} point ${[...frac].join(' ')}` : w;
  };
  return text
    .replace(/\b(?:Rs\.?|PKR)\s*(\d[\d,]*)(?:\.(\d+))?/gi, (_, n: string, f?: string) => `${words(n, f)} rupees`)
    .replace(/\b(\d{1,3}(?:,\d{2,3})+)(?:\.(\d+))?/g, (_, n: string, f?: string) => words(n, f))
    .replace(/(\d+(?:\.\d+)?)\s*%/g, '$1 percent');
}

// ------------------------------------------------------------------ Urdu: English letters inside an Urdu reply
// Nawa reads Urdu letters only, so English words in an Urdu reply would be skipped. Abbreviations are spelled out
// with Urdu letter names; common tax words get their usual Urdu spelling; amounts in rupees are moved into Urdu
// order ("Rs 250,000" -> "250,000 روپے", which the normaliser then reads as دو لاکھ پچاس ہزار روپے).
const LETTER_UR: Record<string, string> = {
  A: 'اے', B: 'بی', C: 'سی', D: 'ڈی', E: 'ای', F: 'ایف', G: 'جی', H: 'ایچ', I: 'آئی', J: 'جے', K: 'کے', L: 'ایل', M: 'ایم',
  N: 'این', O: 'او', P: 'پی', Q: 'کیو', R: 'آر', S: 'ایس', T: 'ٹی', U: 'یو', V: 'وی', W: 'ڈبلیو', X: 'ایکس', Y: 'وائی', Z: 'زیڈ',
};
const WORD_UR: Record<string, string> = {
  tax: 'ٹیکس', taxes: 'ٹیکس', return: 'ریٹرن', returns: 'ریٹرن', salary: 'سیلری', income: 'انکم', bonus: 'بونس',
  pension: 'پنشن', zakat: 'زکوٰۃ', wealth: 'ویلتھ', statement: 'اسٹیٹمنٹ', filer: 'فائلر', 'non-filer': 'نان فائلر',
  online: 'آن لائن', portal: 'پورٹل', form: 'فارم', business: 'بزنس', freelance: 'فری لانس', freelancing: 'فری لانسنگ',
  bank: 'بینک', account: 'اکاؤنٹ', employer: 'ایمپلائر', rent: 'رینٹ', iris: 'آئرس', withholding: 'ود ہولڈنگ',
  certificate: 'سرٹیفکیٹ', property: 'پراپرٹی', vehicle: 'وہیکل', deadline: 'ڈیڈ لائن', refund: 'ریفنڈ',
};

/** The English words that will still be skipped after prepareUrdu (shown on the test page). */
export function unreadLatin(prepared: string): string[] {
  return prepared.match(/[A-Za-z][A-Za-z'-]*/g) ?? [];
}

export function prepareUrdu(text: string): string {
  return text
    .replace(/(\d),(?=\d)/g, '$1')            // "2,50,000" (lakh grouping) would split in Nawa's number reader
    .replace(/\b(?:Rs\.?|PKR)\s*(\d+(?:\.\d+)?)/gi, '$1 روپے')
    .replace(/(\d+(?:\.\d+)?)\s*%/g, '$1 فیصد')
    .replace(/[A-Za-z][A-Za-z'-]*/g, (w) => {
      if (/^[A-Z]{2,6}s?$/.test(w)) return [...w.replace(/s$/, '')].map((c) => LETTER_UR[c]).join(' ');   // FBR, NTN, CNIC
      return WORD_UR[w.toLowerCase()] ?? w;
    });
}

// ------------------------------------------------------------------ Nawa normaliser (port of nawa/normalize.py)
const CHAR_MAP: Record<string, string> = {
  'ي': 'ی', 'ى': 'ی', 'ك': 'ک', 'ه': 'ہ', 'ە': 'ہ', 'ة': 'ۃ', 'ۀ': 'ۂ',
  'ـ': '', '‌': '', '‍': '', '‎': '', '‏': '', '﻿': '', ' ': ' ',
};
const DIACRITICS = new Set('ًٌٍَُِّْٰٕٖٓٗ٘');
const PUNCT_MAP: Record<string, string> = {
  '۔': '۔', '.': '۔', '؟': '؟', '?': '؟', '!': '!', '،': '،', ',': '،',
  '؛': '،', ';': '،', ':': '،', '٫': '،', '-': ' ', '–': '،', '—': '،',
  '(': ' ', ')': ' ', '[': ' ', ']': ' ', '{': ' ', '}': ' ', '"': ' ',
  "'": ' ', '“': ' ', '”': ' ', '‘': ' ', '’': ' ', '«': ' ', '»': ' ',
  '*': ' ', '/': ' ', '\\': ' ', '_': ' ', '…': '۔', '٭': ' ', '﴾': ' ', '﴿': ' ',
};
const UNITS = (
  'صفر ایک دو تین چار پانچ چھ سات آٹھ نو دس گیارہ بارہ تیرہ چودہ پندرہ سولہ سترہ ' +
  'اٹھارہ انیس بیس اکیس بائیس تئیس چوبیس پچیس چھبیس ستائیس اٹھائیس انتیس تیس اکتیس ' +
  'بتیس تینتیس چونتیس پینتیس چھتیس سینتیس اڑتیس انتالیس چالیس اکتالیس بیالیس ' +
  'تینتالیس چوالیس پینتالیس چھیالیس سینتالیس اڑتالیس انچاس پچاس اکاون باون ترپن ' +
  'چوون پچپن چھپن ستاون اٹھاون انسٹھ ساٹھ اکسٹھ باسٹھ تریسٹھ چونسٹھ پینسٹھ چھیاسٹھ ' +
  'سڑسٹھ اڑسٹھ انہتر ستر اکہتر بہتر تہتر چوہتر پچھتر چھہتر ستتر اٹھہتر اناسی اسی ' +
  'اکیاسی بیاسی تراسی چوراسی پچاسی چھیاسی ستاسی اٹھاسی نواسی نوے اکانوے بانوے ' +
  'ترانوے چورانوے پچانوے چھیانوے ستانوے اٹھانوے ننانوے'
).split(' ');
const SCALES: [number, string][] = [[1e9, 'ارب'], [1e7, 'کروڑ'], [1e5, 'لاکھ'], [1000, 'ہزار'], [100, 'سو']];

/** A whole number in Urdu words, lakh / crore system (as Nawa was trained). */
export function numberToUrdu(n: number): string {
  if (n < 0) return 'منفی ' + numberToUrdu(-n);
  if (n < 100) return UNITS[n];
  for (const [value, word] of SCALES) {
    if (n >= value) {
      const head = Math.floor(n / value), rest = n % value;
      const out = `${numberToUrdu(head)} ${word}`;
      return rest === 0 ? out : `${out} ${numberToUrdu(rest)}`;
    }
  }
  throw new Error('unreachable');
}

function expandNumber(m: string): string {
  const s = m.replace(/,/g, '');
  let words: string;
  if (s.includes('.')) {
    const [whole, frac] = s.split('.', 2);
    words = numberToUrdu(Number(whole || 0)) + ' اعشاریہ ' + [...frac].map((d) => UNITS[Number(d)]).join(' ');
  } else if ((s.length > 1 && s.startsWith('0')) || s.length > 12) {
    words = [...s].map((d) => UNITS[Number(d)]).join(' ');
  } else {
    words = numberToUrdu(Number(s));
  }
  return ` ${words} `;
}

function isUrduLetter(c: string): boolean {
  const cp = c.codePointAt(0)!;
  if ((cp >= 0x0621 && cp <= 0x063A) || (cp >= 0x0641 && cp <= 0x064A)) return true;
  if ('ٹپچڈڈڑژکگںھہۂۃیےۓٴآأؤئ'.includes(c)) return true;
  return cp >= 0x0671 && cp <= 0x06D3 && /\p{L}/u.test(c);
}

export function nawaNormalize(input: string): string {
  let text = input.normalize('NFKC').normalize('NFC');
  text = [...text].map((c) => CHAR_MAP[c] ?? c).join('');
  text = text.replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660)).replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06F0));
  text = text.replace(/\d+(?:,\d{3})*(?:\.\d+)?/g, expandNumber);
  text = [...text].filter((c) => !DIACRITICS.has(c)).join('');
  let out = '';
  for (const c of text) {
    if (c in PUNCT_MAP) out += PUNCT_MAP[c] === ' ' ? ' ' : ` ${PUNCT_MAP[c]} `;
    else if (isUrduLetter(c)) out += c;
    else out += ' ';
  }
  return out.replace(/\s+/g, ' ').trim()
    .replace(/ ([۔،؟!])/g, '$1')
    .replace(/([۔،؟!])[۔،؟!]+/g, '$1')
    .replace(/^[۔،؟! ]+/, '');
}

// ------------------------------------------------------------------ Nawa tokenizer (port of nawa/tokenizer.py)
const ASPIRATED_BASES = new Set('بپتٹجچدڈڑکگلمنرو');

export function nawaUnits(text: string, strategy: 'grapheme' | 'aspirate'): string[] {
  if (strategy === 'grapheme') return [...text];
  const units: string[] = [];
  for (const c of text) {
    if (c === 'ھ' && units.length && ASPIRATED_BASES.has(units[units.length - 1])) units[units.length - 1] += c;
    else units.push(c);
  }
  return units;
}

export function nawaEncode(text: string, tok: { strategy: 'grapheme' | 'aspirate'; symbols: string[] }): number[] {
  const index = new Map(tok.symbols.map((s, i) => [s, i]));
  return nawaUnits(text, tok.strategy).map((u) => index.get(u) ?? 1);    // 1 = <unk>
}

/** Sentences of at most `max` characters, so the first one can play while the rest are made. */
export function urduChunks(normalized: string, max = 180): string[] {
  const sentences = normalized.split(/(?<=[۔؟!])\s+/).filter(Boolean);
  const chunks: string[] = [];
  for (const s of sentences) {
    if (s.length <= max) { chunks.push(s); continue; }
    let cur = '';
    for (const part of s.split(/(?<=،)\s+|\s+/)) {
      if (cur && cur.length + part.length + 1 > max) { chunks.push(cur); cur = part; } else cur = cur ? `${cur} ${part}` : part;
    }
    if (cur) chunks.push(cur);
  }
  return chunks;
}

// ------------------------------------------------------------------ Sahara's reply as plain text
/** Sahara replies may use Markdown. Read the words, not the marks: links keep their text, web addresses and code
 *  fences are dropped, list bullets and headings lose their symbols, and line breaks end a sentence. */
export function plainForSpeech(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/https?:\/\/\S+/g, ' ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/(\*\*|__|~~)(.+?)\1/g, '$2')
    .replace(/(^|[\s(])[*_](\S(?:.*?\S)?)[*_](?=[\s).,!?؟۔،]|$)/gm, '$1$2')
    .replace(/^[ \t]{0,3}#{1,6}[ \t]+/gm, '')
    .replace(/^[ \t]*>[ \t]?/gm, '')
    .replace(/^[ \t]*(?:[-*+•]|\d+[.)])[ \t]+/gm, '')
    .replace(/^[ \t]*\|?(?:[ \t]*:?-{3,}:?[ \t]*\|)+[ \t]*:?-*:?[ \t]*$/gm, '')          // table separator rows
    .replace(/^[ \t]*\|(.*)\|[ \t]*$/gm, (_, row: string) => row.split('|').map((c) => c.trim()).filter(Boolean).join(', '))
    .replace(/([^.!?؟۔:،,\s])\s*\n+/g, '$1.\n')
    .replace(/\s+/g, ' ')
    .trim();
}

/** English text in sentences (long single utterances can stop early in some browsers). */
export function englishSentences(text: string, max = 220): string[] {
  const out: string[] = [];
  for (const s of text.split(/(?<=[.!?])\s+(?=\S)/)) {
    if (s.length <= max) { if (s.trim()) out.push(s.trim()); continue; }
    let cur = '';
    for (const part of s.split(/(?<=[,;:])\s+|\s+/)) {
      if (cur && cur.length + part.length + 1 > max) { out.push(cur); cur = part; } else cur = cur ? `${cur} ${part}` : part;
    }
    if (cur) out.push(cur);
  }
  return out;
}

/** Split the first piece at a comma (or failing that, between words) so it is at most about `max` characters:
 *  generated voices can start speaking sooner. The rest is unchanged. */
export function shortFirst(chunks: string[], max = 60): string[] {
  if (!chunks.length || chunks[0].length <= max) return chunks;
  const first = chunks[0];
  const comma = first.lastIndexOf(', ', max);
  let cut = comma > 15 ? comma + 1 : first.lastIndexOf(' ', max);
  if (cut <= 0) cut = first.indexOf(' ', max);
  if (cut <= 0) return chunks;
  return [first.slice(0, cut).trim(), first.slice(cut).trim(), ...chunks.slice(1)];
}
