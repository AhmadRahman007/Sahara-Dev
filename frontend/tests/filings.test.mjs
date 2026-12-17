// Approved filings in Supabase (lib/sahara/filings.ts): the row SAHARA saves, and the list the dashboard shows.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'filings-'));
const src = fs.readFileSync(path.join(ROOT, 'lib/sahara/filings.ts'), 'utf8');
const out = path.join(tmp, 'filings.mjs');
fs.writeFileSync(out, ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 } }).outputText);
const F = await import(pathToFileURL(out).href);

// A stand-in for the Supabase client: records what was asked and answers like PostgREST
function fakeSb({ rows = [], error = null } = {}) {
  const calls = [];
  const q = {
    upsert: (row, opts) => { calls.push(['upsert', row, opts]); return Promise.resolve({ error }); },
    select: (cols) => { calls.push(['select', cols]); return q; },
    order: (col, opts) => { calls.push(['order', col, opts]); return Promise.resolve({ data: rows, error }); },
  };
  return { calls, from: (t) => { calls.push(['from', t]); return q; } };
}

const RESULT = {
  tax: { total_tax: 486078, tax_paid: 961708, balance: -475630, outcome: 'refund', steps: [], notes: [] },
  wealth: { gap: 0, status: 'balanced' }, draft: { title: 'IRIS filing draft' },
  iris_plan: { schema: 'sahara-iris-autofill/2', tax_year: 2026, steps: [] },
};

test('the saved row holds the confirmed figures and the IRIS plan, never documents', () => {
  const row = F.filingRow(2026, { confirmed: true }, RESULT, { sentAt: 'x' });
  assert.equal(row.tax_year, 2026);
  assert.equal(row.status, 'approved');
  assert.deepEqual(row.iris_plan, RESULT.iris_plan);
  assert.deepEqual(row.draft.tax, RESULT.tax);
  assert.deepEqual(row.wealth, { sentAt: 'x' });
  assert.ok(!('user_id' in row), 'the database sets user_id from the signed-in user');
});

test('approving again replaces that year (upsert on user + year)', async () => {
  const sb = fakeSb();
  await F.approveFiling(sb, F.filingRow(2026, {}, RESULT, null));
  const up = sb.calls.find((c) => c[0] === 'upsert');
  assert.deepEqual(up[2], { onConflict: 'user_id,tax_year' });
  assert.deepEqual(sb.calls[0], ['from', 'filings']);
});

test('a missing table says how to create it', async () => {
  const sb = fakeSb({ error: { message: 'relation "public.filings" does not exist' } });
  await assert.rejects(F.approveFiling(sb, F.filingRow(2026, {}, RESULT, null)), /20261202_filings\.sql/);
});

test('the dashboard list: newest year first, refund or tax due, plan ready', async () => {
  const sb = fakeSb({ rows: [
    { tax_year: 2026, status: 'approved', approved_at: '2026-12-05', updated_at: '2026-12-05',
      tax: { outcome: 'refund', balance: -475630 }, schema: 'sahara-iris-autofill/2' },
    { tax_year: 2025, status: 'filed', approved_at: '2025-09-20', updated_at: '2025-09-20', tax: null, schema: null },
  ] });
  const list = await F.listFilings(sb);
  assert.deepEqual(sb.calls.find((c) => c[0] === 'order'), ['order', 'tax_year', { ascending: false }]);
  assert.equal(list[0].balance, -475630);
  assert.equal(list[0].has_plan, true);
  assert.equal(list[1].status, 'filed');
  assert.equal(list[1].balance, null);
});

test('filing history: one saved return with its tax and plan, and the submitted mark', async () => {
  const calls = [];
  const row = { tax_year: 2026, status: 'approved', approved_at: 'a', updated_at: 'b', draft: { tax: RESULT.tax, form: {} }, iris_plan: RESULT.iris_plan };
  const sb = (data) => ({ from: () => ({
    select: () => ({ eq: (c, v) => { calls.push([c, v]); return { maybeSingle: () => Promise.resolve({ data, error: null }) }; } }),
    update: (u) => ({ eq: (c, v) => { calls.push([u, c, v]); return Promise.resolve({ error: null }); } }),
  }) });
  const f = await F.getFilingDetails(sb(row), 2026);
  assert.equal(f.balance, -475630);
  assert.deepEqual(f.draft.form, {});
  assert.equal(await F.getFilingDetails(sb(null), 2024), null);
  await F.setFilingSubmitted(sb(null), 2026, true);
  assert.deepEqual(calls.at(-1), [{ status: 'filed' }, 'tax_year', 2026]);
});
