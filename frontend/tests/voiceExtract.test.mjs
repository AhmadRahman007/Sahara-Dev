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
