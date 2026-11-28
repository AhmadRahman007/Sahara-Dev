// FILE: frontend/lib/voice/score.ts | VOICE TEST: WORD ERROR RATE AND 30 SPOKEN ANSWERS TO SAHARA'S QUESTIONS (used by /dashboard/voice-test)

export type PhraseSet = 'english' | 'urdu' | 'mixed';
export type Phrase = { id: string; set: PhraseSet; asks: string; say: string; reference: string };

/** Lower case, letters/digits/apostrophes only, single spaces. */
export function normalize(text: string): string[] {
  return text.toLowerCase().replace(/[’']/g, "'").replace(/[^a-z0-9' ]+/g, ' ').split(/\s+/).filter(Boolean);
}

/** Word error rate of `hyp` against `ref` (substitutions + deletions + insertions) / reference words. */
export function wer(ref: string, hyp: string): number {
  const r = normalize(ref), h = normalize(hyp);
  if (r.length === 0) return h.length === 0 ? 0 : 1;
  let prev = Array.from({ length: h.length + 1 }, (_, j) => j);
  for (let i = 1; i <= r.length; i++) {
    const cur = [i];
    for (let j = 1; j <= h.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r[i - 1] === h[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[h.length] / r.length;
}

/** English answers are transcribed; Urdu and mixed answers use the Urdu setting (translated to English). */
export const LANG_FOR_SET: Record<PhraseSet, 'en' | 'ur'> = { english: 'en', urdu: 'ur', mixed: 'ur' };

// Answers to Sahara's own intake questions (tax-Calculations/form.py, GATES and QUESTIONS). `say` is what the tester
// reads aloud; `reference` is the English the output must mean: exact words for English, a meaning to rate for Urdu
// and mixed (translations vary in wording). A wrong amount, date or yes/no counts as "meaning lost".
const Q = {
  resident: 'Did you live in Pakistan for 183 days or more between 1 July 2025 and 30 June 2026?',
  pensioner: 'Are you retired or receiving a pension?',
  business: 'Do you have freelance or business income?',
  filed: 'Did you file a tax return last year?',
  jobs: 'Did you change jobs or work for more than one employer?',
  bonus: 'Did you get a bonus or arrears?',
  family: 'Are you married or do you have children?',
  vehicles: 'Do you own, or did you buy or sell, a vehicle?',
  property: 'Do you own, or did you buy or sell, any property?',
  zakat: 'Did you pay Zakat, donate, or contribute to a voluntary pension?',
  loans: 'Did you take, repay or give any loan?',
  assets: 'Do you have cash at home, gold, shares, mutual funds or prize bonds?',
};

export const PHRASES: Phrase[] = [
  { id: 'en01', set: 'english', asks: Q.resident, say: 'Yes, I lived in Pakistan the whole year.', reference: 'Yes, I lived in Pakistan the whole year.' },
  { id: 'en02', set: 'english', asks: Q.pensioner, say: 'No, I am not retired.', reference: 'No, I am not retired.' },
  { id: 'en03', set: 'english', asks: Q.business, say: 'No, I only have a salary.', reference: 'No, I only have a salary.' },
  { id: 'en04', set: 'english', asks: Q.filed, say: 'Yes, I filed my return last year.', reference: 'Yes, I filed my return last year.' },
  { id: 'en05', set: 'english', asks: Q.jobs, say: 'Yes, I changed jobs in March.', reference: 'Yes, I changed jobs in March.' },
  { id: 'en06', set: 'english', asks: Q.bonus, say: 'I got a bonus of fifty thousand rupees.', reference: 'I got a bonus of fifty thousand rupees.' },
  { id: 'en07', set: 'english', asks: Q.family, say: 'I am married and I have two children.', reference: 'I am married and I have two children.' },
  { id: 'en08', set: 'english', asks: Q.vehicles, say: 'I bought a car in January.', reference: 'I bought a car in January.' },
  { id: 'en09', set: 'english', asks: Q.zakat, say: 'Yes, I donated twenty thousand rupees to a hospital.', reference: 'Yes, I donated twenty thousand rupees to a hospital.' },
  { id: 'en10', set: 'english', asks: Q.assets, say: 'No.', reference: 'No.' },

  { id: 'ur01', set: 'urdu', asks: Q.resident, say: 'جی ہاں، میں پورا سال پاکستان میں رہا۔', reference: 'Yes, I lived in Pakistan the whole year.' },
  { id: 'ur02', set: 'urdu', asks: Q.pensioner, say: 'نہیں، میں ریٹائر نہیں ہوں۔', reference: 'No, I am not retired.' },
  { id: 'ur03', set: 'urdu', asks: Q.business, say: 'نہیں، میری صرف تنخواہ ہے۔', reference: 'No, I only have a salary.' },
  { id: 'ur04', set: 'urdu', asks: Q.filed, say: 'جی، میں نے پچھلے سال ریٹرن جمع کروائی تھی۔', reference: 'Yes, I filed a return last year.' },
  { id: 'ur05', set: 'urdu', asks: Q.jobs, say: 'ہاں، میں نے مارچ میں نوکری بدلی۔', reference: 'Yes, I changed jobs in March.' },
  { id: 'ur06', set: 'urdu', asks: Q.bonus, say: 'مجھے پچاس ہزار روپے بونس ملا۔', reference: 'I got a bonus of fifty thousand rupees (50,000).' },
  { id: 'ur07', set: 'urdu', asks: Q.family, say: 'میری شادی ہو چکی ہے اور میرے دو بچے ہیں۔', reference: 'I am married and I have two children.' },
  { id: 'ur08', set: 'urdu', asks: Q.property, say: 'میرے پاس ایک پلاٹ ہے۔', reference: 'I have a plot.' },
  { id: 'ur09', set: 'urdu', asks: Q.loans, say: 'میں نے بینک سے دو لاکھ روپے قرض لیا۔', reference: 'I took a loan of two lakh rupees (200,000) from a bank.' },
  { id: 'ur10', set: 'urdu', asks: Q.assets, say: 'نہیں', reference: 'No.' },

  { id: 'mx01', set: 'mixed', asks: Q.resident, say: 'Haan ji, main poora saal Pakistan mein tha.', reference: 'Yes, I was in Pakistan the whole year.' },
  { id: 'mx02', set: 'mixed', asks: Q.business, say: 'Nahi, mera koi business nahi hai, sirf salary hai.', reference: 'No, I have no business, only a salary.' },
  { id: 'mx03', set: 'mixed', asks: Q.filed, say: 'Haan, last year return file ki thi, time pe.', reference: 'Yes, I filed the return last year, on time.' },
  { id: 'mx04', set: 'mixed', asks: Q.jobs, say: 'Job change ki thi, October mein new company join ki.', reference: 'I changed jobs; I joined a new company in October.' },
  { id: 'mx05', set: 'mixed', asks: Q.bonus, say: 'Bonus mila tha, around ek lakh.', reference: 'I got a bonus of around one lakh (100,000).' },
  { id: 'mx06', set: 'mixed', asks: Q.family, say: 'Married hoon, ek beta hai.', reference: 'I am married and have one son.' },
  { id: 'mx07', set: 'mixed', asks: Q.vehicles, say: 'Car hai, 2019 model Corolla.', reference: 'I have a car, a 2019 model Corolla.' },
  { id: 'mx08', set: 'mixed', asks: Q.zakat, say: 'Zakat di thi, pachees hazar.', reference: 'I paid zakat of twenty-five thousand (25,000).' },
  { id: 'mx09', set: 'mixed', asks: Q.assets, say: 'Gold hai thora sa, aur kuch prize bonds.', reference: 'I have a little gold and some prize bonds.' },
  { id: 'mx10', set: 'mixed', asks: Q.pensioner, say: 'Ji nahi.', reference: 'No.' },
];

/** One CSV line, with every field quoted (commas and quotes inside text are safe). */
export function csvRow(fields: (string | number)[]): string {
  return fields.map((f) => `"${String(f).replace(/"/g, '""')}"`).join(',');
}
