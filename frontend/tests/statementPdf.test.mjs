// Bank statement PDFs read without a model (lib/statementPdf.ts). All statements here are made up; the layouts
// copy real ones: one signed AMOUNT column with multi-line descriptions (NayaPay / SadaPay style), and separate
// Debit / Credit columns listed newest first (HBL / Meezan style).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url'; // file:// URLs: Windows paths (C:\...) are not valid import specifiers

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'stmt-'));
fs.writeFileSync(path.join(tmp, 'sp.mjs'), ts.transpileModule(fs.readFileSync(path.join(ROOT, 'lib/statementPdf.ts'), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
const P = await import(pathToFileURL(path.join(tmp, 'sp.mjs')).href);

/** Lines of [x, text] at falling heights, as pdf.js would give them. */
function page(n, rows, top = 700, step = 13) {
  const items = [];
  rows.forEach((row, i) => { for (const [x, str] of row) if (str !== null) items.push({ page: n, x, y: top - i * step + (x > 400 ? 1 : 0), str }); });
  return items;
}

const WALLET = [
  ...page(1, [
    [[426, 'Account Statement']],
    [[195, 'Opening Balance'], [450, 'Closing Balance']],
    [[195, 'Rs.'], [210, '10,000.00'], [450, 'Rs.'], [465, '7,700.00']],
    [[40, 'TIME'], [113, 'TYPE'], [192, 'DESCRIPTION'], [433, 'AMOUNT'], [505, 'BALANCE']],
    [[26, '01 Jul 2025'], [110, 'Raast Out'], [192, 'Outgoing fund transfer to Test Person'], [433, '-Rs. 2,500'], [505, 'Rs. 7,500.00']],
    [[26, '09:15 AM'], [192, 'easypaisa Bank-1234']],
    [[192, 'Transaction ID abc123']],
    [[192, 'Service Charges Rs. 0']],
    [[0, null]], [[0, null]],
    [[26, '03 Jul 2025 11:11'], [110, 'Online'], [192, 'Paid to Some Shop'], [433, '-Rs. 1,300.00'], [505, 'Rs. 6,200.00']],
    [[26, 'PM'], [192, 'Visa xxxx0000']],
    [[0, null]], [[0, null]], [[0, null]],
    [[480, 'CARRIED FORWARD']],
    [[200, '(021) 111-000-000'], [300, 'www.example.com'], [500, '1']],
  ]),
  ...page(2, [
    [[40, 'TIME'], [113, 'TYPE'], [192, 'DESCRIPTION'], [433, 'AMOUNT'], [505, 'BALANCE']],
    [[26, '05 Jul 2025'], [110, 'Raast In'], [192, 'Incoming fund transfer from Test Person'], [433, '+Rs. 1,500'], [505, 'Rs. 7,700.00']],
    [[26, '06:00 PM'], [192, 'Meezan-9999']],
    [[192, 'Transaction ID']],
    [[192, 'ZZZ999']],
  ]),
];

test('wallet layout: signed amounts, multi-line descriptions, date and time in one piece, rows across pages', () => {
  const r = P.parseStatement(WALLET, 'Wallet');
  assert.deepEqual(r.problems, []);
  assert.equal(r.transactions.length, 3);
  assert.equal(r.opening_balance, 10000);
  assert.equal(r.closing_balance, 7700);
  const [a, b, c] = r.transactions;
  assert.deepEqual([a.date, a.debit, a.credit, a.balance], ['2025-07-01', 2500, 0, 7500]);
  assert.equal(a.narration, 'Raast Out Outgoing fund transfer to Test Person easypaisa Bank-1234');
  assert.equal(a.id, 'Wallet:abc123');
  assert.deepEqual([b.date, b.debit, b.balance], ['2025-07-03', 1300, 6200]);
  assert.ok(!/CARRIED|www|111-000/.test(b.narration), 'footer not taken into the description');
  assert.deepEqual([c.date, c.credit, c.balance], ['2025-07-05', 1500, 7700]);
});

const BANK = page(1, [
  [[30, 'Date'], [100, 'Particulars'], [330, 'Debit'], [420, 'Credit'], [510, 'Balance']],
  [[30, '30/06/2026'], [100, 'SALARY JUN'], [420, '150,000.00'], [510, '161,000.00']],
  [[30, '15/06/2026'], [100, 'ATM WDL F-10'], [330, '20,000.00'], [510, '11,000.00']],
  [[30, '02/06/2026'], [100, 'K-ELECTRIC BILL'], [330, '4,000.00'], [510, '31,000.00']],
  [[30, '01/06/2026'], [100, 'Balance B/F'], [510, '35,000.00']],
]);

test('bank layout: Debit / Credit columns, unsigned, newest first, an opening balance row', () => {
  const r = P.parseStatement(BANK, 'HBL');
  assert.deepEqual(r.problems, []);
  assert.equal(r.opening_balance, 35000);
  assert.deepEqual(r.transactions.map((t) => [t.date, t.debit, t.credit, t.balance]),
    [['2026-06-02', 4000, 0, 31000], ['2026-06-15', 20000, 0, 11000], ['2026-06-30', 0, 150000, 161000]]);
  assert.equal(r.closing_balance, 161000);
  assert.match(r.notes[0], /newest first/);
});

test("a balance that doesn't follow is reported, not guessed", () => {
  const bad = BANK.map((i) => (i.str === '11,000.00' ? { ...i, str: '12,000.00' } : i));
  const r = P.parseStatement(bad, 'HBL');
  assert.equal(r.problems.length, 2); // the changed row, and the row after it
  assert.match(r.problems[0], /doesn't follow/);
});

test('a scanned statement (no text) says so', () => {
  const r = P.parseStatement([], 'X');
  assert.equal(r.transactions.length, 0);
  assert.match(r.problems[0], /scanned/);
});

test('dates and amounts', () => {
  assert.equal(P.parseDate('01 Nov 2026'), '2026-11-01');
  assert.equal(P.parseDate('1-Sep-25'), '2025-09-01');
  assert.equal(P.parseDate('31/12/2025 23:59:59'), '2025-12-31');
  assert.equal(P.parseDate('2026-02-30'), null);
  assert.deepEqual(P.parseAmount('-Rs. 79,841.38'), { value: 79841.38, sign: -1 });
  assert.deepEqual(P.parseAmount('1,200.00 Dr'), { value: 1200, sign: -1 });
  assert.deepEqual(P.parseAmount('PKR 500'), { value: 500, sign: 0 });
  assert.equal(P.parseAmount('03331234567'), null); // a phone or account number is not an amount
  assert.equal(P.parseAmount('Bank-5011'), null);
});
