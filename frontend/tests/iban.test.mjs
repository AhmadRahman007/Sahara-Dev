// The IBAN box on "What IRIS will also ask" (lib/sahara/iban.ts): a 21-character IBAN got through on 19 Dec 2026.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const out = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'iban-')), 'i.mjs');
fs.writeFileSync(out, ts.transpileModule(fs.readFileSync(path.join(ROOT, 'lib/sahara/iban.ts'), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
const { ibanProblem } = await import(pathToFileURL(out).href);

test('IBANs and wallet numbers', () => {
  assert.equal(ibanProblem(''), null);
  assert.equal(ibanProblem('PK22HABB0000123456789012'), null);
  assert.equal(ibanProblem('pk22 habb 0000 1234 5678 9012'), null);
  assert.equal(ibanProblem('03001234567'), null);
  assert.match(ibanProblem('PK7171232344575839390'), /24 characters; this has 21/);
  assert.match(ibanProblem('PK23HABB0000123456789012'), /check digits/);
  assert.match(ibanProblem('GB22HABB0000123456789012'), /starts with PK/);
});
