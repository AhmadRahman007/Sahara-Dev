// Downloads the on-device Urdu voice used by Sahara's read-aloud (Nawa-TTS, MIT licence) into
// public/models/mahwizzzz/Nawa-TTS/, so the browser loads it from this app and never from Hugging Face.
//   node scripts/fetch-tts-models.mjs            # the 8.6 MB INT8 model (what the chat uses)
//   node scripts/fetch-tts-models.mjs fp16       # also the 12.4 MB half-precision one, for comparison
// English uses the browser's own on-device voices and needs no download. Files already present are skipped.

import { createWriteStream, existsSync, mkdirSync, statSync, renameSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const HOST = "https://huggingface.co";
const REPO = "mahwizzzz/Nawa-TTS";
const VARIANTS = { int8: "nawa_int8.onnx", fp16: "nawa_fp16.onnx", fp32: "nawa_fp32.onnx" };

const wanted = ["int8", ...process.argv.slice(2)];
for (const v of wanted) {
  if (!(v in VARIANTS)) {
    console.error(`fetch-tts-models: unknown variant "${v}" (use ${Object.keys(VARIANTS).join(", ")})`);
    process.exit(2);
  }
}

async function download(file, dir) {
  const to = join(dir, file);
  if (existsSync(to) && statSync(to).size > 0) return "kept";
  mkdirSync(dirname(to), { recursive: true });
  const res = await fetch(`${HOST}/${REPO}/resolve/main/${file}`);
  if (!res.ok || !res.body) throw new Error(`${REPO}/${file}: HTTP ${res.status}`);
  const tmp = `${to}.part`;
  await pipeline(Readable.fromWeb(res.body), createWriteStream(tmp));
  renameSync(tmp, to);
  return "downloaded";
}

try {
  const dir = join(root, "public", "models", REPO);
  for (const f of ["tokenizer.json", "config.json", ...new Set(wanted.map((v) => VARIANTS[v]))]) {
    const what = await download(f, dir);
    console.log(`  ${what.padEnd(10)} ${f} (${(statSync(join(dir, f)).size / 1e6).toFixed(1)} MB)`);
  }
  console.log(`fetch-tts-models: Nawa-TTS ready in public/models/${REPO}`);
} catch (e) {
  console.error(`fetch-tts-models: ${e.message}`);
  process.exit(1);
}
