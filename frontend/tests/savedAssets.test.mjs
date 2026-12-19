// My assets (lib/sahara/savedAssets.ts): entered once, then filled into Sahara's board and Nisaab's lists.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'assets-'));
const src = fs.readFileSync(path.join(ROOT, 'lib/sahara/savedAssets.ts'), 'utf8');
const out = path.join(tmp, 'savedAssets.mjs');
fs.writeFileSync(out, ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
const A = await import(pathToFileURL(out).href);

const asset = (kind, name, o = {}) => ({ id: name, kind, name, cost: null, acquired_on: null, sold_on: null, sale_price: null,
  balances: {}, details: {}, updated_at: '2026-12-17', ...o });
const car = (o = {}) => asset('motor_vehicle', 'Honda City', { cost: 1800000, acquired_on: '2022-03-01',
  details: { vehicle_kind: 'car', reg_no: 'LEA-1234' }, ...o });
const plot = (o = {}) => asset('property', 'Plot in G-13', { cost: 3000000, acquired_on: '2025-09-15',
  details: { property_kind: 'plot', purchase_tax: 45000 }, ...o });
const bank = asset('cash', 'HBL', { balances: { 2025: 400000, 2026: 900000 } });
const loan = asset('loan', 'Car loan', { balances: { 2025: 500000, 2026: 300000 } });
const YES = { vehicles: true, property: true };

test('where an asset stands depends on the tax year, with 1 July and 30 June inside it', () => {
  const s = (acquired_on, sold_on = null) => A.assetStateInYear({ acquired_on, sold_on }, 2026);
  assert.equal(s('2025-06-30'), 'owned');
  assert.equal(s('2025-07-01'), 'bought');
  assert.equal(s('2026-06-30'), 'bought');
  assert.equal(s('2026-07-01'), 'after');
  assert.equal(s('2020-01-01', '2025-06-30'), 'before');
  assert.equal(s('2020-01-01', '2025-07-01'), 'sold');
  assert.equal(s('2020-01-01', '2026-06-30'), 'sold');
  assert.equal(s('2020-01-01', '2026-11-10'), 'owned', 'sold after the year ended: still owned in that return');
  assert.equal(A.taxYearOf('2026-11-10'), 2027);
  assert.equal(A.taxYearOf('2026-06-30'), 2026);
});

test('owned, bought, sold and bought-and-sold give the right wealth values', () => {
  assert.deepEqual(A.assetValuesInYear(car(), 2026), { opening: 1800000, closing: 1800000 });
  assert.deepEqual(A.assetValuesInYear(plot(), 2026), { opening: 0, closing: 3000000 });
  assert.deepEqual(A.assetValuesInYear(car({ sold_on: '2026-01-10', sale_price: 2000000 }), 2026), { opening: 1800000, closing: 0 });
  assert.deepEqual(A.assetValuesInYear(plot({ sold_on: '2026-02-01', sale_price: 3500000 }), 2026), { opening: 0, closing: 0 });
  assert.deepEqual(A.assetValuesInYear(bank, 2026), { opening: 400000, closing: 900000 });
});

test('the board gets vehicles, property, bank accounts and debts in one go', () => {
  const { draft } = A.fillBoardFromSavedAssets({}, YES, [car(), plot(), bank, loan], 2026);
  assert.equal(draft.vehicles[0].state, 'owned');
  assert.equal(draft.vehicles[0].reg_no, 'LEA-1234');
  assert.equal(draft.properties[0].state, 'bought');
  assert.equal(draft.properties[0].advance_tax_236k, 45000);
  assert.equal(draft.properties[0].acquired_on, '15/09/2025');
  assert.equal(draft.wealth.assets.length, 3);
  assert.deepEqual(draft.wealth.liabilities, [{ head: 'loan', description: 'Car loan', opening: 500000, closing: 300000 }]);
});

test('filling twice changes nothing, and what was typed on the board stays', () => {
  const list = [car(), plot(), bank];
  const first = A.fillBoardFromSavedAssets({ employers: [{ gross_salary: 1 }] }, YES, list, 2026);
  first.draft.vehicles[0].token_tax_234 = 10000;
  const again = A.fillBoardFromSavedAssets(first.draft, YES, list, 2026, { applied: first.applied });
  assert.deepEqual(again.draft, first.draft);
  assert.equal(again.draft.vehicles[0].token_tax_234, 10000);
  assert.deepEqual(again.draft.employers, [{ gross_salary: 1 }]);
});

test('selling the car updates the same card; renaming or removing takes the old one away', () => {
  const first = A.fillBoardFromSavedAssets({}, YES, [car(), plot()], 2026);
  const sold = A.fillBoardFromSavedAssets(first.draft, YES, [car({ sold_on: '2026-01-10', sale_price: 2000000 }), plot()], 2026, { applied: first.applied });
  assert.equal(sold.draft.vehicles.length, 1);
  assert.equal(sold.draft.vehicles[0].state, 'sold');
  assert.equal(sold.draft.vehicles[0].sale_price, 2000000);
  assert.equal(sold.draft.wealth.assets.find((a) => a.head === 'motor_vehicle').closing, 0);
  const renamed = A.fillBoardFromSavedAssets(first.draft, YES, [car({ name: 'City 2022' })], 2026, { applied: first.applied });
  assert.deepEqual(renamed.draft.vehicles.map((v) => v.label), ['City 2022']);
  assert.deepEqual(renamed.draft.properties, []);
  assert.equal(renamed.draft.wealth.assets.length, 1);
});

test('a car bought after 30 June 2026 waits for the next return', () => {
  const { draft } = A.fillBoardFromSavedAssets({}, YES, [car({ acquired_on: '2026-11-01' })], 2026);
  assert.deepEqual(draft, {});
  const next = A.fillBoardFromSavedAssets({}, YES, [car({ acquired_on: '2026-11-01' })], 2027);
  assert.equal(next.draft.vehicles[0].state, 'bought');
});

test('something already typed under another name is not counted twice', () => {
  const typed = { wealth: { assets: [{ head: 'motor_vehicle', description: 'My car', opening: { value: 1800000 }, closing: 1800000 }] } };
  const { draft } = A.fillBoardFromSavedAssets(typed, YES, [car()], 2026);
  assert.equal(draft.wealth.assets.length, 1);
  // ...but two saved things with equal values are two things
  const two = A.fillBoardFromSavedAssets({}, YES, [car(), car({ id: '2', name: 'Honda Civic' })], 2026);
  assert.equal(two.draft.wealth.assets.length, 2);
});

test("with Nisaab's statement on the board, bank accounts come from Nisaab only", () => {
  const cash = asset('cash', 'Cash in hand', { balances: { 2025: 10, 2026: 20 } });
  const first = A.fillBoardFromSavedAssets({}, YES, [car(), bank, cash], 2026);
  const clear = A.removeSavedBankAccounts(first.draft, first.applied);
  assert.deepEqual(clear.draft.wealth.assets.map((a) => a.head), ['motor_vehicle']);
  const withNisaab = { ...clear.draft, wealth: { assets: [...clear.draft.wealth.assets,
    { head: 'cash', description: 'HBL (bank account)', opening: 400000, closing: 900000 }, { head: 'cash', description: 'Cash in hand', opening: 10, closing: 20 }] } };
  const r = A.fillBoardFromSavedAssets(withNisaab, YES, [car(), bank, cash], 2026, { applied: clear.applied, fromNisaab: true });
  assert.deepEqual(r.draft.wealth.assets.filter((a) => a.head === 'cash').map((a) => a.description), ['HBL (bank account)', 'Cash in hand']);
  assert.equal(r.draft.wealth.assets.length, 3);
});

test("Nisaab's lists: sold things only at the start, no bank accounts, nothing twice", () => {
  const empty = { openAssets: [], closeAssets: [], openDebts: [], closeDebts: [] };
  const list = [car({ sold_on: '2026-01-10', sale_price: 2000000 }), plot(), bank, loan];
  const n = A.savedAssetsForNisaab(list, 2026, empty);
  assert.deepEqual(n.openAssets, [{ name: 'Honda City', head: 'motor_vehicle', value: '1800000' }]);
  assert.deepEqual(n.closeAssets, [{ name: 'Plot in G-13', head: 'property', value: '3000000' }]);
  assert.equal(n.openDebts[0].value, '500000');
  assert.deepEqual(A.savedAssetsForNisaab(list, 2026, n), n);
});

test('questions the list answers, and only for things in this tax year', () => {
  assert.deepEqual(A.answersFromSavedAssets([car(), plot(), bank], 2026), { 'answers.vehicles': true, 'answers.property': true });
  assert.deepEqual(A.answersFromSavedAssets([car({ acquired_on: '2026-11-01' })], 2026), {});
});

test('mistakes are explained before saving', () => {
  const today = '2026-12-17';
  assert.deepEqual(A.checkSavedAsset(car(), [], today), []);
  assert.match(A.checkSavedAsset(car({ name: ' honda city ' }), [car()], today)[0], /already have/);
  assert.match(A.checkSavedAsset(car({ cost: null }), [], today)[0], /what you paid/);
  assert.match(A.checkSavedAsset(car({ sold_on: '2021-01-01', sale_price: 1 }), [], today)[0], /before the date you bought/);
  assert.match(A.checkSavedAsset(car({ sold_on: '2026-01-01' }), [], today)[0], /what you sold it for/);
  assert.match(A.checkSavedAsset(car({ sold_on: '2027-01-01', sale_price: 1 }), [], today)[0], /future/);
});

test('a missing table says how to create it', async () => {
  const sb = { from: () => ({ select: () => ({ order: () => Promise.resolve({ data: null, error: { message: "Could not find the table 'public.saved_assets'" } }) }) }) };
  await assert.rejects(A.listSavedAssets(sb), /20261217_saved_assets\.sql/);
});

if (process.env.ASSETS_OUT) {        // a board filled from saved assets, for the check against the tax engine
  fs.writeFileSync(process.env.ASSETS_OUT, JSON.stringify(A.fillBoardFromSavedAssets({}, YES,
    JSON.parse(fs.readFileSync(process.env.ASSETS_IN, 'utf8')), 2026).draft));
}

test('a property sold says whether the seller was on the ATL; the board gets it for the rate', () => {
  const sold = plot({ acquired_on: '2024-09-01', sold_on: '2026-03-01', sale_price: 3600000,
    details: { property_kind: 'plot', sale_tax: 90000, atl_at_sale: 'no' } });
  const { draft } = A.fillBoardFromSavedAssets({}, YES, [sold], 2026);
  assert.equal(draft.properties[0].on_atl_at_sale, false);
  assert.equal(draft.properties[0].advance_tax_236c, 90000);
  const yes = A.fillBoardFromSavedAssets({}, YES, [{ ...sold, details: { ...sold.details, atl_at_sale: 'yes' } }], 2026);
  assert.equal(yes.draft.properties[0].on_atl_at_sale, true);
});

test('a loan taken this year goes to the board as a loan taken; a bank lender has an NTN and pays by bank', () => {
  const l = asset('loan', 'Car loan, Meezan', { balances: { 2025: 0, 2026: 800000 },
    details: { lender_type: 'bank', taken_on: '2025-10-01', amount_taken: 1000000 } });
  const old = asset('loan', 'Old loan from uncle', { balances: { 2025: 300000, 2026: 100000 },
    details: { lender_type: 'relative', taken_on: '2023-01-01', amount_taken: 500000 } });
  assert.equal(A.answersFromSavedAssets([l], 2026)['answers.loans'], true);
  const { draft } = A.fillBoardFromSavedAssets({}, { loans: true }, [l, old], 2026);
  assert.deepEqual(draft.loans.loans_taken, [{ label: 'Car loan, Meezan', amount: 1000000, through_bank: true, giver_has_ntn: true }]);
  assert.equal(draft.wealth.liabilities.length, 2);           // both still in the wealth statement
});

test('a mortgage with markup paid this year turns on the home-loan credit', () => {
  const m = asset('mortgage', 'House loan, HBL', { balances: { 2025: 5000000, 2026: 4600000 },
    details: { lender_type: 'bank', markup_2026: 420000 } });
  const { draft } = A.fillBoardFromSavedAssets({}, { loans: true }, [m], 2026);
  assert.equal(draft.loans.has_home_loan, true);
  assert.equal(draft.loans.home_loan_markup, 420000);
});

test('the one property rented out is named on the rent section, unless the user already named one', () => {
  const house = asset('property', 'House F-10', { cost: 9000000, acquired_on: '2018-01-01', details: { rented_out: 'yes' } });
  const start = { other_income: { rent: { rent_received: 720000 } } };
  const { draft } = A.fillBoardFromSavedAssets(start, { property: true, other_income: true }, [house, plot()], 2026);
  assert.equal(draft.other_income.rent.property, 'House F-10');
  const kept = A.fillBoardFromSavedAssets({ other_income: { rent: { property: 'Shop' } } }, { property: true }, [house], 2026);
  assert.equal(kept.draft.other_income.rent.property, 'Shop');
});

test('Nisaab takes cash in hand from My assets, but not bank accounts (those come from the statements)', () => {
  const cash = asset('cash', 'Cash at home', { balances: { 2025: 50000, 2026: 80000 } });
  assert.deepEqual(A.cashInHandForNisaab([cash, bank], 2026), { opening: 50000, closing: 80000 });
});

test("Nisaab picks the asset My assets says was sold for that money", () => {
  const sold = asset('property', 'Plot I-14', { cost: 4000000, acquired_on: '2024-09-12', sold_on: '2026-03-20', sale_price: 5200000 });
  const assets = [car(), sold, loan];
  assert.equal(A.soldAssetForSale(assets, 2026, 5200000)?.name, 'Plot I-14');
  assert.equal(A.soldAssetForSale(assets, 2026, 4900000)?.name, 'Plot I-14', 'the only thing sold that year');
  assert.equal(A.soldAssetForSale([car(), sold, car({ name: 'Old car', sold_on: '2025-08-01', sale_price: 900000 })], 2026, 4900000), null);
  assert.equal(A.soldAssetForSale(assets, 2027, 5200000), null);
});

test('the rent section opens with the rented property named when the board first opens (live test, 19 Dec 2026)', () => {
  const house = asset('property', 'House F-10', { cost: 9000000, acquired_on: '2019-08-10', details: { rented_out: 'yes' } });
  const { draft } = A.fillBoardFromSavedAssets({}, { property: true, other_income: true }, [house], 2026);
  assert.equal(draft.other_income.rent.property, 'House F-10');
  assert.equal(A.fillBoardFromSavedAssets({}, { property: true }, [house], 2026).draft.other_income, undefined);
});

test('a bank loan taken in the year with the amount saved as text still reaches the board', () => {
  const l = asset('loan', 'Car Loan, Meezan Bank', { balances: { 2025: 0, 2026: 600000 },
    details: { lender_type: 'bank', taken_on: '2025-10-01', amount_taken: '800000' } });
  const { draft } = A.fillBoardFromSavedAssets({}, { loans: true }, [l], 2026);
  assert.equal(draft.loans.loans_taken[0].amount, 800000);
});
