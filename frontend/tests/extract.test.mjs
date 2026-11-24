// The browser parts of the document reader: document type (must equal scikit-learn), checks, masking and scoring.
// The field tagger runs on the reader service; its parity with training is checked in services/extract/test_reader.py.
//     npm test
// fixtures_extract.json is written from Python (training/documents): scikit-learn's document-type probabilities.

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
for (const f of ['docType', 'checks', 'schema', 'evaluate']) {
  const js = ts.transpileModule(fs.readFileSync(path.join(ROOT, `lib/extract/${f}.ts`), 'utf8'),
    { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
    .replace(/from '\.\/(\w+)'/g, "from './$1.mjs'");
  fs.writeFileSync(path.join(tmp, `${f}.mjs`), js);
}
const { classify } = await import(path.join(tmp, 'docType.mjs'));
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
