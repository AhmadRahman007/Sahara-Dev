// Baseline for M1: the app's current hand-written rules (the 60% app's frontend/lib/intake/extract/parsers.ts, frozen in baseline/), scored on the
// same documents as the model.
//
//     node evaluate_rules.mjs                  # val, test_synthetic (and test_ocr, test_real if they exist)
//
// A field counts as correct when the rules return the same value as the document (amounts compared as digits,
// names compared ignoring case and punctuation). PERIOD is not scored for the rules: they rewrite the dates.
// Only the three document types the rules read are scored here.
// Writes results/rules_eval.json.

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../..");
const require = createRequire(path.join(ROOT, "frontend/package.json"));
const ts = require("typescript");

// Compile parsers.ts to plain JS (it has only type imports) and load it.
const src = fs.readFileSync(path.join(HERE, "baseline/parsers_60pct.ts"), "utf8");
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 } }).outputText;
const tmp = path.join(HERE, ".parsers.compiled.mjs");
fs.writeFileSync(tmp, js);
const { parseDocument } = await import(tmp);
fs.unlinkSync(tmp);

const READER = { salary_certificate: "salary-certificate", bank_tax_certificate: "bank-tax-certificate", bank_statement: "bank-statement" };
// The rules only read three document types; the other 13 have no rules at all (0%).
const KEYS = {
  salary_certificate: { ISSUER: "employerName", ISSUER_NTN: "employerNtn", GROSS: "grossSalary", BASIC: "basicSalary",
    MEDICAL: "medicalAllowance", TAX: "taxDeducted" },
  bank_tax_certificate: { ISSUER: "bankName", PROFIT: "profit", TAX: "taxOnProfit", ZAKAT: "zakat" },
  bank_statement: { ISSUER: "bankName", ACCOUNT: "account", OPENING: "openingBalance", CLOSING: "closingBalance" },
};
const AMOUNTS = new Set(["GROSS", "BASIC", "MEDICAL", "TAX", "PROFIT", "ZAKAT", "OPENING", "CLOSING"]);
const digits = (s) => String(s).replace(/\.00$/, "").replace(/[^0-9]/g, "");
const loose = (s) => String(s).toLowerCase().replace(/[^a-z0-9]/g, "");

function same(label, got, gold) {
  if (!got) return false;
  if (AMOUNTS.has(label) || label === "ISSUER_NTN" || label === "ACCOUNT") return digits(got) === digits(gold);
  const a = loose(got), b = loose(gold);
  return a === b || (a.length > 2 && (a.includes(b) || b.includes(a)));
}

function score(file) {
  const rows = fs.readFileSync(file, "utf8").trim().split("\n").map((l) => JSON.parse(l)).filter((r) => KEYS[r.doc_type]);
  const per = {};
  let docsAllAmounts = 0;
  for (const row of rows) {
    const fields = Object.fromEntries(parseDocument(READER[row.doc_type], row.text).fields.map((f) => [f.key, f.value]));
    const gold = {};
    for (const s of row.spans) (gold[s.label] ??= []).push(row.text.slice(s.start, s.end));
    let allOk = true;
    const KEY = KEYS[row.doc_type];
    for (const [label, values] of Object.entries(gold)) {
      if (!KEY[label]) continue;
      const ok = values.some((v) => same(label, fields[KEY[label]], v));
      (per[label] ??= { correct: 0, total: 0 }).total++;
      if (ok) per[label].correct++;
      if (AMOUNTS.has(label) && !ok) allOk = false;
    }
    if (allOk) docsAllAmounts++;
  }
  const amountTotals = Object.entries(per).filter(([k]) => AMOUNTS.has(k)).reduce((a, [, v]) => [a[0] + v.correct, a[1] + v.total], [0, 0]);
  return {
    documents: rows.length,
    amount_fields_correct: +(amountTotals[0] / amountTotals[1]).toFixed(4),
    documents_with_every_amount_right: +(docsAllAmounts / rows.length).toFixed(4),
    per_field: Object.fromEntries(Object.entries(per).sort().map(([k, v]) => [k, +(v.correct / v.total).toFixed(3)])),
  };
}

const out = {};
for (const split of ["val", "test_synthetic", "test_ocr", "test_v2", "test_v2_ocr", "test_v2_ocr_hard", "test_real"]) {
  const f = path.join(HERE, "data", `${split}.jsonl`);
  if (!fs.existsSync(f)) continue;
  out[split] = score(f);
  console.log(split.padEnd(15), "amount fields", out[split].amount_fields_correct, " documents fully right", out[split].documents_with_every_amount_right);
  console.log("               ", JSON.stringify(out[split].per_field));
}
fs.mkdirSync(path.join(HERE, "results"), { recursive: true });
fs.writeFileSync(path.join(HERE, "results", "rules_eval.json"), JSON.stringify(out, null, 2));
