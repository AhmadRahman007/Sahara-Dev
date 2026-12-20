// Nisaab's page: the headline, grouped questions and "how to balance it" (lib/nisaabHints.ts), on Nisaab's real
// answer for the made-up Sana Iqbal (three statements) with the two slips made in the live test on 6 Dec 2026:
// the car entered as "Suzuki Alto" on 1 July and "Suzuki Alto 2019" at the end, and the loan to Kamran under debts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hints-'));
fs.writeFileSync(path.join(tmp, 'h.mjs'), ts.transpileModule(fs.readFileSync(path.join(ROOT, 'lib/nisaabHints.ts'), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
const H = await import(pathToFileURL(path.join(tmp, 'h.mjs')).href);
const R = JSON.parse(fs.readFileSync(path.join(ROOT, 'tests/fixtures/nisaab_sana_slips.json'), 'utf8'));

const REGS = {
  openCash: '25000', closeCash: '35000',
  openAssets: [{ name: 'Suzuki Alto', head: 'motor_vehicle', value: '1600000' }],
  closeAssets: [{ name: 'Suzuki Alto 2019', head: 'motor_vehicle', value: '1600000' },
    { name: 'Gold', head: 'precious_possession', value: '450000' }],
  openDebts: [], closeDebts: [{ name: 'Loan to Kamran Shahid', head: 'loan', value: '100000' }], cashSpent: [],
};

test('headline: what Nisaab did by itself across the three statements', () => {
  const groups = H.groupQuestions(R);
  const h = H.headline(R, 3, groups.length);
  assert.equal(h.total, 210);
  assert.equal(h.pairs, 24);                       // 12 UBL-NayaPay, 11 UBL-Meezan, 1 NayaPay-Meezan
  assert.ok(h.byItself >= 190, `sorted by itself: ${h.byItself}`);
  assert.equal(Math.round(h.tax), 22291);          // s.151 on the Meezan profit
});

test('the same payment every month is one question; 14 postings become 3', () => {
  const groups = H.groupQuestions(R);
  assert.equal(R.review_queue.groups.flatMap((g) => g.postings).length, 14);
  assert.equal(groups.length, 3);
  const bilal = groups.find((g) => /Bilal Ahmed/.test(g.narration));
  assert.equal(bilal.postings.length, 12);
  assert.equal(bilal.each, 1500);
  assert.equal(bilal.total, 18000);
  assert.ok(groups.some((g) => /KAMRAN/.test(g.narration) && g.postings.length === 1));
  assert.ok(groups.some((g) => /Iqbal Hussain/.test(g.narration) && g.credit));
});

test('how to balance: the debt that is a loan given, the car under two names, the cash spent', () => {
  const hints = H.balanceHints(R, REGS, H.groupQuestions(R));
  const kinds = hints.map((h) => h.kind);
  assert.deepEqual(kinds.slice(0, 3), ['debt_is_asset', 'same_asset', 'cash_spent']);
  assert.equal(hints[0].name, 'Loan to Kamran Shahid');
  assert.deepEqual([hints[1].from, hints[1].to], ['Suzuki Alto', 'Suzuki Alto 2019']);
  assert.equal(hints[2].amount, 350000);           // 25,000 + 12 x 30,000 - 35,000
  assert.equal(hints[2].withdrawals.length, 12);
  assert.ok(kinds.includes('answer_first'));
});

test('cash spent is spread over the withdrawals, oldest first, none more than withdrawn', () => {
  const w = H.balanceHints(R, REGS, []).find((h) => h.kind === 'cash_spent').withdrawals;
  const { parts, left } = H.spreadCash(350000, w);
  assert.equal(left, 0);
  assert.equal(parts.length, 12);
  assert.deepEqual(parts.slice(0, 11).map((p) => p.amount), Array(11).fill(30000));
  assert.equal(parts[11].amount, 20000);
  assert.equal(H.spreadCash(400000, w).left, 40000);
});

test('balanced: no hints', () => {
  assert.deepEqual(H.balanceHints({ ...R, reconciliation: { ...R.reconciliation, gap: 0 } }, REGS, []), []);
});

test('cash put back in the bank is not spent: answer the deposit first, then 200,000 less', () => {
  const dep = { key: 'IN CASH DEP BRANCH SELF', credit: true, postings: [], total: 200000, each: 200000,
    narration: 'CASH DEP BRANCH F-10 SELF', reason: '', options: [] };
  const first = H.balanceHints(R, REGS, [dep]);
  assert.ok(!first.some((h) => h.kind === 'cash_spent'));
  assert.ok(first.some((h) => h.kind === 'answer_first' && /CASH DEP/.test(h.text)));
  const after = H.balanceHints(R, { ...REGS, ownCashIn: 200000 }, []);
  assert.equal(after.find((h) => h.kind === 'cash_spent').amount, 150000);
});

test('best guess: without the AI, only small payments out are guessed (household); money in and big payments are left', () => {
  const groups = H.groupQuestions(R);
  const by = (re) => groups.find((g) => re.test(g.narration));
  assert.deepEqual(H.bestGuess(by(/Bilal Ahmed/)).category, 'household_expense');
  assert.equal(H.bestGuess(by(/Iqbal Hussain/)), null);          // Rs 200,000 in: a gift? a loan? hers to say
  assert.equal(H.bestGuess(by(/KAMRAN SHAHID/)), null);          // Rs 100,000 out: the loan to Kamran
});

test('best guess: the AI’s category when the group agrees and it fits; not own transfers, not business for salaried', () => {
  const p = (id, amount, cat, narration = 'IBFT TO ZAIN MOTORS') => ({ transaction_id: id, date: '2025-09-01', narration, amount,
    reason: '', category: cat, suggested_category: cat, review_options: [{ category: cat }], posting_fingerprint: id });
  const g = (credit, postings) => ({ key: 'k', credit, postings, total: postings.reduce((s, x) => s + x.amount, 0), each: null,
    narration: postings[0].narration, reason: '', options: [] });
  assert.equal(H.bestGuess(g(false, [p('a', 1500000, 'asset_purchase')])).category, 'asset_purchase');
  assert.equal(H.bestGuess(g(false, [p('a', 9000, 'asset_purchase'), p('b', 9000, 'utility_bill')])).category, 'household_expense');
  assert.equal(H.bestGuess(g(false, [p('a', 900000, 'asset_purchase'), p('b', 900000, 'utility_bill')])), null);
  assert.equal(H.bestGuess(g(true, [p('a', 80000, 'own_transfer')])), null);
  assert.equal(H.bestGuess(g(true, [p('a', 80000, 'business_receipt')])), null);
  assert.equal(H.bestGuess(g(true, [p('a', 80000, 'business_receipt')]), 'sole_proprietor').category, 'business_receipt');
  assert.equal(H.bestGuess(g(true, [p('a', 80000, 'salary', 'IBFT FROM ACME')])), null);
  assert.equal(H.bestGuess(g(true, [p('a', 80000, 'household_expense')])), null);   // an outflow category on money in
  assert.equal(H.bestGuess(g(false, [p('a', 20000, 'other_out', 'ATM CASH WDL')])), null);
});

test('a bank loan being repaid in instalments is not offered as money lent (live test, 19 Dec 2026)', () => {
  const r = { ...R, ledger: [...R.ledger, { category: 'loan_given_or_repaid',
    transaction: { id: 'inst', date: '2025-11-20', narration: 'IBFT TO MEEZAN BANK CAR LOAN INSTALMENT', debit: 25000, credit: 0 } }] };
  const regs = { ...REGS, closeDebts: [{ name: 'Car Loan, Meezan Bank', head: 'loan', value: '600000' }] };
  assert.ok(!H.balanceHints(r, regs, []).some((h) => h.kind === 'debt_is_asset'));
});

test('a number that repeats (account, IBAN, card) keeps different people apart; one-off references do not split one', () => {
  const keep = H.repeatedIds(['FUNDS TRANSFER CR 0020347711000123', 'FUNDS TRANSFER CR 0020347711000123', 'FUNDS TRANSFER CR 0020 1188776655',
    'FUNDS TRANSFER CR 0020 1188776655', 'ATM WDL 7395 1LINK 805343', 'ATM WDL 2899 1LINK 872763']);
  assert.notEqual(H.counterpartyKey('FUNDS TRANSFER CR 0020347711000123', true, keep), H.counterpartyKey('FUNDS TRANSFER CR 0020 1188776655', true, keep));
  assert.equal(H.counterpartyKey('ATM WDL 7395 1LINK 805343', false, keep), H.counterpartyKey('ATM WDL 2899 1LINK 872763', false, keep));
});
