// Downloads Whisper model files ONCE, at setup time, into public/models/onnx-community/whisper-<size>/ so the app
// serves them itself. Users' browsers never contact Hugging Face, and no audio is ever sent anywhere: the files
// come IN once; speech is turned into text inside the browser.
//
// Usage (from frontend/):
//   node scripts/fetch-whisper-models.mjs                 # small + large-v3-turbo (what the chat uses, ~1.7 GB)
//   node scripts/fetch-whisper-models.mjs tiny base small # CPU sizes, for the /dashboard/voice-test comparison
//   node scripts/fetch-whisper-models.mjs large-v3-turbo large-v3-turbo-q4   # WebGPU candidates (large download)
//
// Only the weights the worker loads are fetched (FILES below must match MODEL_SPEC in lib/voice/audio.ts; a unit
// test checks this). Each file's size is printed. Approximate download: tiny ~40 MB, base ~75 MB, small ~240 MB,
// large-v3-turbo ~1.4 GB, large-v3-turbo-q4 ~0.5 GB (both turbo variants share one folder and the decoder).
// Files already present are skipped.
// public/models/onnx-community/ is in .gitignore: model weights are not committed.

import { createWriteStream, existsSync, mkdirSync, statSync, renameSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const HOST = "https://huggingface.co";
const Q8 = ["onnx/encoder_model_quantized", "onnx/decoder_model_merged_quantized"];
const FILES = {
  tiny: Q8, base: Q8, small: Q8,
  "large-v3-turbo": ["onnx/encoder_model_fp16", "onnx/decoder_model_merged_q4"],
  "large-v3-turbo-q4": ["onnx/encoder_model_q4", "onnx/decoder_model_merged_q4"],
};
const SIZES = new Set(Object.keys(FILES));
const repoOf = (size) => `onnx-community/whisper-${size.replace(/-q4$/, "")}`;

const sizes = process.argv.slice(2).length ? process.argv.slice(2) : ["small", "large-v3-turbo"];   // what the chat uses
for (const s of sizes) {
  if (!SIZES.has(s)) {
    console.error(`fetch-whisper-models: unknown size "${s}" (use ${[...SIZES].join(", ")})`);
    process.exit(2);
  }
}

async function list(repo, folder = "") {
  const res = await fetch(`${HOST}/api/models/${repo}/tree/main${folder ? `/${folder}` : ""}`);
  if (!res.ok) throw new Error(`listing ${repo}/${folder}: HTTP ${res.status}`);
  return (await res.json()).filter((e) => e.type === "file");
}

/** "onnx/encoder_model_fp16" -> that .onnx file plus any ".onnx_data" external-data parts (big models). */
function weightFiles(onnxEntries, prefixes) {
  const out = [];
  for (const p of prefixes) {
    const hits = onnxEntries.filter((e) => e.path === `${p}.onnx` || e.path.startsWith(`${p}.onnx_data`));
    if (!hits.some((e) => e.path === `${p}.onnx`)) throw new Error(`${p}.onnx is not in the model repository`);
    out.push(...hits);
  }
  return out;
}
const mb = (bytes) => `${(bytes / 1e6).toFixed(0)} MB`;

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
    const repo = repoOf(size);
    const dir = join(root, "public", "models", repo);
    const configs = (await list(repo)).filter((e) => /\.(json|txt)$/.test(e.path));
    const weights = weightFiles(await list(repo, "onnx"), FILES[size]);
    const total = weights.reduce((n, e) => n + (e.lfs?.size ?? e.size ?? 0), 0);
    console.log(`fetch-whisper-models: whisper-${size}, weights ${mb(total)}`);
    for (const e of [...configs, ...weights]) {
      const what = await download(repo, e.path, dir);
      console.log(`  ${what.padEnd(10)} ${e.path} (${mb(e.lfs?.size ?? e.size ?? 0)})`);
    }
    console.log(`fetch-whisper-models: whisper-${size} ready in public/models/${repo}`);
  }
} catch (err) {
  const cause = err?.cause?.code ?? err?.cause?.message ?? "";
  console.error(`fetch-whisper-models: download failed: ${err.message}${cause ? ` (${cause})` : ""}`);
  console.error("Check the internet connection and run it again: finished files are kept, the rest are downloaded again.");
  process.exit(1);
}
