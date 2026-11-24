// FILE: frontend/lib/extract/docType.ts | M1a: WHAT KIND OF DOCUMENT IS THIS?
// Runs the model trained by training/documents/train_doctype.py (TF-IDF of words and character n-grams + logistic
// regression), exported to public/models/m1a_doctype.json. Plain maths, no library: the same steps as
// scikit-learn, checked against it in training (largest probability difference recorded in results/m1a_eval.json)
// and here by tests/docType.test.mjs.

import type { DocType } from './schema';

interface Part {
  vocab: Record<string, number>;
  idf: number[];
}
export interface DocTypeModel {
  kind: 'sahara-m1a-doctype/1';
  classes: DocType[];
  words: Part;
  chars: Part;
  coef: number[][];
  intercept: number[];
}

export interface DocTypeResult {
  type: DocType;
  confidence: number;
  /** All types, most likely first. */
  ranked: { type: DocType; p: number }[];
}

// scikit-learn's default token pattern \b\w\w+\b: runs of two or more word characters.
const WORD = /[\p{L}\p{N}_]{2,}/gu;

export function wordFeatures(text: string): string[] {
  const toks = text.toLowerCase().match(WORD) ?? [];
  const out = [...toks];
  for (let i = 0; i + 1 < toks.length; i++) out.push(`${toks[i]} ${toks[i + 1]}`);
  return out;
}

/** Character 2-5-grams inside each word, padded with a space on each side (scikit-learn's "char_wb"). */
export function charFeatures(text: string): string[] {
  const out: string[] = [];
  const words = text.toLowerCase().replace(/\s\s+/g, ' ').split(/\s+/).filter(Boolean);
  for (const raw of words) {
    const w = ` ${raw} `;
    for (let n = 2; n <= 5; n++) {
      let off = 0;
      out.push(w.slice(off, off + n));
      while (off + n < w.length) {
        off++;
        out.push(w.slice(off, off + n));
      }
      if (off === 0) break;
    }
  }
  return out;
}

function vectorise(feats: string[], part: Part): Map<number, number> {
  const counts = new Map<number, number>();
  for (const f of feats) {
    const i = part.vocab[f];
    if (i !== undefined) counts.set(i, (counts.get(i) ?? 0) + 1);
  }
  const v = new Map<number, number>();
  let sq = 0;
  for (const [i, c] of counts) {
    const x = (1 + Math.log(c)) * part.idf[i];
    v.set(i, x);
    sq += x * x;
  }
  const norm = Math.sqrt(sq) || 1;
  for (const [i, x] of v) v.set(i, x / norm);
  return v;
}

export function classify(model: DocTypeModel, text: string): DocTypeResult {
  const w = vectorise(wordFeatures(text), model.words);
  const c = vectorise(charFeatures(text), model.chars);
  const nw = model.words.idf.length;
  const scores = model.coef.map((row, k) => {
    let s = model.intercept[k];
    for (const [i, x] of w) s += x * row[i];
    for (const [i, x] of c) s += x * row[nw + i];
    return s;
  });
  const mx = Math.max(...scores);
  const e = scores.map((s) => Math.exp(s - mx));
  const z = e.reduce((a, b) => a + b, 0);
  const ranked = model.classes.map((type, k) => ({ type, p: e[k] / z })).sort((a, b) => b.p - a.p);
  return { type: ranked[0].type, confidence: ranked[0].p, ranked };
}

let cached: Promise<DocTypeModel> | null = null;

/** The model, downloaded once from the app itself. */
export function loadDocTypeModel(url = '/models/m1a_doctype.json'): Promise<DocTypeModel> {
  cached ??= fetch(url).then((r) => {
    if (!r.ok) throw new Error('The document-type model is missing (public/models/m1a_doctype.json).');
    return r.json() as Promise<DocTypeModel>;
  });
  return cached;
}
