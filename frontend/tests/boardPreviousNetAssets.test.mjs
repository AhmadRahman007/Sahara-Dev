// Last year's net assets on the board (wealth.previous_net_assets): a signed amount that reaches the return service.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'board-'));
for (const name of ['spec', 'draft']) {
  const src = fs.readFileSync(path.join(ROOT, `app/dashboard/chat/board/${name}.ts`), 'utf8');
  const out = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
  fs.writeFileSync(path.join(tmp, `${name}.mjs`), out.replace(/from "\.\/spec"/g, 'from "./spec.mjs"'));
}
const S = await import(path.join(tmp, 'spec.mjs'));
const D = await import(path.join(tmp, 'draft.mjs'));

test('a minus sign is read only for a signed amount', () => {
  assert.equal(D.parseAmount('-250,000', true), -250000);
  assert.equal(D.parseAmount('-250,000'), undefined);
  assert.equal(D.parseAmount('Rs 6,380,400', true), 6380400);
});

test('last year\'s net assets: a signed amount, required only for someone who filed last year', () => {
  const wealth = S.SECTIONS.find((s) => s.id === 'wealth');
  const group = wealth.blocks.find((b) => b.type === 'group' && b.path === 'wealth');
  const field = group.fields.find((f) => f.key === 'previous_net_assets');
  assert.ok(field && field.kind === 'amount' && field.signed);
  assert.equal(D.isOptional(field, { filed_last_year: true }), false);
  assert.equal(D.isOptional(field, { filed_last_year: false }), true);
  // and it counts towards the section's progress only then
  const filed = D.sectionProgress(wealth, {}, { filed_last_year: true }).total;
  const notFiled = D.sectionProgress(wealth, {}, { filed_last_year: false }).total;
  assert.equal(filed - notFiled, 1);
});

test('it is sent with the form', () => {
  const sent = D.formToSend({ wealth: { previous_net_assets: -250000, assets: [] } }, false);
  assert.equal(sent.wealth.previous_net_assets, -250000);
});

test('a newer Nisaab statement replaces the expense figures the last one put there, never ones the user typed', () => {
  const h = (exp) => ({ tax_year: 2026, sentAt: 'x', wealth: { assets: [], liabilities: [], expenses: exp }, found: {} });
  const first = { electricity: 0, gas: 0, education: 0, other: 1590000 };
  let d = D.applyHandover({}, h(first), {});
  assert.equal(d.wealth.expenses.other, 1590000);
  const split = { electricity: 180000, gas: 60000, education: 360000, other: 990000 };
  const again = D.applyHandover(d, h(split), {}, first);
  assert.deepEqual(again.wealth.expenses, split);
  // the user had typed 1,770,000 in Other: every head is kept (splitting the rest would count the spending twice)
  d = { ...d, wealth: { ...d.wealth, expenses: { ...d.wealth.expenses, other: 1770000 } } };
  const kept = D.applyHandover(d, h(split), {}, first);
  assert.equal(kept?.wealth.expenses.other ?? 1770000, 1770000);
  assert.equal(kept?.wealth.expenses.electricity ?? 0, 0);
});
