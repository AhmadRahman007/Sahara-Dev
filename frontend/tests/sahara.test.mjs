// Sahara's TY2026 questions (lib/sahara/filing.ts) and the Nisaab -> Sahara hand-off (lib/sahara/nisaabHandover.ts).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url'; // file:// URLs: Windows paths (C:\...) are not valid import specifiers

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'sahara-'));
async function load(rel) {
  const src = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  const out = path.join(tmp, path.basename(rel).replace(/\.ts$/, '.mjs'));
  fs.writeFileSync(out, ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
  return import(pathToFileURL(out).href);
}
const F = await load('lib/sahara/filing.ts');
const H = await load('lib/sahara/nisaabHandover.ts');

function answerAll(value = false) {
  let s = F.emptyIntake();
  s = F.record(s, 'gates.resident', true);
  for (let q = F.nextQuestion(s); q; q = F.nextQuestion(s)) s = F.record(s, q.id, q.id.startsWith('gates.') ? false : value);
  return s;
}

test('questions: the four gates first, then the base questions; all answered gives no next question', () => {
  const first = F.nextQuestion(F.emptyIntake());
  assert.equal(first.id, 'gates.resident');
  const s = answerAll(false);
  assert.equal(F.nextQuestion(s), null);
  assert.equal(F.stopReason(s), null);
  assert.equal(Object.keys(s.gates).length, 4);
  assert.equal(Object.keys(s.answers).length, 11); // no "filed on time?" when not filed
  assert.ok(F.QUESTIONS.every((q) => q.why.length > 20), 'every question says why it is asked');
});

test('"filed on time?" is asked only after "yes, I filed", and dropped when that changes', () => {
  let s = F.record(F.emptyIntake(), 'gates.resident', true);
  for (const g of ['pensioner', 'business_or_freelance', 'foreign_over_limit']) s = F.record(s, `gates.${g}`, false);
  s = F.record(s, 'answers.filed_last_year', true);
  assert.equal(F.nextQuestion(s).id, 'answers.filed_on_time');
  s = F.record(s, 'answers.filed_on_time', true);
  s = F.record(s, 'answers.filed_last_year', false);
  assert.equal(s.answers.filed_on_time, undefined);
});

test('a gate stops the return with the reason (business income is not covered yet)', () => {
  let s = F.record(F.emptyIntake(), 'gates.resident', true);
  s = F.record(s, 'gates.pensioner', false);
  s = F.record(s, 'gates.business_or_freelance', true);
  assert.match(F.stopReason(s), /Business and freelance income are not covered yet/);
  assert.match(F.stopReason(F.record(F.emptyIntake(), 'gates.resident', false)), /not resident/);
});

test('changing an answer clears it and everything after it', () => {
  const s = answerAll(true);
  const back = F.changeFrom(s, 'answers.vehicles');
  assert.equal(back.answers.vehicles, undefined);
  assert.equal(back.answers.property, undefined);
  assert.equal(back.answers.bonus_or_arrears, true);
  assert.equal(F.nextQuestion(back).id, 'answers.vehicles');
});

test('Nisaab hand-off: bank accounts, cash, assets and debts in IRIS heads; spending to expense heads', () => {
  const h = H.buildHandover({
    accounts: [{ account_id: 'HBL salary', opening_balance: 400000, closing_balance: 650000.5 }],
    cash: { opening: 20000, closing: 15000 },
    assets: H.joinRegisters([{ name: 'Car', head: 'motor_vehicle', value: '1,800,000' }], [{ name: 'car', head: '', value: '1800000' }, { name: 'Plot G-13', head: 'property', value: '3000000' }]),
    liabilities: [],
    reconciliation: { gap: 0.4, inflows_by_category: { gift_received: 50000 }, outflows_by_category: { household_expense: 900000, utility_bill: 120000, zakat: 9500, asset_purchase: 3000000 } },
  }, 2026, '2026-12-02T00:00:00Z');
  assert.deepEqual(h.wealth.assets[0], { head: 'cash', description: 'HBL salary (bank account)', opening: 400000, closing: 650000.5 });
  assert.deepEqual(h.wealth.assets[1], { head: 'cash', description: 'Cash in hand', opening: 20000, closing: 15000 });
  assert.deepEqual(h.wealth.assets[2], { head: 'motor_vehicle', description: 'Car', opening: 1800000, closing: 1800000 });
  assert.deepEqual(h.wealth.assets[3], { head: 'property', description: 'Plot G-13', opening: 0, closing: 3000000 });
  assert.equal(h.wealth.expenses.other, 1020000);
  assert.equal(h.wealth.expenses.rent, 0); // every head answered, for the user to check
  assert.equal(Object.keys(h.wealth.expenses).length, H.EXPENSE_KEYS.length);
  assert.deepEqual(h.found, { zakat_deducted: 9500, gifts_received: 50000 });
  assert.equal(h.tax_year, 2026);
});

test('Nisaab hand-off: refunds net off the spending; the VPS paid in this year is handed on', () => {
  const h = H.buildHandover({
    accounts: [], cash: { opening: 0, closing: 0 }, liabilities: [],
    assets: [{ name: 'VPS Meezan pension', head: 'investment', opening: 0, closing: 120000 },
      { name: 'PSX shares', head: 'investment', opening: 400000, closing: 400000 }],
    reconciliation: { gap: 0, inflows_by_category: { refund: 18500 },
      outflows_by_category: { household_expense: 100000, investment: 120000 } },
  }, 2026);
  assert.equal(h.wealth.expenses.other, 81500);
  assert.equal(h.found.vps_contribution, 120000);
});

test('Nisaab hand-off: an unbalanced statement is refused', () => {
  assert.throws(() => H.buildHandover({ accounts: [], cash: { opening: 0, closing: 0 }, assets: [], liabilities: [],
    reconciliation: { gap: 25000, inflows_by_category: {}, outflows_by_category: {} } }, 2026), /balanced/);
});

test('Nisaab hand-off: bills and fees that name the payee go to their IRIS head, not all to "other" (19 Dec 2026)', () => {
  const sp = (narration, category, amount) => ({ narration, category, amount });
  const h = H.buildHandover({
    accounts: [], cash: { opening: 0, closing: 0 }, assets: [], liabilities: [],
    reconciliation: { gap: 0, inflows_by_category: {}, outflows_by_category: { utility_bill: 240000, household_expense: 1020000, cash_expense: 330000 } },
    spending: [sp('IESCO BILL PAYMENT', 'utility_bill', 180000), sp('SNGPL GAS BILL PAYMENT', 'utility_bill', 60000),
      sp('PAYPRO SCHOOL FEE', 'household_expense', 360000), sp('POS IMTIAZ SUPER MARKET', 'household_expense', 540000),
      sp('ATM CASH WITHDRAWAL', 'cash_expense', 330000), sp('IBFT TO MEEZAN BANK CAR LOAN INSTALMENT', 'loan_given_or_repaid', 200000)],
  }, 2026);
  assert.equal(h.wealth.expenses.electricity, 180000);
  assert.equal(h.wealth.expenses.gas, 60000);
  assert.equal(h.wealth.expenses.education, 360000);
  assert.equal(h.wealth.expenses.other, 1590000 - 600000);
  assert.equal(Object.values(h.wealth.expenses).reduce((a, b) => a + b, 0), 1590000, 'the total is unchanged');
});

test('bills by reference number from My bills, and fuel by the station name (20 Dec 2026)', () => {
  const sp = (narration, category, amount) => ({ narration, category, amount });
  const h = H.buildHandover({
    accounts: [], cash: { opening: 0, closing: 0 }, assets: [], liabilities: [],
    reconciliation: { gap: 0, inflows_by_category: {}, outflows_by_category: { utility_bill: 360000, household_expense: 200000 } },
    spending: [sp('1LINK BILL PMT 12141100234500', 'utility_bill', 240000), sp('1LINK BILL PMT 2109-8765432', 'utility_bill', 72000),
      sp('1LINK BILL PMT 05181234567', 'utility_bill', 48000), sp('POS Paid to CAPRI PETROLEUM ISB', 'household_expense', 15000),
      sp('POS Paid to ABDUL AZIZ GAS STATION', 'household_expense', 12000)],
    billHeads: { '12141100234500': 'electricity', '21098765432': 'gas', '05181234567': 'telephone' },
  }, 2026);
  assert.deepEqual([h.wealth.expenses.electricity, h.wealth.expenses.gas, h.wealth.expenses.telephone], [240000, 72000, 48000]);
  assert.equal(h.wealth.expenses.vehicle, 27000, 'a gas station is fuel, not a gas bill');
  assert.equal(h.wealth.expenses.other, 560000 - 360000 - 27000);
});
