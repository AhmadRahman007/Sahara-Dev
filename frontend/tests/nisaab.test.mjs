// Nisaab's client (lib/nisaab.ts): CSV columns guessed from wallet exports, and what a re-run sends to the service:
// the cost of each thing sold, deposits of one's own cash, and the AI's earlier answers (found in the 4 Dec 2026
// full test with a made-up salaried person).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'nisaab-'));
fs.writeFileSync(path.join(tmp, 'n.mjs'), ts.transpileModule(fs.readFileSync(path.join(ROOT, 'lib/nisaab.ts'), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
const N = await import(pathToFileURL(path.join(tmp, 'n.mjs')).href);

test('a JazzCash export: Amount Out is money out, Amount In is money in', () => {
  const c = N.guessColumns(['Transaction Date', 'Details', 'Amount Out', 'Amount In', 'Balance', 'TID']);
  assert.deepEqual(c, { date: 'Transaction Date', narration: 'Details', debit: 'Amount Out', credit: 'Amount In', balance: 'Balance' });
});

test('bank exports still map as before', () => {
  assert.deepEqual(N.guessColumns(['Posting Date', 'Description', 'Debit', 'Credit', 'Balance', 'Posting ID']),
    { date: 'Posting Date', narration: 'Description', debit: 'Debit', credit: 'Credit', balance: 'Balance' });
  const short = N.guessColumns(['Date', 'Particulars', 'Dr', 'Cr', 'Balance']);
  assert.equal(short.debit, 'Dr');
  assert.equal(short.credit, 'Cr');
});

test('a re-run sends sale costs, own-cash deposits and the AI answers', async () => {
  let sent = null;
  globalThis.fetch = async (url, init) => { sent = JSON.parse(init.body); return { ok: true, json: async () => ({}) }; };
  const none = { cash: 0, assets: {}, liabilities: {} };
  await N.analyseWealth([], none, none, '2026-06-30', 'salaried', {}, [], 2026, {
    saleCosts: { 'HBL:pdf-23': 3200000 }, ownCash: ['Meezan:pdf-33'], ownCashAmounts: { 'Meezan:pdf-33': 200000 },
    ai: { x: { category: 'household_expense' } },
  });
  const ctx = sent.opening_wealth.context;
  assert.deepEqual(ctx.sale_costs, { 'HBL:pdf-23': 3200000 });
  assert.deepEqual(ctx.posting_allocations, { 'Meezan:pdf-33': [{ amount: 200000, evidence_id: 'own-cash-Meezan:pdf-33', kind: 'capital' }] });
  assert.deepEqual(sent.ai_suggestions, { x: { category: 'household_expense' } });
});

test('the first run asks the AI (no answers sent)', async () => {
  let sent = null;
  globalThis.fetch = async (url, init) => { sent = JSON.parse(init.body); return { ok: true, json: async () => ({}) }; };
  const none = { cash: 0, assets: {}, liabilities: {} };
  await N.analyseWealth([], none, none, '2026-06-30', 'salaried', {}, []);
  assert.equal(sent.ai_suggestions, null);
  assert.deepEqual(sent.opening_wealth.context.posting_allocations, {});
});
