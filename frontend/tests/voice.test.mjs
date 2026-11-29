// Tests for Sahara's voice answers (lib/voice/*): the pure helpers, the scoring used by /dashboard/voice-test, and the
// worker client against a FAKE worker (no microphone, no model, no network).
//     node --test tests/
// The TypeScript files are compiled on the fly, like tests/docOwner.test.mjs.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'voice-'));

function compile(rel, out, replace = []) {
  let src = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  for (const [a, b] of replace) src = src.replace(a, b);
  const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
  fs.writeFileSync(path.join(tmp, out), js);
}
compile('lib/voice/audio.ts', 'audio.mjs');
compile('lib/voice/numbers.ts', 'numbers.mjs');
compile('lib/voice/extract.ts', 'extract.mjs', [["from './numbers'", "from './numbers.mjs'"]]);
compile('lib/voice/score.ts', 'score.mjs', [["from './extract'", "from './extract.mjs'"]]);
compile('lib/voice/whisperClient.ts', 'whisperClient.mjs', [["new URL('./whisper.worker.ts', import.meta.url)", "'fake-worker'"]]);
// pathToFileURL: on Windows a plain C:\\ path is not a valid import specifier (ERR_UNSUPPORTED_ESM_URL_SCHEME)
const load = (f) => import(pathToFileURL(path.join(tmp, f)).href);
const A = await load('audio.mjs');
const S = await load('score.mjs');

test('English and Urdu are both transcribed, never translated', () => {
  assert.deepEqual(A.whisperTask('en'), { language: 'english', task: 'transcribe' });
  assert.deepEqual(A.whisperTask('ur'), { language: 'urdu', task: 'transcribe' });
  assert.equal(A.modelId('base'), 'onnx-community/whisper-base');
});

test('model sizes: turbo runs on WebGPU, both turbo variants share one folder, the download script fetches the same files', () => {
  assert.equal(A.modelId('large-v3-turbo-q4'), 'onnx-community/whisper-large-v3-turbo');
  assert.equal(A.MODEL_SPEC['large-v3-turbo'].device, 'webgpu');
  assert.equal(A.MODEL_SPEC.small.device, 'wasm');
  const script = fs.readFileSync(path.join(ROOT, 'scripts/fetch-whisper-models.mjs'), 'utf8');
  for (const [size, spec] of Object.entries(A.MODEL_SPEC)) {
    assert.match(script, new RegExp(`"?${size}"?:`), `${size} missing from the download script`);
    for (const f of spec.files) assert.ok(script.includes(`"${f}"`), `${f} missing from the download script`);
  }
  assert.equal(A.webgpuOffered({ gpu: {} }), true);
  assert.equal(A.webgpuOffered({}), false);
  assert.equal(A.webgpuOffered(undefined), false);
});

test('text goes into the box after what is typed, never replacing it', () => {
  assert.equal(A.mergeIntoInput('', ' Yes, I filed. '), 'Yes, I filed.');
  assert.equal(A.mergeIntoInput('My bonus was', '50,000'), 'My bonus was 50,000');
  assert.equal(A.mergeIntoInput('Yes. ', 'In March'), 'Yes. In March');
  assert.equal(A.mergeIntoInput('kept', '   '), 'kept');
});

test('noise-only Whisper output is dropped; real text is kept', () => {
  assert.equal(A.cleanTranscript(' [BLANK_AUDIO] '), '');
  assert.equal(A.cleanTranscript('(music)'), '');
  assert.equal(A.cleanTranscript('  No,   I am   not retired. '), 'No, I am not retired.');
  assert.equal(A.cleanTranscript('I paid zakat (25,000)'), 'I paid zakat (25,000)');
});

test('runaway Whisper loops are dropped, normal answers are kept', () => {
  assert.equal(A.cleanTranscript('1.5.5.5.5.5.5.5.5.5.5.5.5.5.5.5.5.5.5.5.5.5'), '');
  assert.equal(A.cleanTranscript('good health and good health and good health and good health and good health'), '');
  assert.equal(A.cleanTranscript('no no no no no no'), '');
  assert.equal(A.cleanTranscript('Bonus was around 1 lakh'), 'Bonus was around 1 lakh');
  assert.equal(A.cleanTranscript('دو لاکھ پچاس ہزار'), 'دو لاکھ پچاس ہزار');
  assert.equal(A.cleanTranscript('Rs 1,00,000'), 'Rs 1,00,000');
  assert.ok(A.ERROR_TEXT_UR.silence && A.MAX_NEW_TOKENS <= 200);
});

test('silence check, mono mix, recording format, timer', () => {
  assert.ok(A.rms(new Float32Array(16000)) < A.SILENCE_RMS);
  assert.ok(A.rms(Float32Array.from({ length: 1600 }, (_, i) => Math.sin(i / 5) * 0.2)) > A.SILENCE_RMS);
  assert.deepEqual(Array.from(A.toMono([Float32Array.from([1, 0]), Float32Array.from([0, 1])])), [0.5, 0.5]);
  assert.equal(A.pickMimeType((t) => t === 'audio/mp4'), 'audio/mp4');
  assert.equal(A.pickMimeType(() => { throw new Error('old browser'); }), undefined);
  assert.equal(A.formatSeconds(65.9), '1:05');
});

test('microphone errors map to plain messages', () => {
  assert.equal(A.micErrorKind({ name: 'NotAllowedError' }), 'denied');
  assert.equal(A.micErrorKind({ name: 'NotFoundError' }), 'no-mic');
  assert.equal(A.micErrorKind(new Error('x')), 'failed');
  for (const k of ['unsupported', 'denied', 'no-mic', 'model-missing', 'silence', 'failed']) assert.ok(A.ERROR_TEXT[k]);
});

test("test rows: Sahara's questions, unique ids, an expected answer each, and the scoring rules", () => {
  const ids = S.TEST_ROWS.map((r) => r.id);
  assert.equal(new Set(ids).size, ids.length);
  assert.equal(S.TEST_ROWS.filter((r) => r.kind === 'yes_no' && r.source.startsWith('form.py')).length, 16);   // 4 gates + 11 + follow-up
  for (const k of ['taxpayer_type', 'amount', 'month', 'count']) assert.ok(S.TEST_ROWS.some((r) => r.kind === k), k);
  assert.ok(S.TEST_ROWS.every((r) => r.asks.endsWith('?') && r.say && r.expect !== undefined));
  const row = S.TEST_ROWS.find((r) => r.id === 'a6');
  assert.equal(S.score(row, { status: 'ok', value: 250000 }), 'correct');
  assert.equal(S.score(row, { status: 'ok', value: 205000 }), 'wrong_shown');
  assert.equal(S.score(row, { status: 'not_sure' }), 'not_sure');
  assert.equal(S.score(row, { status: 'no_answer' }), 'no_answer');
  assert.equal(S.score(S.TEST_ROWS.find((r) => r.id === 's1'), { status: 'no_answer' }), 'correct');
  assert.equal(S.csvRow(['a,b', 'say "hi"']), '"a,b","say ""hi"""');
});

// ---------------------------------------------------------------- worker client against a fake worker
class FakeWorker {
  static last = null;
  constructor() { FakeWorker.last = this; this.sent = []; }
  postMessage(msg, transfer) {
    this.sent.push({ msg, transfer });
    queueMicrotask(() => {
      if (msg.type === 'load') {
        this.onmessage({ data: { type: 'progress', size: msg.size, loaded: 50, total: 100 } });
        this.onmessage({ data: msg.size === 'small' ? { type: 'error', kind: 'model-missing', message: 'not found locally' }
                                                    : { type: 'ready', size: msg.size, device: 'wasm' } });
      } else if (msg.type === 'run') {
        this.onmessage({ data: { type: 'result', id: msg.id, text: ` ${msg.lang}:${msg.audio.length} `, seconds: 0.5, device: 'wasm' } });
      }
    });
  }
}
globalThis.Worker = FakeWorker;
const C = await load('whisperClient.mjs');

test('client: loads once, reports progress, and keeps the caller\'s audio intact', async () => {
  const seen = [];
  const off = C.onProgress((p) => seen.push(p.loaded / p.total));
  await C.loadModel('base');
  off();
  assert.deepEqual(seen, [0.5]);
  const audio = new Float32Array(1600);
  const r = await C.transcribe(audio, 'ur', 'base');
  assert.equal(r.text.trim(), 'ur:1600');
  assert.equal(audio.length, 1600, 'the original audio must not be detached (the test page reuses it)');
  const run = FakeWorker.last.sent.find((s) => s.msg.type === 'run');
  assert.equal(run.msg.size, 'base');
  assert.notEqual(run.transfer[0], audio.buffer);
});

test('client: a missing model is reported as model-missing', async () => {
  await assert.rejects(C.loadModel('small'), (e) => e.kind === 'model-missing');
});

test('spoken-question rows: unique ids, each asked at a real question, scored by word and character error rate', () => {
  const ids = new Set(S.QUESTION_ROWS.map((r) => r.id));
  assert.equal(ids.size, S.QUESTION_ROWS.length);
  const at = new Set(S.TEST_ROWS.map((r) => r.id));
  for (const r of S.QUESTION_ROWS) {
    assert.ok(at.has(r.at), `${r.id} asked at unknown question ${r.at}`);
    assert.ok(r.ref.length > 0 && /[?؟]\s*$/.test(r.say), r.id);
  }
  for (const style of ['English', 'Urdu', 'Mixed']) assert.ok(S.QUESTION_ROWS.filter((r) => r.style === style).length >= 5, style);
  const qm4 = S.QUESTION_ROWS.find((r) => r.id === 'qm4');
  assert.deepEqual(S.errorRates(qm4, 'بونس کا ٹیکس الگ سے لگتا ہے؟'), { wer: 0, cer: 0 });
  assert.equal(S.errorRates(qm4, 'bonus کا tax الگ سے لگتا ہے').wer, 0);          // English words in English letters
  assert.equal(S.errorRates(qm4, 'Bonus ka tax alag se lagta hai').wer, 0);      // written in Roman Urdu
  const one = S.errorRates(qm4, 'بونس کا ٹیکس الگ سے لگتا');                       // one word of seven missing
  assert.ok(Math.abs(one.wer - 1 / 7) < 1e-9 && one.cer > 0 && one.cer < 0.2);
  assert.equal(S.errorRates(qm4, '').wer, 1);
});

test('model choice: large-v3-turbo only on a graphics card with half-precision shaders, small otherwise', async () => {
  const gpu = (features) => ({ requestAdapter: async () => (features ? { features: new Set(features) } : null) });
  assert.equal(await A.chooseModel(gpu(['shader-f16'])), 'large-v3-turbo');
  assert.equal(await A.chooseModel(gpu([])), 'small');
  assert.equal(await A.chooseModel(gpu(null)), 'small');                       // no adapter
  assert.equal(await A.chooseModel(undefined), 'small');                       // no WebGPU at all
  assert.equal(await A.chooseModel({ requestAdapter: async () => { throw new Error('x'); } }), 'small');
});

test('tax-word hint: the prefix puts the hint before the transcript, and only what follows it is kept', () => {
  const special = { '<|startofprev|>': 1, '<|startoftranscript|>': 2, '<|ur|>': 3, '<|en|>': 4, '<|transcribe|>': 5, '<|notimestamps|>': 6 };
  const encode = (t) => (t in special ? [special[t]] : [...t.trim()].slice(0, 3).map((c) => 100 + c.charCodeAt(0) % 50));
  const p = A.hintedPrefix(encode, 'ur');
  assert.equal(p[0], 1);
  assert.deepEqual(p.slice(-4), [2, 3, 5, 6]);
  assert.ok(p.length > 5);                                                     // the hint tokens sit in between
  assert.deepEqual(A.hintedPrefix(encode, 'en').slice(-4), [2, 4, 5, 6]);
  assert.deepEqual(A.afterPrefix([...p, 900, 901], p), [900, 901]);
  assert.throws(() => A.afterPrefix([2, 3, 5, 6, 900], p));                    // output must repeat the prefix
  assert.throws(() => A.hintedPrefix(() => [7, 8], "en"));                    // special tokens must be single tokens
  assert.match(A.HINT_TEXT.en, /Zakat/);
  assert.match(A.HINT_TEXT.ur, /زکوٰۃ/);
  assert.equal(A.VOICE_USE_HINT, false);                                       // off in the chat until tested
});

// Outputs taken from the 2026-11-29 answer test (sahara_voice_test_1.csv).
test('turbo writing Urdu answers in the wrong alphabet is caught (and redone with small); real Urdu is not', () => {
  for (const t of ['Nei.', 'Vínahý', 'Marge', 'Jíha, mونus, میلہا تھا', 'Optóbel قبل ہے.', 'Pentýslag', 'Nei, siruf salerí her.']) {
    assert.equal(A.wrongScript(t, 'ur'), true, t);
  }
  for (const t of ['جی نہیں', 'نہیں, siruf salری ہے.', 'نہیں میرا کوئی business نہیں ہے', 'دو لاکھ پچاس ہزار', '']) {
    assert.equal(A.wrongScript(t, 'ur'), false, t);
  }
  assert.equal(A.wrongScript('No.', 'en'), false);                      // English chosen: English letters are right
});

test('Whisper inventions on near-silence are dropped: "music" in Urdu, and the hint looping', () => {
  assert.equal(A.cleanTranscript('موسیقی'), '');
  assert.equal(A.cleanTranscript('(موسیقی)'), '');
  const loop = 'بی آر، این، سوالات، پرائز بی آر، این، سوالات، پرائز بی آر، این، سوالات، پرائز بی آر، این';
  assert.equal(A.cleanTranscript(loop), '');
  assert.equal(A.cleanTranscript('میرے پاس صرف بینک اکاؤنٹ ہے کیا وہ بھی ویلتھ اسٹیٹمنٹ میں جائے گا'), 'میرے پاس صرف بینک اکاؤنٹ ہے کیا وہ بھی ویلتھ اسٹیٹمنٹ میں جائے گا');
  assert.equal(A.cleanTranscript('Yes, yes, I did. Yes.'), 'Yes, yes, I did. Yes.');
});

test('the hint is for turbo only, never names "questions", and stays off until decided', () => {
  assert.equal(A.hintOn('small'), false);
  assert.equal(A.VOICE_USE_HINT, false);
  assert.ok(A.HINT_MODELS.includes('large-v3-turbo') && !A.HINT_MODELS.includes('small'));
  assert.doesNotMatch(A.HINT_TEXT.en, /question/i);
  assert.doesNotMatch(A.HINT_TEXT.ur, /سوال/);
});
