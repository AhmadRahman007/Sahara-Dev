// FILE: frontend/lib/voice/numbers.ts | SAHARA VOICE: NUMBER WORDS (English, Urdu script, Roman Urdu) <-> VALUES
//
// Plain tables and plain code, no model. Used to read amounts and counts out of a spoken answer, and to show an
// amount back as digits AND words in the confirmation ("Rs 250,000: two lakh fifty thousand / دو لاکھ پچاس ہزار").
// The Urdu tables are one row per number so a native speaker can check them line by line.

/** 1..99 as [Urdu script, Roman Urdu spellings...]. Index = the number. */
export const URDU_1_99: [string, ...string[]][] = [
  ['', ''],
  ['ایک', 'ek', 'aik'], ['دو', 'do'], ['تین', 'teen', 'tin'], ['چار', 'char', 'chaar'], ['پانچ', 'panch', 'paanch'],
  ['چھ', 'chhe', 'che', 'chay', 'chhay'], ['سات', 'saat', 'sat'], ['آٹھ', 'aath', 'ath'], ['نو', 'nau'], ['دس', 'das'],
  ['گیارہ', 'gyarah', 'gyara', 'giyara'], ['بارہ', 'barah', 'bara', 'baara'], ['تیرہ', 'terah', 'tera'],
  ['چودہ', 'chodah', 'choda', 'chaudah'], ['پندرہ', 'pandrah', 'pandra'], ['سولہ', 'solah', 'sola'],
  ['سترہ', 'satrah', 'satra'], ['اٹھارہ', 'atharah', 'athara'], ['انیس', 'unees', 'unnees', 'unis'], ['بیس', 'bees', 'bis'],
  ['اکیس', 'ikkees', 'ikees'], ['بائیس', 'baees', 'bais', 'baais'], ['تئیس', 'teyees', 'teis', 'tayees'],
  ['چوبیس', 'chaubees', 'chobees', 'chobis'], ['پچیس', 'pachees', 'pachis'], ['چھبیس', 'chhabbees', 'chabees', 'chabbis'],
  ['ستائیس', 'sattaees', 'satais', 'sataees'], ['اٹھائیس', 'athaees', 'athais', 'atthais'], ['انتیس', 'untees', 'untis'],
  ['تیس', 'tees', 'tis'], ['اکتیس', 'iktees', 'iktis'], ['بتیس', 'battees', 'batees', 'battis'],
  ['تینتیس', 'taintees', 'tentees', 'tentis'], ['چونتیس', 'chauntees', 'chontees', 'chontis'],
  ['پینتیس', 'paintees', 'pentees', 'pentis'], ['چھتیس', 'chhattees', 'chatees', 'chattis'],
  ['سینتیس', 'saintees', 'sentees', 'sentis'], ['اڑتیس', 'artees', 'artis'], ['انتالیس', 'untalees', 'untalis'],
  ['چالیس', 'chalees', 'chalis'], ['اکتالیس', 'iktalees', 'iktalis'], ['بیالیس', 'bayalees', 'biyalis', 'bayalis'],
  ['تینتالیس', 'taintalees', 'tentalis'], ['چوالیس', 'chawalees', 'chawalis'], ['پینتالیس', 'paintalees', 'pentalis'],
  ['چھیالیس', 'chhiyalees', 'chiyalis'], ['سینتالیس', 'saintalees', 'sentalis'], ['اڑتالیس', 'artalees', 'artalis'],
  ['انچاس', 'unchaas', 'unchas'], ['پچاس', 'pachaas', 'pachas'], ['اکیاون', 'ikyawan', 'ikyavan'], ['باون', 'bawan', 'baawan'],
  ['ترپن', 'tirpan', 'tarpan'], ['چون', 'chawan', 'chauvan'], ['پچپن', 'pachpan'], ['چھپن', 'chhappan', 'chappan'],
  ['ستاون', 'sattawan', 'satawan'], ['اٹھاون', 'athawan', 'atthawan'], ['انسٹھ', 'unsath'], ['ساٹھ', 'saath', 'sath'],
  ['اکسٹھ', 'iksath'], ['باسٹھ', 'basath'], ['ترسٹھ', 'tirsath'], ['چونسٹھ', 'chaunsath', 'chonsath'],
  ['پینسٹھ', 'painsath', 'pensath'], ['چھیاسٹھ', 'chhiyasath', 'chiyasath'], ['سڑسٹھ', 'sarsath'], ['اڑسٹھ', 'arsath'],
  ['انہتر', 'unhattar'], ['ستر', 'sattar', 'satar'], ['اکہتر', 'ikhattar'], ['بہتر', 'bahattar'], ['تہتر', 'tihattar'],
  ['چوہتر', 'chauhattar', 'chohattar'], ['پچھتر', 'pachhattar', 'pachattar'], ['چھہتر', 'chhihattar', 'chihattar'],
  ['ستتر', 'sattattar'], ['اٹھہتر', 'athhattar', 'athattar'], ['اناسی', 'unasi', 'unnasi'], ['اسی', 'assi', 'asi'],
  ['اکیاسی', 'ikyasi'], ['بیاسی', 'bayasi', 'biyasi'], ['تراسی', 'tirasi'], ['چوراسی', 'chaurasi', 'chorasi'],
  ['پچاسی', 'pachasi'], ['چھیاسی', 'chhiyasi'], ['ستاسی', 'sattasi'], ['اٹھاسی', 'athasi'], ['نواسی', 'navasi', 'nawasi'],
  ['نوے', 'nawway', 'nabbe', 'nawe'], ['اکیانوے', 'ikyanway', 'ikyanwe'], ['بانوے', 'banway', 'banwe'],
  ['ترانوے', 'tiranway', 'tiranwe'], ['چورانوے', 'chauranway', 'chauranwe'], ['پچانوے', 'pachanway', 'pachanwe'],
  ['چھیانوے', 'chhiyanway', 'chhiyanwe'], ['ستانوے', 'sattanway', 'sattanwe'], ['اٹھانوے', 'athanway', 'athanwe'],
  ['ننانوے', 'ninanway', 'ninanwe'],
];

const EN_ONES = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve',
  'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen'];
const EN_TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety'];

/** Words that multiply what came before them. */
export const MULTIPLIERS: Record<string, number> = {
  hundred: 100, sau: 100, 'سو': 100,
  thousand: 1_000, hazar: 1_000, hazaar: 1_000, hazār: 1_000, 'ہزار': 1_000, k: 1_000,
  lakh: 100_000, lakhs: 100_000, lac: 100_000, lacs: 100_000, laakh: 100_000, 'لاکھ': 100_000,
  million: 1_000_000, millions: 1_000_000,
  crore: 10_000_000, crores: 10_000_000, karor: 10_000_000, karod: 10_000_000, 'کروڑ': 10_000_000,
};

/** Fractions spoken before a number or a multiplier: derh lakh = 1.5 lakh, sawa do lakh = 2.25 lakh. */
export const STANDALONE_FRACTIONS: Record<string, number> = {
  derh: 1.5, dedh: 1.5, 'ڈیڑھ': 1.5, dhai: 2.5, dhaai: 2.5, 'ڈھائی': 2.5, half: 0.5, aadha: 0.5, 'آدھا': 0.5,
};
export const FRACTION_MODIFIERS: Record<string, number> = {
  sawa: 0.25, 'سوا': 0.25, sarhe: 0.5, saade: 0.5, sade: 0.5, saarhe: 0.5, 'ساڑھے': 0.5, paune: -0.25, 'پونے': -0.25,
};

/** Every single word that is a plain number 0..99. */
export const NUMBER_WORDS: Map<string, number> = (() => {
  const m = new Map<string, number>();
  EN_ONES.forEach((w, i) => m.set(w, i));
  EN_TENS.forEach((w, i) => { if (w) m.set(w, i * 10); });
  URDU_1_99.forEach((spellings, n) => { if (n > 0) spellings.forEach((s) => { if (s) m.set(s, n); }); });
  m.set('صفر', 0); m.set('sifar', 0); m.set('zero', 0);
  return m;
})();

/** Read a number from words like "twenty five" or "forty-five" (already split into tokens). */
export function englishCompound(a: string, b: string): number | null {
  const t = EN_TENS.indexOf(a), o = EN_ONES.indexOf(b);
  return t >= 2 && o >= 1 && o <= 9 ? t * 10 + o : null;
}

// ------------------------------------------------------------------ value -> words (for the confirmation)
function below100En(n: number): string {
  if (n < 20) return EN_ONES[n];
  return EN_TENS[Math.floor(n / 10)] + (n % 10 ? ` ${EN_ONES[n % 10]}` : '');
}

function groups(n: number): [number, string, string][] {
  // Pakistani grouping: crore, lakh, thousand, hundred, rest
  const out: [number, string, string][] = [];
  const crore = Math.floor(n / 10_000_000); n %= 10_000_000;
  const lakh = Math.floor(n / 100_000); n %= 100_000;
  const thousand = Math.floor(n / 1_000); n %= 1_000;
  const hundred = Math.floor(n / 100); n %= 100;
  if (crore) out.push([crore, 'crore', 'کروڑ']);
  if (lakh) out.push([lakh, 'lakh', 'لاکھ']);
  if (thousand) out.push([thousand, 'thousand', 'ہزار']);
  if (hundred) out.push([hundred, 'hundred', 'سو']);
  if (n) out.push([n, '', '']);
  return out;
}

/** 250000 -> "two lakh fifty thousand". Whole numbers up to 99 crore. */
export function toEnglishWords(value: number): string {
  const n = Math.round(value);
  if (n === 0) return 'zero';
  if (n >= 1_000_000_000) return n.toLocaleString('en-US');
  return groups(n).map(([k, en]) => (k >= 100 ? toEnglishWords(k) : below100En(k)) + (en ? ` ${en}` : '')).join(' ');
}

/** 250000 -> "دو لاکھ پچاس ہزار". */
export function toUrduWords(value: number): string {
  const n = Math.round(value);
  if (n === 0) return 'صفر';
  if (n >= 1_000_000_000) return n.toLocaleString('en-US');
  return groups(n).map(([k, , ur]) => (k >= 100 ? toUrduWords(k) : URDU_1_99[k][0]) + (ur ? ` ${ur}` : '')).join(' ');
}

/** 250000 -> "250,000" (the grouping FBR forms use). */
export function toDigits(value: number): string {
  return Math.round(value).toLocaleString('en-US');
}
