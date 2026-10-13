// Copies the OCR engine and English language data into public/tesseract so
// the app serves them itself, instead of downloading them from a CDN in the
// user's browser (slow, and fails if the CDN is blocked or the connection drops).
//
// Runs automatically after `npm install` (see "postinstall" in package.json).
// Run it by hand with: node scripts/copy-ocr-assets.mjs

import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(root, "public", "tesseract");
mkdirSync(join(out, "lang"), { recursive: true });

const tesseractDist = join(dirname(require.resolve("tesseract.js/package.json")), "dist");
const coreDir = dirname(require.resolve("tesseract.js-core/package.json"));
const langDir = dirname(require.resolve("@tesseract.js-data/eng/package.json"));

const files = [
  [join(tesseractDist, "worker.min.js"), join(out, "worker.min.js")],
  // The engine picks the fastest build the browser supports.
  ...["tesseract-core-lstm", "tesseract-core-simd-lstm", "tesseract-core-relaxedsimd-lstm"].flatMap((name) => [
    [join(coreDir, `${name}.wasm.js`), join(out, `${name}.wasm.js`)],
    [join(coreDir, `${name}.wasm`), join(out, `${name}.wasm`)],
  ]),
  // English, the compact "best_int" model that tesseract.js uses by default.
  [join(langDir, "4.0.0_best_int", "eng.traineddata.gz"), join(out, "lang", "eng.traineddata.gz")],
];

for (const [from, to] of files) {
  if (!existsSync(from)) {
    console.error(`copy-ocr-assets: missing ${from}`);
    process.exit(1);
  }
  copyFileSync(from, to);
}
console.log(`copy-ocr-assets: copied ${files.length} files to public/tesseract`);
