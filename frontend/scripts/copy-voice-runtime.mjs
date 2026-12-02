// Copies the ONNX runtime's WebAssembly files (used by the voice input's Whisper worker) into public/ort, so the
// browser loads them from this app instead of cdn.jsdelivr.net (the library's default). Same idea as
// copy-ocr-assets.mjs. Runs after `npm install` (see "postinstall" in package.json).
// Run it by hand with: node scripts/copy-voice-runtime.mjs

import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(root, "public", "ort");
mkdirSync(out, { recursive: true });

// onnxruntime-web must be the copy @huggingface/transformers uses (npm nests it there if versions differ),
// so the WASM matches the worker's JavaScript.
const candidates = [
  join(root, "node_modules", "@huggingface", "transformers", "node_modules", "onnxruntime-web", "dist"),
  join(root, "node_modules", "onnxruntime-web", "dist"),
];
const ortDist = candidates.find((d) => existsSync(d));
if (!ortDist) {
  console.error("copy-voice-runtime: onnxruntime-web not found (run npm install)");
  process.exit(1);
}

// "asyncify" is the build Transformers.js picks; the plain build is its fallback for older Safari.
const names = ["ort-wasm-simd-threaded.asyncify", "ort-wasm-simd-threaded"];
const files = names.flatMap((n) => [`${n}.mjs`, `${n}.wasm`]);
for (const f of files) {
  const from = join(ortDist, f);
  if (!existsSync(from)) {
    console.error(`copy-voice-runtime: missing ${from}`);
    process.exit(1);
  }
  copyFileSync(from, join(out, f));
}
console.log(`copy-voice-runtime: copied ${files.length} files to public/ort`);
