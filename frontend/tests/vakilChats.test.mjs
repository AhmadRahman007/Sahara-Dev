// Vakil's chat history (lib/vakil/chats.ts): titles, order, the cap, safe reading, and a full browser storage.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(ROOT, 'package.json'))('typescript');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'sahara-'));
async function load(rel) {
  const src = fs.readFileSync(path.join(ROOT, rel), 'utf8');
  const out = path.join(tmp, path.basename(rel).replace(/\.ts$/, '.mjs'));
  fs.writeFileSync(out, ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText);
  return import(pathToFileURL(out).href);
}
const C = await load('lib/vakil/chats.ts');
const q = (text) => ({ role: 'user', text });
const a = (text) => ({ role: 'assistant', text });

test('the title is the first question on one line, shortened; Urdu stays Urdu', () => {
  assert.equal(C.titleFrom([q('How is   salary\ntaxed?'), a('...')]), 'How is salary taxed?');
  assert.equal(C.titleFrom([q('x'.repeat(100))]).length, 60);
  assert.ok(C.titleFrom([q('x'.repeat(100))]).endsWith('…'));
  assert.equal(C.titleFrom([q('کیا زکوٰۃ دینے سے میرا ٹیکس کم ہوتا ہے؟')]), 'کیا زکوٰۃ دینے سے میرا ٹیکس کم ہوتا ہے؟');
  assert.equal(C.titleFrom([]), 'New chat');
});

test('saving a chat again replaces it, keeps when it started, and moves it to the top', () => {
  let list = C.upsertChat([], { id: 'a', taxYear: 2027, msgs: [q('first')] }, 1000);
  list = C.upsertChat(list, { id: 'b', taxYear: 2026, msgs: [q('second')] }, 2000);
  assert.deepEqual(list.map((c) => c.id), ['b', 'a']);
  list = C.upsertChat(list, { id: 'a', taxYear: 2027, msgs: [q('first'), a('answer'), q('more')] }, 3000);
  assert.deepEqual(list.map((c) => c.id), ['a', 'b']);
  assert.equal(list[0].created, 1000);
  assert.equal(list[0].updated, 3000);
  assert.equal(list[0].msgs.length, 3);
  assert.equal(list[0].title, 'first');
});

test('at most MAX_CHATS are kept, the oldest go first; deleting removes one', () => {
  let list = [];
  for (let i = 0; i < C.MAX_CHATS + 5; i++) list = C.upsertChat(list, { id: `c${i}`, taxYear: 2027, msgs: [q(`q${i}`)] }, i);
  assert.equal(list.length, C.MAX_CHATS);
  assert.equal(list[0].id, `c${C.MAX_CHATS + 4}`);
  assert.ok(!list.some((c) => c.id === 'c0'));
  assert.equal(C.removeChat(list, list[0].id).length, C.MAX_CHATS - 1);
});

test('reading what was saved never throws: broken text, wrong shapes and empty chats are dropped', () => {
  assert.deepEqual(C.parseChats(null), []);
  assert.deepEqual(C.parseChats('not json'), []);
  assert.deepEqual(C.parseChats('{"a":1}'), []);
  const ok = { id: 'x', updated: 5, msgs: [q('hello')] };
  const out = C.parseChats(JSON.stringify([ok, { id: 'y', updated: 6, msgs: [] }, { nope: true }, null]));
  assert.equal(out.length, 1);
  assert.equal(out[0].title, 'hello');
  assert.equal(out[0].taxYear, 2027);
  assert.equal(out[0].created, 5);
});

test('a full storage drops the oldest chats until the list fits; a blocked one keeps them in memory', () => {
  const list = [1, 2, 3].map((i) => ({ id: `c${i}`, title: `t${i}`, taxYear: 2027, created: i, updated: 10 - i, msgs: [q('x'.repeat(100))] }));
  const written = {};
  const small = { setItem(k, v) { if (v.length > 400) throw new Error('QuotaExceededError'); written[k] = v; }, removeItem(k) { delete written[k]; } };
  const kept = C.saveChats(small, 'vakil.chats.u', list);
  assert.ok(kept.length < 3 && kept.length >= 1);
  assert.equal(kept[0].id, 'c1');                                    // the newest stays
  assert.equal(JSON.parse(written['vakil.chats.u']).length, kept.length);
  const blocked = { setItem() { throw new Error('SecurityError'); }, removeItem() {} };
  assert.equal(C.saveChats(blocked, 'k', list.slice(0, 1)).length, 1);
  assert.equal(C.saveChats(null, 'k', list).length, 3);
  C.saveChats(small, 'vakil.chats.u', []);
  assert.equal(written['vakil.chats.u'], undefined);                 // no chats: the key is removed
  assert.equal(C.chatsKey('abc'), 'vakil.chats.abc');
});
