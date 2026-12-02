// Read-aloud text preparation (lib/voice/speak/prepare.ts). No browser, no model.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'speak-'));
for (const [src, out, swaps] of [['lib/voice/numbers.ts', 'numbers.mjs', []],
  ['lib/voice/speak/prepare.ts', 'prepare.mjs', [["from '../numbers'", "from './numbers.mjs'"]]]]) {
  let code = fs.readFileSync(path.join(ROOT, src), 'utf8');
  for (const [a, b] of swaps) code = code.replace(a, b);
  fs.writeFileSync(path.join(tmp, out), ts.transpileModule(code, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
}
const P = await import(pathToFileURL(path.join(tmp, 'prepare.mjs')).href);

test('which language a reply is read in', () => {
  assert.equal(P.replyLang('Now, back to my question: did you file a tax return last year?'), 'en');
  assert.equal(P.replyLang('Your salary of Rs 1,200,000 has been noted.'), 'en');
  assert.equal(P.replyLang('اگر ریٹرن دیر سے جمع ہو تو FBR جرمانہ لگا سکتا ہے۔'), 'ur');
  assert.equal(P.replyLang('Ab wapas mere sawal ki taraf: kya aap ne pichle saal return file ki thi?'), 'roman');
  assert.equal(P.replyLang('Aap ki salary Rs 1,200,000 darj kar li gayi hai.'), 'roman');
  assert.equal(P.replyLang('Is it in your name?'), 'en');            // "is", "in" are English too
});

test('English: amounts become words a voice reads well', () => {
  assert.equal(P.prepareEnglish('a bonus of Rs 45,600.'), 'a bonus of forty five thousand six hundred rupees.');
  assert.equal(P.prepareEnglish('Rs 30,000.50'), 'thirty thousand point 5 0 rupees');
  assert.equal(P.prepareEnglish('a total of 30,000.5 rupees'), 'a total of thirty thousand point 5 rupees');
  assert.match(P.prepareEnglish('Rs 1,200,000'), /^twelve lakh rupees$/i);
  assert.match(P.prepareEnglish('2,50,000 rupees'), /^two lakh fifty thousand rupees$/i);
  assert.equal(P.prepareEnglish('5% extra'), '5 percent extra');
  assert.equal(P.prepareEnglish('Keep your NTN ready.'), 'Keep your NTN ready.');
});

test('Urdu: English letters, rupees and lakh-grouped amounts are put into Urdu first', () => {
  assert.equal(P.prepareUrdu('اپنا NTN ساتھ رکھیں'), 'اپنا این ٹی این ساتھ رکھیں');
  assert.equal(P.prepareUrdu('FBR جرمانہ'), 'ایف بی آر جرمانہ');
  assert.equal(P.prepareUrdu('بونس Rs 45,600 ہے'), 'بونس 45600 روپے ہے');
  assert.equal(P.prepareUrdu('فیس 2,50,000 روپے'), 'فیس 250000 روپے');
  assert.equal(P.prepareUrdu('5% کٹوتی'), '5 فیصد کٹوتی');
  assert.equal(P.prepareUrdu('آپ کی Zakat اور income'), 'آپ کی زکوٰۃ اور انکم');
  assert.deepEqual(P.unreadLatin(P.prepareUrdu('یہ xyzzy رہ جائے گا')), ['xyzzy']);
});

test('Nawa number words (lakh / crore system)', () => {
  assert.equal(P.numberToUrdu(0), 'صفر');
  assert.equal(P.numberToUrdu(125), 'ایک سو پچیس');
  assert.equal(P.numberToUrdu(45600), 'پینتالیس ہزار چھ سو');
  assert.equal(P.numberToUrdu(250000), 'دو لاکھ پچاس ہزار');
  assert.equal(P.numberToUrdu(1200000), 'بارہ لاکھ');
  assert.equal(P.numberToUrdu(35000000), 'تین کروڑ پچاس لاکھ');
  assert.equal(P.numberToUrdu(1000000000), 'ایک ارب');
});

test('Nawa normaliser: same rules as nawa/normalize.py', () => {
  const full = P.nawaNormalize(P.prepareUrdu('دو بچوں کی اسکول فیس 2,50,000 روپے اور بونس Rs 45,600 درج کیا گیا ہے۔'));
  assert.equal(full, 'دو بچوں کی اسکول فیس دو لاکھ پچاس ہزار روپے اور بونس پینتالیس ہزار چھ سو روپے درج کیا گیا ہے۔');
  assert.equal(P.nawaNormalize('ہاں، ٹھیک ہے!!!'), 'ہاں، ٹھیک ہے!');
  assert.equal(P.nawaNormalize('عربي ك ه'), 'عربی ک ہ');                     // Arabic letters -> Urdu
  assert.equal(P.nawaNormalize('مُحَمَّد'), 'محمد');                           // diacritics dropped
  assert.equal(P.nawaNormalize('قیمت ۱۲۵ روپے'), 'قیمت ایک سو پچیس روپے');    // Urdu digits
  assert.equal(P.nawaNormalize('شرح 3.75'), 'شرح تین اعشاریہ سات پانچ');
  assert.equal(P.nawaNormalize('فون 0300'), 'فون صفر تین صفر صفر');           // leading zero: digit by digit
  assert.equal(P.nawaNormalize('Latin یہ (قوسین) “اقتباس”'), 'یہ قوسین اقتباس');
  assert.equal(P.nawaNormalize('۔، شروع'), 'شروع');
  assert.equal(P.nawaNormalize('ٹھیک? ہاں.'), 'ٹھیک؟ ہاں۔');
});

test('Nawa tokens: aspirated letters as one unit, unknown symbols as <unk>, sentences as chunks', () => {
  assert.deepEqual(P.nawaUnits('کھانا', 'aspirate'), ['کھ', 'ا', 'ن', 'ا']);
  assert.deepEqual(P.nawaUnits('کھانا', 'grapheme'), ['ک', 'ھ', 'ا', 'ن', 'ا']);
  const tok = { strategy: 'aspirate', symbols: ['<pad>', '<unk>', ' ', 'کھ', 'ا', 'ن'] };
  assert.deepEqual(P.nawaEncode('کھانا ب', tok), [3, 4, 5, 4, 2, 1]);
  assert.deepEqual(P.urduChunks('پہلا جملہ۔ دوسرا؟ تیسرا!'), ['پہلا جملہ۔', 'دوسرا؟', 'تیسرا!']);
  const long = P.urduChunks(Array(60).fill('لفظ').join(' ') + '۔', 50);
  assert.ok(long.length > 1 && long.every((c) => c.length <= 50));
});

test('Sahara replies are read as words, without Markdown marks', () => {
  const md = '## Your result\n\n**Tax payable:** Rs 30,000\n\n- See [ITO s.149](https://fbr.gov.pk/x) for details\n- Keep `NTN` ready\n\n> Note: _estimate_ only';
  assert.equal(P.plainForSpeech(md), 'Your result. Tax payable: Rs 30,000. See ITO s.149 for details. Keep NTN ready. Note: estimate only');
  assert.equal(P.plainForSpeech('آپ کا **ٹیکس** صفر ہے۔\n- اگلا سوال'), 'آپ کا ٹیکس صفر ہے۔ اگلا سوال');
  assert.equal(P.plainForSpeech('| Slab | Rate |\n|---|---|\n| 1 | 5% |'), 'Slab, Rate. 1, 5%');
  assert.equal(P.plainForSpeech('snake_case_word stays'), 'snake_case_word stays');
});

test('English is read one sentence at a time', () => {
  assert.deepEqual(P.englishSentences('One. Two? Three!'), ['One.', 'Two?', 'Three!']);
  const long = P.englishSentences(Array(80).fill('word').join(' ') + '.', 100);
  assert.ok(long.length > 1 && long.every((s) => s.length <= 100));
  assert.deepEqual(P.englishSentences('Rs 1.5 is fine.'), ['Rs 1.5 is fine.']);
});

test('Supertonic text input: same rules as the upstream web helper', async () => {
  const code = fs.readFileSync(path.join(ROOT, 'lib/voice/speak/supertonicText.ts'), 'utf8');
  fs.writeFileSync(path.join(tmp, 'supertonicText.mjs'), ts.transpileModule(code, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
  const S = await import(pathToFileURL(path.join(tmp, 'supertonicText.mjs')).href);
  assert.equal(S.supertonicText('Hello world'), '<en>Hello world.</en>');
  assert.equal(S.supertonicText('Tax — “final” [s.149] , ok !'), '<en>Tax - "final" s.149 , ok!</en>');
  assert.equal(S.supertonicText('Email me @ home, e.g., now'), '<en>Email me at home, for example, now.</en>');
  assert.equal(S.supertonicText('Done?'), '<en>Done?</en>');
  const indexer = Array.from({ length: 128 }, (_, i) => i + 1000);
  assert.deepEqual(S.supertonicIds('<e', indexer), [1060, 1101]);
  assert.deepEqual(S.supertonicIds('é', indexer), [-1]);                       // outside the indexer
});

test('the first spoken piece is short, so a generated voice starts sooner', () => {
  assert.deepEqual(P.shortFirst(['Short one.', 'Next.']), ['Short one.', 'Next.']);
  const s = 'Your salary of twelve lakh rupees has been noted, and I will work out the tax once all your answers are in.';
  assert.deepEqual(P.shortFirst([s, 'Next.'], 60), ['Your salary of twelve lakh rupees has been noted,', 'and I will work out the tax once all your answers are in.', 'Next.']);
  const noComma = P.shortFirst(['one two three four five six seven eight nine ten eleven twelve thirteen fourteen'], 30);
  assert.ok(noComma[0].length <= 30 && noComma.join(' ') === 'one two three four five six seven eight nine ten eleven twelve thirteen fourteen');
});
