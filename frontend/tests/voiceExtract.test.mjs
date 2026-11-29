// Tests for reading Sahara's answers out of spoken text (lib/voice/extract.ts, lib/voice/numbers.ts).
// Rule under test: explicit words only; unclear = not sure (never a guess); silent/short + no match = no answer.
//     npm test

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'voice-extract-'));
for (const name of ['numbers', 'extract']) {
  const src = fs.readFileSync(path.join(ROOT, 'lib/voice', `${name}.ts`), 'utf8').replace("from './numbers'", "from './numbers.mjs'");
  const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
  fs.writeFileSync(path.join(tmp, `${name}.mjs`), js);
}
const N = await import(pathToFileURL(path.join(tmp, 'numbers.mjs')).href);
const E = await import(pathToFileURL(path.join(tmp, 'extract.mjs')).href);

const CLIP = { seconds: 3, silent: false };
const ex = (kind, text, clip = CLIP) => E.extractAnswer(kind, text, clip);
const val = (kind, text) => { const r = ex(kind, text); return r.status === 'ok' ? r.value : r.status; };

test('yes / no in English, Urdu script and Roman Urdu', () => {
  const yes = ['Yes, I lived in Pakistan the whole year.', 'Yes.', 'yeah', 'جی ہاں، میں پورا سال پاکستان میں رہا۔', 'ہاں، زکوٰۃ دی تھی',
    'جی، میں نے پچھلے سال ریٹرن جمع کروائی تھی۔', 'Haan ji, time pe file ki thi', 'Ji haan, shaadi shuda hoon', 'bilkul'];
  const no = ['No.', 'No, I am not retired.', "No, I don't have any foreign income.", 'نہیں', 'جی نہیں', 'نہیں، میں ریٹائر نہیں ہوں۔',
    'Ji nahi', 'Nahi, mera koi business nahi hai', 'Nahi, sirf salary hai', 'nahin'];
  for (const t of yes) assert.equal(val('yes_no', t), true, t);
  for (const t of no) assert.equal(val('yes_no', t), false, t);
});

test('yes / no: unclear, contradictory or unrelated answers are "not sure", never a guess', () => {
  for (const t of ["I don't know", 'pata nahi', 'پتہ نہیں', 'maybe', 'Ji haan, nahi', 'I changed jobs in March',
    'Thank you for watching.', 'Married home is a son']) {
    assert.equal(val('yes_no', t), 'not_sure', t);
  }
});

test('silent or very short clips with no match are "no answer heard"', () => {
  assert.equal(ex('yes_no', '', { seconds: 2, silent: true }).status, 'no_answer');
  assert.equal(ex('yes_no', 'Thank you.', { seconds: 0.6, silent: false }).status, 'no_answer');
  assert.equal(ex('amount', '', { seconds: 3, silent: false }).status, 'no_answer');
  // a short clip that DID match is still a real answer
  assert.equal(ex('yes_no', 'No.', { seconds: 0.6, silent: false }).status, 'ok');
});

test('taxpayer type, including negations', () => {
  assert.equal(val('taxpayer_type', 'میں ملازمت کرتا ہوں، تنخواہ لیتا ہوں'), 'salaried');
  assert.equal(val('taxpayer_type', 'Meri apni dukaan hai, karobar karta hoon'), 'business');
  assert.equal(val('taxpayer_type', 'Both, I have a job and a small shop.'), 'both');
  assert.equal(val('taxpayer_type', 'دونوں'), 'both');
  assert.equal(val('taxpayer_type', 'Mera koi business nahi hai, sirf salary hai'), 'salaried');
  assert.equal(val('taxpayer_type', 'No, I only have a salary'), 'salaried');
  assert.equal(val('taxpayer_type', 'Mera koi business nahi hai sirf salary hai'), 'salaried');   // no comma: 'sirf' decides
  assert.equal(val('taxpayer_type', "I don't run a business, I only have a salary"), 'salaried');
  assert.equal(val('taxpayer_type', 'Naukri nahi karta, dukaan hai'), 'business');
  assert.equal(val('taxpayer_type', 'I am a student'), 'not_sure');
});

test('amounts: words, digits, Urdu digits, lakh and crore, fractions', () => {
  const cases = [
    ['بارہ لاکھ روپے', 1_200_000], ['Takreeban pachaas hazar', 50_000], ['ڈیڑھ لاکھ', 150_000],
    ['Twenty five thousand rupees', 25_000], ['twenty-five thousand', 25_000], ['Das hazar rupay', 10_000],
    ['دو لاکھ پچاس ہزار', 250_000], ['Sawa lakh', 125_000], ['sawa do lakh', 225_000], ['saarhe teen lakh', 350_000],
    ['paune do lakh', 175_000], ['Paintees lakh', 3_500_000], ['Forty-five thousand six hundred', 45_600],
    ['one hundred fifty', 150], ['1,50,000', 150_000], ['Rs. 200,000', 200_000], ['۱۵۰۰۰۰ روپے', 150_000],
    ['2.5 lakh', 250_000], ['50k', 50_000], ['about one crore', 10_000_000], ['I got 50,000 rupees bonus', 50_000],
    ['dhai lakh', 250_000], ['ایک لاکھ بیس ہزار', 120_000], ['ninanway hazar', 99_000],
  ];
  for (const [t, v] of cases) assert.equal(val('amount', t), v, t);
});

test('amounts: two different numbers, no number, or an everyday word that is also a number = not sure', () => {
  for (const t of ['salary 1 lakh aur tax 5 hazar', 'I do not remember', 'mere saath', 'I sat with him', 'pata nahi',
    'Thank you for watching.', 'kuch nahi']) {
    assert.equal(val('amount', t), 'not_sure', t);
  }
});

test('counts', () => {
  assert.equal(val('count', 'میرے تین بچے ہیں'), 3);
  assert.equal(val('count', 'Do bachay hain'), 2);
  assert.equal(val('count', 'two children'), 2);
  assert.equal(val('count', '3'), 3);
  assert.equal(val('count', 'mere do'), 'not_sure');      // "do" not next to a number or count word, and not alone
  assert.equal(val('count', '45'), 'not_sure');            // out of range for children
});

test('months', () => {
  assert.equal(val('month', 'مارچ'), 'March');
  assert.equal(val('month', 'October ka bill hai'), 'October');
  assert.equal(val('month', 'June.'), 'June');
  assert.equal(val('month', 'مئی'), 'May');
  assert.equal(val('month', 'March or April'), 'not_sure');
  assert.equal(val('month', 'last month'), 'not_sure');
});

test('the confirmation shows amounts as digits and words, in English and Urdu', () => {
  const r = ex('amount', 'دو لاکھ پچاس ہزار');
  assert.equal(r.english, 'Rs 250,000 (two lakh fifty thousand rupees)');
  assert.equal(r.urdu, 'دو لاکھ پچاس ہزار روپے');
  assert.equal(r.fillText, 'Rs 250,000');
  assert.equal(N.toEnglishWords(12_345_678), 'one crore twenty three lakh forty five thousand six hundred seventy eight');
  assert.equal(N.toUrduWords(1_500_000), 'پندرہ لاکھ');
  const y = ex('yes_no', 'nahi');
  assert.deepEqual([y.english, y.urdu, y.fillText], ['No', 'جی نہیں', 'No']);
});

test('every Urdu number word reads back as its own value', () => {
  for (let n = 1; n <= 99; n++) {
    for (const w of N.URDU_1_99[n]) assert.equal(N.NUMBER_WORDS.get(w), n, `${w} should be ${n}`);
  }
  for (const n of [7, 45, 99, 100, 1_000, 25_000, 250_000, 1_200_000, 35_000_000]) {
    assert.equal(val('amount', N.toUrduWords(n)), n, `round trip ${n}`);
  }
});

// Cases taken from the first real run of the question-set test (2026-11-28, Laiba's microphone).
test('real Whisper output: merged words and misspellings that are still clear', () => {
  assert.equal(val('yes_no', 'حانجی تائم پفائل گئی تھی'), true);
  assert.equal(val('yes_no', 'جیہاں شاتی شاتا ہوں'), true);
  assert.equal(val('amount', 'تقریباً پچاسزار'), 50000);
  assert.equal(val('amount', 'تکریبن پچاسزار'), 50000);
  assert.equal(val('month', 'مارج'), 'March');
  assert.equal(val('count', 'میرے تین مچیاں'), 3);
  assert.equal(val('count', 'دو بچیں'), 2);
});

test('real Whisper output: a number that may be missing its lakh or a digit is "not sure", never shown', () => {
  assert.equal(val('amount', '12 لاف رپی'), 'not_sure');     // said: بارہ لاکھ روپے
  assert.equal(val('amount', 'پن 3000'), 'not_sure');        // said: paintees lakh
  assert.equal(val('amount', 'سو با لگ'), 'not_sure');       // said: sawa lakh
  assert.equal(val('amount', 'میں نے تین سال کرایہ دیا'), 'not_sure');
  assert.equal(val('yes_no', 'جہاں بونس ملا تھا'), 'not_sure');   // "jahan" is not "ji haan"
  assert.equal(val('yes_no', 'جینا'), 'not_sure');
});

test('the new money rules still accept ordinary answers', () => {
  assert.equal(val('amount', 'My salary was 12 lakh'), 1200000);
  assert.equal(val('amount', '50000 tax was deducted'), 50000);
  assert.equal(val('amount', '10,000 ربے'), 10000);
  assert.equal(val('amount', '1.5 لاکھ'), 150000);
  assert.equal(val('amount', 'Rs 3,500,000'), 3500000);
  assert.equal(val('amount', 'پچاس ہزار'), 50000);
  assert.equal(val('amount', 'paanch sau rupay'), 500);
  assert.equal(val('count', 'teen bachay'), 3);
  assert.equal(val('count', 'do'), 2);
});

test('question or answer: only decides which choice comes first', () => {
  const q = ['What counts as business income?', 'Do I need to report my wife\'s gold', 'Is Zakat deducted by the bank counted here',
    'کیا مجھے اپنی بیوی کا سونا بھی بتانا ہوگا', 'اگر میں نے ریٹرن دیر سے جمع کروائی تو کیا ہوگا', 'پرائز بانڈ کو کیسے ظاہر کرنا ہے',
    'Freelancing ki income business income mein aati hai?', 'Bonus ka tax alag se lagta hai؟', 'kya mujhe return file karna zaroori hai',
    '183 دن کا کیا مطلب ہے'];
  const a = ['Yes', 'جی ہاں، میں پورا سال پاکستان میں رہا', 'Nahi, mera koi business nahi hai', 'do lakh', 'No, I don\'t have any foreign income.',
    'Both. I have a job and a small shop.', 'جی نہیں', 'Haan ji, time pe file ki thi'];
  for (const s of q) assert.equal(E.looksLikeQuestion(s, /[\u0600-\u06FF]/.test(s) ? 'ur' : 'en'), true, s);
  for (const s of a) assert.equal(E.looksLikeQuestion(s, /[\u0600-\u06FF]/.test(s) ? 'ur' : 'en'), false, s);
  assert.equal(E.looksLikeQuestion('Is saal nahi', 'ur'), false);        // "not this year"
  assert.equal(E.looksLikeQuestion('Do lakh', 'ur'), false);
});
