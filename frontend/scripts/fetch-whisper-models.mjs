// Downloads Whisper model files ONCE, at setup time, into public/models/onnx-community/whisper-<size>/ so the app
// serves them itself. Users' browsers never contact Hugging Face, and no audio is ever sent anywhere: the files
// come IN once; speech is turned into text inside the browser.
//
// Usage (from frontend/):
//   node scripts/fetch-whisper-models.mjs                 # small (the size the chat uses)
//   node scripts/fetch-whisper-models.mjs tiny base small # all three, for the /dashboard/voice-test comparison
//
// Only the 8-bit ("quantized") weights are fetched: that is what the worker loads (device wasm, dtype q8).
// Approximate download: tiny ~45 MB, base ~80 MB, small ~250 MB. Files already present are skipped.
// public/models/onnx-community/ is in .gitignore: model weights are not committed.

import { createWriteStream, existsSync, mkdirSync, statSync, renameSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const HOST = "https://huggingface.co";
const SIZES = new Set(["tiny", "base", "small"]);
const WEIGHTS = ["onnx/encoder_model_quantized.onnx", "onnx/decoder_model_merged_quantized.onnx"];

const sizes = process.argv.slice(2).length ? process.argv.slice(2) : ["small"];
for (const s of sizes) {
  if (!SIZES.has(s)) {
    console.error(`fetch-whisper-models: unknown size "${s}" (use tiny, base or small)`);
    process.exit(2);
  }
}

async function listTopLevelConfigs(repo) {
  const res = await fetch(`${HOST}/api/models/${repo}/tree/main`);
  if (!res.ok) throw new Error(`listing ${repo}: HTTP ${res.status}`);
  const entries = await res.json();
  return entries.filter((e) => e.type === "file" && /\.(json|txt)$/.test(e.path)).map((e) => e.path);
}

async function download(repo, file, dir) {
  const to = join(dir, file);
  if (existsSync(to) && statSync(to).size > 0) return "kept";
  mkdirSync(dirname(to), { recursive: true });
  const res = await fetch(`${HOST}/${repo}/resolve/main/${file}`);
  if (!res.ok || !res.body) throw new Error(`${repo}/${file}: HTTP ${res.status}`);
  const tmp = `${to}.part`;
  await pipeline(Readable.fromWeb(res.body), createWriteStream(tmp));
  renameSync(tmp, to);
  return "downloaded";
}

try {
  for (const size of sizes) {
    const repo = `onnx-community/whisper-${size}`;
    const dir = join(root, "public", "models", repo);
    const files = [...(await listTopLevelConfigs(repo)), ...WEIGHTS];
    for (const f of files) {
      const what = await download(repo, f, dir);
      console.log(`  ${what.padEnd(10)} ${repo}/${f}`);
    }
    console.log(`fetch-whisper-models: whisper-${size} ready in public/models/${repo}`);
  }
} catch (err) {
  const cause = err?.cause?.code ?? err?.cause?.message ?? "";
  console.error(`fetch-whisper-models: download failed: ${err.message}${cause ? ` (${cause})` : ""}`);
  console.error("Check the internet connection and run it again: finished files are kept, the rest are downloaded again.");
  process.exit(1);
}
