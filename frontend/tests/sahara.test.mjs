// Tests for lib/sahara/filing.ts: Sahara's questions, upload slots and draft-return arithmetic.
//     node --test tests/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'sahara-'));
const src = fs.readFileSync(path.join(ROOT, 'lib/sahara/filing.ts'), 'utf8');
fs.writeFileSync(path.join(tmp, 'filing.mjs'),
  ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
const F = await import(path.join(tmp, 'filing.mjs'));

const doc = (fields) => ({ name: 'x', fields, confirmed: true });

test('questions: salaried path skips the business-profit question; changing the type drops answers that no longer apply', () => {
  let a = {};
  assert.equal(F.nextQuestion(a).id, 'kind');
  a = { kind: 'salaried' };
  assert.equal(F.nextQuestion(a).id, 'employers');
  a = F.cleanAnswers({ kind: 'business', employers: '2' });
  assert.deepEqual(a, { kind: 'business' });
  assert.equal(F.nextQuestion(a).id, 'profit');
});

test('slots follow the answers: two employers give two salary slots; "no" answers give none', () => {
  const s = F.slotsFor({ kind: 'salaried', employers: '2', bank_profit: 'yes', phone: 'no', electricity: 'yes', vehicle: 'no',
    vps: 'no', donation: 'no', paid_tax: 'no', dividends: 'no' });
  assert.deepEqual(s.map((x) => x.id), ['salary_1', 'salary_2', 'bank', 'electricity']);
  assert.equal(s[2].docType, 'bank_tax_certificate');
});

test('medical allowance is exempt up to 10% of basic pay', () => {
  assert.deepEqual(F.taxableSalary({ GROSS: '2,300,000', BASIC: '1,000,000', MEDICAL: '150,000' }), { amount: 2200000, exemptMedical: 100000 });
  assert.deepEqual(F.taxableSalary({ GROSS: '1,200,000' }), { amount: 1200000, exemptMedical: 0 });
});

test('draft inputs: income, credits, adjustable tax and separately taxed bank profit', () => {
  const answers = { kind: 'salaried', employers: '1', bank_profit: 'yes', phone: 'yes', electricity: 'no', vehicle: 'no',
    vps: 'yes', donation: 'yes', paid_tax: 'no', dividends: 'no' };
  const board = {
    salary_1: [doc({ ISSUER: 'ABC', GROSS: '2,200,000', TAX: '100,000' })],
    bank: [doc({ ISSUER: 'Meezan Bank', PROFIT: '97,715.15', TAX: '15,875.58', ZAKAT: '2,500' })],
    phone: [doc({ ISSUER: 'CMPak Limited', SECTION: '236', TAX: '2131.32' })],
    vps: [doc({ AMOUNT: '220,000' })],
    donation: [{ name: 'unconfirmed', fields: { AMOUNT: '50,000' }, confirmed: false }],
  };
  const d = F.draftInputs(answers, board);
  assert.equal(d.income, 2200000);
  assert.equal(d.zakat, 2500);
  assert.equal(d.vps, 220000);
  assert.equal(d.donation, 0); // not confirmed: left out
  assert.deepEqual(d.missing, ['Donation receipts']);
  assert.deepEqual(d.adjustable.map((l) => [l.ref, l.amount]), [['s.149', 100000], ['s.236', 2131.32]]);
  assert.equal(d.separate[0].ref, 's.151');
  assert.equal(d.separate[0].amount, 97715.15);
});

test('bottom line: refund when more was deducted than the tax, payable otherwise', () => {
  const inputs = { adjustable: [{ amount: 100000 }, { amount: 2131.32 }] };
  assert.deepEqual(F.bottomLine(104400, inputs), { alreadyPaid: 102131.32, payable: 2268.68, refund: 0 });
  assert.deepEqual(F.bottomLine(90000, inputs), { alreadyPaid: 102131.32, payable: 0, refund: 12131.32 });
});

test('business owner: income is the profit they entered', () => {
  const d = F.draftInputs({ kind: 'business', profit: '1600000' }, {});
  assert.equal(d.kind, 'business');
  assert.equal(d.income, 1600000);
});
