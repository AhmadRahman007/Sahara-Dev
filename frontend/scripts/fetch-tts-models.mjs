// Downloads the on-device Urdu voice used by Sahara's read-aloud (Nawa-TTS, MIT licence) into
// public/models/mahwizzzz/Nawa-TTS/, so the browser loads it from this app and never from Hugging Face.
//   node scripts/fetch-tts-models.mjs            # what the chat uses: Nawa INT8 (8.6 MB, Urdu) and Supertonic 3
//                                                # (about 400 MB, English on WebGPU devices; code MIT, weights
//                                                # OpenRAIL-M; pinned archived snapshot)
//   node scripts/fetch-tts-models.mjs fp16       # also Nawa's 12.4 MB half-precision model, for comparison
//   node scripts/fetch-tts-models.mjs no-supertonic   # Nawa only
// Devices without WebGPU read English with the browser's own on-device voice. Files already present are skipped.

import { createWriteStream, existsSync, mkdirSync, statSync, renameSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const HOST = "https://huggingface.co";
const REPO = "mahwizzzz/Nawa-TTS";
const VARIANTS = { int8: "nawa_int8.onnx", fp16: "nawa_fp16.onnx", fp32: "nawa_fp32.onnx" };

const args = process.argv.slice(2);
const withSupertonic = !args.includes("no-supertonic");
const wanted = ["int8", ...args.filter((a) => a !== "supertonic" && a !== "no-supertonic")];
const ST_REPO = "supertone-oss-archive/supertonic-3";
const ST_REV = "aafc6e32416a594460b32413efc49d7fe4ce6d46";   // the snapshot the upstream README pins
for (const v of wanted) {
  if (!(v in VARIANTS)) {
    console.error(`fetch-tts-models: unknown variant "${v}" (use ${Object.keys(VARIANTS).join(", ")})`);
    process.exit(2);
  }
}

async function download(file, dir, repo = REPO, rev = "main") {
  const to = join(dir, file);
  if (existsSync(to) && statSync(to).size > 0) return "kept";
  mkdirSync(dirname(to), { recursive: true });
  const res = await fetch(`${HOST}/${repo}/resolve/${rev}/${file}`);
  if (!res.ok || !res.body) throw new Error(`${repo}/${file}: HTTP ${res.status}`);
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
  if (withSupertonic) {
    const stDir = join(root, "public", "models", ST_REPO);
    const list = async (folder) => {
      const res = await fetch(`${HOST}/api/models/${ST_REPO}/tree/${ST_REV}/${folder}`);
      if (!res.ok) throw new Error(`listing ${ST_REPO}/${folder}: HTTP ${res.status}`);
      return (await res.json()).filter((e) => e.type === "file").map((e) => e.path);
    };
    const need = ["duration_predictor.onnx", "text_encoder.onnx", "vector_estimator.onnx", "vocoder.onnx", "tts.json", "unicode_indexer.json"];
    const onnx = await list("onnx");
    for (const f of need) if (!onnx.includes(`onnx/${f}`)) throw new Error(`onnx/${f} is not in ${ST_REPO}@${ST_REV}`);
    const voices = (await list("voice_styles")).filter((p) => /\/[FM][1-5]\.json$/.test(p));
    for (const f of [...need.map((x) => `onnx/${x}`), ...voices, "LICENSE"]) {
      const what = await download(f, stDir, ST_REPO, ST_REV);
      console.log(`  ${what.padEnd(10)} ${f} (${(statSync(join(stDir, f)).size / 1e6).toFixed(1)} MB)`);
    }
    console.log(`fetch-tts-models: Supertonic 3 ready in public/models/${ST_REPO} (weights: OpenRAIL-M, see LICENSE there)`);
  }
} catch (e) {
  console.error(`fetch-tts-models: ${e.message}`);
  process.exit(1);
}
