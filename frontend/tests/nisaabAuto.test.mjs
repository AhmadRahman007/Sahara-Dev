// Real statements say who, not why (lib/nisaabAuto.ts). On a real NayaPay month (19 Dec 2026) this took the questions
// from 24 to 3: the two big receipts and one payment over Rs 5,000.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'auto-'));
const tr = (src, out, fix = (s) => s) => fs.writeFileSync(path.join(tmp, out), ts.transpileModule(fix(fs.readFileSync(path.join(ROOT, src), 'utf8')),
  { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
tr('lib/sahara/nisaabHandover.ts', 'nh.mjs');
tr('lib/nisaabAuto.ts', 'na.mjs', (s) => s.replace("from './sahara/nisaabHandover'", "from './nh.mjs'"));
const A = await import(pathToFileURL(path.join(tmp, 'na.mjs')).href);

const grp = (narration, credit, ...posts) => ({ key: narration, credit, narration, total: posts.reduce((t, p) => t + p[1], 0),
  postings: posts.map(([date, amount], i) => ({ transaction_id: narration + i, date, amount })) });
const plot = { kind: 'property', name: 'Plot I-14', sold_on: '2026-03-20', sale_price: 5200000, details: {} };
const loan = { kind: 'loan', name: 'Car Loan, Meezan Bank', sold_on: null, sale_price: null,
  details: { taken_on: '2025-10-01', amount_taken: 800000, lender_type: 'bank' } };
const ctx = { assets: [plot, loan], year: 2026, remembered: {} };

test('the party is the person or shop, without channel words or numbers', () => {
  assert.equal(A.partyOf('Raast Out MEEZAN fund transfer to Ali Raza Khan easypaisa 03001234567'), 'MEEZAN ALI RAZA KHAN');
  assert.equal(A.partyOf('POS Paid to IMTIAZ SUPER MARKET 4417'), 'IMTIAZ SUPER MARKET');
  assert.equal(A.rememberKey({ credit: true, narration: 'IBFT In fund transfer from Ali Raza' }), 'IN ALI RAZA');
});

test('a sale and a loan in My assets are matched by amount and date, with no description', () => {
  assert.equal(A.autoAnswer(grp('IBFT In 0012 9981', true, ['2026-03-22', 5200000]), ctx).category, 'asset_sale_proceeds');
  assert.equal(A.autoAnswer(grp('Raast In fund transfer 7712', true, ['2025-10-03', 800000]), ctx).category, 'loan_received');
  assert.equal(A.autoAnswer(grp('IBFT In 0012', true, ['2025-10-03', 650000]), ctx), null, 'a big receipt that matches nothing is asked');
  const inst = A.autoAnswer(grp('IBFT TO MEEZAN BANK 0001', false, ['2025-11-20', 25000], ['2025-12-20', 25000]), ctx);
  assert.equal(inst.category, 'loan_given_or_repaid');
});

test('bill payments and small amounts are answered; what the user said before is used first', () => {
  assert.equal(A.autoAnswer(grp('Bill Payment Paid to 0042 1234', false, ['2025-08-08', 15000]), ctx).category, 'utility_bill');
  assert.equal(A.autoAnswer(grp('Raast Out fund transfer to Ali easypaisa', false, ['2025-08-01', 250], ['2025-08-09', 1200]), ctx).why, 'small');
  assert.equal(A.autoAnswer(grp('Raast In fund transfer from Ali', true, ['2025-08-01', 4000]), ctx).category, 'other_in');
  assert.equal(A.autoAnswer(grp('Raast Out fund transfer to Ali easypaisa', false, ['2025-08-01', 9000]), ctx), null);
  const remembered = { 'OUT ALI': 'gift_given' };
  const r = A.autoAnswer(grp('Raast Out fund transfer to Ali easypaisa', false, ['2025-08-01', 9000]), { ...ctx, remembered });
  assert.deepEqual([r.category, r.why], ['gift_given', 'remembered']);
});

test("the bank's own short words: ATM CASH WDL, PSID PAYMENT FBR, the same shop every month (20 Dec 2026)", () => {
  assert.equal(A.autoAnswer(grp('ATM CASH WDL 1LINK 0415 G-11 MARKAZ', false, ['2025-07-04', 40000], ['2025-08-04', 40000]), ctx).category, 'cash_withdrawal');
  assert.equal(A.autoAnswer(grp('PSID PAYMENT FBR 4669294881', false, ['2026-04-12', 216000]), ctx).category, 'tax_paid');
  const metro = grp('POS METRO CASH & CARRY ISLAMABAD', false, ['2025-07-12', 68400], ['2025-08-12', 72950], ['2025-09-12', 66100]);
  assert.equal(A.autoAnswer(metro, ctx).category, 'household_expense');
  assert.equal(A.autoAnswer(grp('POS HONDA CENTRE', false, ['2025-09-01', 450000]), ctx), null, 'one big card payment is asked');
});

test('statements with no names at all (20 Dec 2026): bills, bank tax, own-account transfers by amount and date', () => {
  assert.equal(A.autoAnswer(grp('1LINK BILL PMT 12141100234500', false, ['2025-07-08', 26000], ['2025-08-08', 30000]), ctx).category, 'utility_bill');
  assert.equal(A.autoAnswer(grp('W.H.TAX ON PROFIT', false, ['2025-07-31', 6000], ['2025-08-31', 6207]), ctx).category, 'tax_paid');
  assert.equal(A.partyOf('RAAST P2P DR PK71JCMA0000000303123456'), '');
  assert.equal(A.rememberKey({ credit: false, narration: 'RAAST P2P DR PK71JCMA0000000303123456', key: 'OUT RAAST P2P DR PK71JCMA0000000303123456' }),
    'OUT RAAST P2P DR PK71JCMA0000000303123456');
  const hbl = { transactions: [1, 2, 3].map((m) => ({ id: `h${m}`, date: `2025-0${m + 6}-28`, narration: 'IBFT OUTWARD 0102 0108844552', debit: 100000, credit: 0 })) };
  const mzn = { transactions: [1, 2, 3].map((m) => ({ id: `m${m}`, date: `2025-0${m + 6}-28`, narration: 'FUNDS TRANSFER CR 0020 1188776655', debit: 0, credit: 100000 })) };
  assert.deepEqual(A.ownTransferPairs([hbl, mzn]).map((p) => [p.debit_id, p.credit_id]), [['h1', 'm1'], ['h2', 'm2'], ['h3', 'm3']]);
  assert.equal(A.ownTransferPairs([{ transactions: hbl.transactions.slice(0, 2) }, mzn]).length, 0, 'twice could be chance');
});

test("a bill's kind from its pattern when it is not in My bills: summer, winter, a steady landline", () => {
  const row = (narration, date, debit) => ({ transaction: { narration, date, debit }, category: 'utility_bill' });
  const months = ['2025-07', '2025-08', '2025-12', '2026-01'];
  const rows = [
    ...months.map((m, i) => row('1LINK BILL PMT 12141100234500', `${m}-08`, [26000, 30000, 12000, 11000][i])),
    ...months.map((m, i) => row('1LINK BILL PMT 21098765432', `${m}-15`, [2500, 2500, 12000, 13500][i])),
    ...months.map((m) => row('1LINK BILL PMT 05181234567', `${m}-06`, 4000)),
  ];
  const g = Object.fromEntries(A.billAccounts(rows).map((b) => [b.number, b.guess]));
  assert.deepEqual(g, { '12141100234500': 'electricity', '21098765432': 'gas', '05181234567': 'telephone' });
});
