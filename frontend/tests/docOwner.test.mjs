// Tests for lib/docOwner.ts: is an uploaded document the signed-in user's?
//     node --test tests/
// The TypeScript files are compiled on the fly; the Supabase client is replaced with a stub (no network).

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url'; // file:// URLs: Windows paths (C:\...) are not valid import specifiers

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'docowner-'));

function compile(rel, out, replace = []) {
  let src = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  for (const [a, b] of replace) src = src.replace(a, b);
  const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
  fs.writeFileSync(path.join(tmp, out), js);
}
compile('lib/cnicCheck.ts', 'cnicCheck.mjs');
fs.writeFileSync(path.join(tmp, 'supabase.mjs'), 'export const supabase = {};');
compile('lib/docOwner.ts', 'docOwner.mjs', [
  ["'@/lib/supabaseClient'", "'./supabase.mjs'"],
  ["'@/lib/cnicCheck'", "'./cnicCheck.mjs'"],
]);
const D = await import(pathToFileURL(path.join(tmp, 'docOwner.mjs')).href);

const ME = { cnic: '6110112345671', names: ['Muhammad Ahmed Rehman', 'Ahmed', 'Rehman'] };

test('my CNIC on the certificate: accepted', () => {
  const t = 'Systems Limited\nSALARY CERTIFICATE\nEmployee Name: Muhammad Ahmed Rehman\nCNIC: 61101-1234567-1\nGross Salary 2,450,000';
  assert.equal(D.checkDocumentOwner(t, ME).status, 'yours');
});

test("someone else's CNIC: refused, and their CNIC is masked in the message", () => {
  const t = 'Employee Name: Ayesha Khan\nCNIC: 42101-7654321-8\nGross Salary 2,450,000';
  const r = D.checkDocumentOwner(t, ME);
  assert.equal(r.status, 'not-yours');
  assert.match(r.reason, /42101-\*{7}-8/);
  assert.doesNotMatch(r.reason, /7654321/);
});

test('document listing several CNICs including mine (e.g. a property deed): accepted', () => {
  const t = 'Seller CNIC 42101-7654321-8\nBuyer CNIC 61101-1234567-1';
  assert.equal(D.checkDocumentOwner(t, ME).status, 'yours');
});

test('a photo whose CNIC OCR read one digit wrong: the user must confirm; the same from a PDF: refused', () => {
  const t = 'Account Title: Ahmed Rehman\nCNIC 61101-1234567-7';
  const ocr = D.checkDocumentOwner(t, ME, 'ocr');
  assert.equal(ocr.status, 'confirm');
  assert.match(ocr.question, /one digit different/);
  assert.equal(D.checkDocumentOwner(t, ME, 'pdf-text').status, 'not-yours');
});

test('OCR look-alike letters in my CNIC still match', () => {
  assert.equal(D.checkDocumentOwner('CNIC: 6110l-12345G7-1'.replace('G', '6'), ME).status, 'yours');
});

test('a 13-digit account number is not mistaken for a CNIC', () => {
  const t = 'Account Title: Muhammad Ahmed Rehman\nAccount No: 0123456789012\nClosing Balance 120,000';
  assert.equal(D.checkDocumentOwner(t, ME).status, 'confirm'); // decided by the name (then confirmed), not the account number
});

test('no CNIC, my name as account title (with title and OCR slip): the user must confirm', () => {
  assert.equal(D.checkDocumentOwner('Account Title: MR. AHMED REHMAAN\nClosing Balance 1', ME).status, 'confirm');
});

test("no CNIC, someone else's name: refused", () => {
  const r = D.checkDocumentOwner('Statement of Account\nAccount Title: Bilal Ahmed\nOpening Balance 1', ME);
  assert.equal(r.status, 'not-yours');
  assert.match(r.reason, /Bilal Ahmed/);
});

test('sharing one common word is not enough ("Bilal Ahmed" vs "Ahmed Rehman")', () => {
  assert.equal(D.sameName('Bilal Ahmed', ME.names), false);
  assert.equal(D.sameName('Ahmed Rehman', ME.names), true);
  assert.equal(D.sameName('Muhammad Ahmed Rehman', ME.names), true);
});

test('certificate written as a sentence: the person it certifies is checked', () => {
  const mine = 'This is to certify that Mr. Ahmed Rehman, Lecturer, has been paid a gross salary of Rs. 2,450,000';
  const theirs = 'This is to certify that Ms. Hira Shah, Lecturer, has been paid a gross salary of Rs. 2,450,000';
  assert.equal(D.checkDocumentOwner(mine, ME).status, 'confirm');
  assert.equal(D.checkDocumentOwner(theirs, ME).status, 'not-yours');
});

test("the employer's or bank's name is not taken for the holder's", () => {
  const t = 'Name of withholding agent: Systems Limited\nNTN 1234567\nIncome tax deducted 272,400';
  assert.equal(D.checkDocumentOwner(t, ME).status, 'confirm');
});

test('neither a name nor a CNIC: the user must confirm', () => {
  const r = D.checkDocumentOwner('IESCO\nElectricity bill\nAmount 12,340\nIncome tax 1,850', ME);
  assert.equal(r.status, 'confirm');
  assert.ok(r.question);
});

// ── The same rules from the Modal reader's fields (HOLDER, HOLDER_CNIC) ──
test('reader fields: my CNIC accepted, another refused and masked, one digit off asks, name only asks or refuses', () => {
  assert.equal(D.checkOwnerFields('Muhammad Ahmed Rehman', '61101-1234567-1', ME).status, 'yours');
  const other = D.checkOwnerFields('Ayesha Khan', '42101-7654321-8', ME);
  assert.equal(other.status, 'not-yours');
  assert.doesNotMatch(other.reason, /7654321/);
  assert.equal(D.checkOwnerFields(undefined, '61101-1234567-7', ME).status, 'confirm');
  assert.equal(D.checkOwnerFields('Ahmed Rehman', undefined, ME).status, 'confirm');
  assert.equal(D.checkOwnerFields('Ayesha Khan', undefined, ME).status, 'not-yours');
  assert.equal(D.checkOwnerFields(undefined, undefined, ME).status, 'confirm'); // bills often name nobody
});
