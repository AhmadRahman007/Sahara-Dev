// Vakil's language detection and redaction (lib/vakil/language.ts): which questions are translated to English
// before the law search, and what never reaches the language model.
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
const V = await load('lib/vakil/language.ts');

test('Urdu script is Urdu, even with English tax words mixed in', () => {
  for (const q of ['میری تنخواہ سے ٹیکس کٹتا ہے', 'کیا ATL سے نام نکل گیا تو زیادہ tax لگے گا', 'زکوٰۃ']) {
    assert.equal(V.questionLanguage(q), 'ur', q);
  }
});

test('Roman Urdu needs two Roman Urdu words', () => {
  for (const q of ['meri tankhwah par kitna tax hai', 'kya mujhe return file karni hogi', 'zakat kitni katti hai']) {
    assert.equal(V.questionLanguage(q), 'roman', q);
  }
});

test('English stays English (no translation call): words shared with Urdu do not count', () => {
  for (const q of ['How is salary taxed?', 'section 149', 'tax to pay on my main job and part time work',
    'Is Zakat deductible?', 'what is the tax on a car', 'withholding tax on electricity bill']) {
    assert.equal(V.questionLanguage(q), 'en', q);
  }
});

test('personal identifiers are removed before the model; amounts, sections and years stay', () => {
  const t = V.redact('CNIC 35202-1234567-1, call 0300 1234567, a@b.pk, IBAN PK36SCBL0000001123456702, NTN 1234567-8');
  for (const leak of ['35202', '1234567', 'a@b.pk', 'PK36']) assert.ok(!t.includes(leak), `${leak} in ${t}`);
  assert.equal(V.redact('salary of Rs 2,400,000 in tax year 2026 under s.149(1)'), 'salary of Rs 2,400,000 in tax year 2026 under s.149(1)');
  assert.equal(V.redact('میرا شناختی کارڈ 3520212345671 ہے'), 'میرا شناختی کارڈ [CNIC] ہے');
});
