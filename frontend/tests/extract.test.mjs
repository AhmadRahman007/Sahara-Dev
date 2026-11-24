// The browser's document reader must do exactly what the Python training code does.
//     npm test
// fixtures_extract.json is written from Python (training/documents): scikit-learn's document-type probabilities, and
// the Python tokenizer's word pieces, offsets and windows for the same documents.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'extract-'));
for (const f of ['docType', 'tagger', 'checks', 'schema', 'evaluate']) {
  const js = ts.transpileModule(fs.readFileSync(path.join(ROOT, `lib/extract/${f}.ts`), 'utf8'),
    { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
    .replace(/from '\.\/(\w+)'/g, "from './$1.mjs'");
  fs.writeFileSync(path.join(tmp, `${f}.mjs`), js);
}
const { classify } = await import(path.join(tmp, 'docType.mjs'));
const { toPieces, windows, decode, bestPerField, whole } = await import(path.join(tmp, 'tagger.mjs'));
const { checkFields, toAmount, yearMonth } = await import(path.join(tmp, 'checks.mjs'));
const FX = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests/fixtures_extract.json'), 'utf8'));
const MODEL = JSON.parse(fs.readFileSync(path.join(ROOT, 'public/models/m1a_doctype.json'), 'utf8'));

test('document type: same probabilities as scikit-learn on 40 test documents', () => {
  let worst = 0;
  for (const { text, probs } of FX.doctype) {
    const got = classify(MODEL, text);
    for (const { type, p } of got.ranked) worst = Math.max(worst, Math.abs(p - probs[MODEL.classes.indexOf(type)]));
  }
  assert.ok(worst < 1e-6, `largest difference ${worst}`);
});

// A WordPiece tokenizer from the vocabulary the fixtures were made with (training/documents/models/m1b_smoke),
// greedy longest-match like BERT's.
const vocabPath = path.join(ROOT, 'tests/fixtures_vocab.json'); // the smoke model's vocabulary
const haveVocab = fs.existsSync(vocabPath);
function wordPiecer() {
  const tj = JSON.parse(fs.readFileSync(vocabPath, 'utf8'));
  const vocab = new Map(Object.entries(tj.model.vocab));
  return {
    unk: '[UNK]',
    toId: (t) => vocab.get(t),
    tokenize(word) {
      if (word.length > 100) return ['[UNK]'];
      const out = [];
      let start = 0;
      while (start < word.length) {
        let end = word.length, cur = null;
        while (start < end) {
          const sub = (start > 0 ? '##' : '') + word.slice(start, end);
          if (vocab.has(sub)) { cur = sub; break; }
          end--;
        }
        if (!cur) return ['[UNK]'];
        out.push(cur);
        start = end;
      }
      return out;
    },
  };
}

test('word pieces, offsets and windows: identical to the Python tokenizer', { skip: !haveVocab && 'smoke model not built' }, () => {
  const wp = wordPiecer();
  const tj = JSON.parse(fs.readFileSync(vocabPath, 'utf8'));
  const CLS = tj.model.vocab['[CLS]'], SEP = tj.model.vocab['[SEP]'];
  for (const { text, windows: want } of FX.pieces) {
    const pieces = toPieces(text, wp);
    const wins = windows(pieces.length, 128, 32);
    assert.equal(wins.length, want.length, 'number of windows');
    wins.forEach((w, i) => {
      const ids = [CLS, ...pieces.slice(w.from, w.to).map((p) => p.id), SEP];
      assert.deepEqual(ids, want[i].ids, `window ${i} ids`);
      const offs = pieces.slice(w.from, w.to).map((p) => [p.start, p.end]);
      assert.deepEqual(offs, want[i].offsets.slice(1, -1), `window ${i} offsets`);
    });
  }
});

test('decoding: gold tags in, the right field values out', () => {
  const text = 'Gross Salary: 2,450,000\nIncome Tax Deducted: 272,400';
  const pieces = [
    { id: 1, start: 0, end: 5 }, { id: 2, start: 6, end: 12 }, { id: 3, start: 12, end: 13 },
    { id: 4, start: 14, end: 15 }, { id: 5, start: 15, end: 16 }, { id: 6, start: 16, end: 19 }, { id: 7, start: 19, end: 20 }, { id: 8, start: 20, end: 23 },
    { id: 9, start: 24, end: 30 }, { id: 10, start: 31, end: 34 }, { id: 11, start: 35, end: 43 }, { id: 12, start: 43, end: 44 },
    { id: 13, start: 45, end: 48 }, { id: 14, start: 48, end: 49 }, { id: 15, start: 49, end: 52 },
  ];
  const tags = ['O', 'B-GROSS', 'I-GROSS', 'B-TAX', 'I-TAX'];
  const gold = [0, 0, 0, 1, 2, 2, 2, 2, 0, 0, 0, 0, 3, 4, 4];
  const row = (t) => Float32Array.from(tags.map((_, k) => (k === t ? 0.9 : 0.1 / (tags.length - 1))));
  const probs = [[row(0), ...gold.map(row), row(0)]];
  const fields = bestPerField(text, decode(text, pieces, windows(pieces.length), probs, tags));
  assert.equal(fields.GROSS.value, '2,450,000');
  assert.equal(fields.TAX.value, '272,400');
});

test('span growing and trimming: same as Python on 3,000 partial spans (clean and OCR text)', () => {
  let bad = 0;
  for (const c of FX.whole) {
    const got = whole(c.text, c.s, c.e);
    if (got[0] !== c.want[0] || got[1] !== c.want[1]) bad++;
  }
  assert.equal(bad, 0, `${bad} differ`);
});

test('checks: amounts, months and the sums that must add up', () => {
  assert.equal(toAmount('Rs. 2,450,000/-'), 2450000);
  assert.equal(toAmount('2,450,000.00'), 2450000);
  assert.equal(toAmount('two lakh'), undefined);
  assert.deepEqual(yearMonth('AUG-2025'), { y: 2025, m: 8 });
  assert.deepEqual(yearMonth('08-10-2025'), { y: 2025, m: 10 });
  assert.deepEqual(yearMonth('June 30, 2026'), { y: 2026, m: 6 });
  assert.equal(checkFields('salary_certificate', { GROSS: '2,450,000', BASIC: '1,500,000', TAX: '272,400' }).length, 0);
  assert.equal(checkFields('salary_certificate', { GROSS: '245,000', BASIC: '1,500,000' })[0].field, 'BASIC');
  assert.equal(checkFields('invoice', { VALUE_EXCL: '100,000', SALES_TAX: '18,000', TOTAL: '118,000' }).length, 0);
  assert.equal(checkFields('invoice', { VALUE_EXCL: '100,000', SALES_TAX: '18,000', TOTAL: '181,000' })[0].field, 'TOTAL');
  assert.equal(checkFields('electricity_bill', { PERIOD: 'MAR-2025', AMOUNT: '9,000', TAX: '600' })[0].field, 'PERIOD');
  assert.equal(checkFields('electricity_bill', { PERIOD: 'MAR-2026', AMOUNT: '9,000', TAX: '600' }).length, 0);
});

const { mask, scoreDoc } = await import(path.join(tmp, 'evaluate.mjs'));

test('masking: holder name, CNIC and long numbers hidden; amounts kept; gold masked the same way still matches', () => {
  const names = ['Muhammad Ahmed Rehman', 'Ahmed', 'Rehman'];
  const t = mask('Account Title: AHMED REHMAN\nCNIC 61101-1234567-1  IBAN PK36SCBL0000001123456702\nA/C 0123456789012\nClosing 2,450,000', names);
  assert.doesNotMatch(t, /AHMED|REHMAN|1234567|1123456702|456789/i);
  assert.match(t, /Closing 2,450,000/);
  const account = mask('0123456789012', names);
  assert.ok(t.includes(account));
  const s = scoreDoc({ id: 'x', docType: 'bank_statement', method: 'pdf-text', kind: 'pdf', text: t, addedAt: '',
    gold: { ACCOUNT: account, CLOSING: '2,450,000', OPENING: null } }, { ACCOUNT: account, CLOSING: '2450000.00', OPENING: '5' });
  assert.deepEqual([s.amount, s.absent], [[1, 1], [1, 1]]);
});
