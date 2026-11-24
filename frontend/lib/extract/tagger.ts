// FILE: frontend/lib/extract/tagger.ts | M1b: TOKENS, WINDOWS AND SPANS (no model here; see fields.ts)
// The same steps as training/documents/train_extractor.py, so the browser reads documents exactly as the model
// was trained and scored:
//   1. Split the text like BERT's pre-tokenizer (whitespace, and every punctuation mark on its own), then WordPiece
//      each word. transformers.js does not return character offsets, so each word piece's offsets are worked out
//      here; tests/tagger.test.mjs checks the pieces equal the Python tokenizer's.
//   2. Windows of at most 510 pieces (+ [CLS] and [SEP]) overlapping by 128, like the tokenizer's stride.
//   3. Each piece keeps the prediction from the window where it is furthest from an edge.
//   4. Neighbouring pieces with the same field join into one span (never across a line break or a column gap), grown
//      to the whole number or word it touches; a field found twice keeps its most confident span.

export interface Piece {
  id: number;
  start: number;
  end: number;
}

export interface WordPiecer {
  /** Word pieces of one pre-split word, e.g. "2,450,000" never reaches here whole: "2" "," "450" ... */
  tokenize(word: string): string[];
  toId(token: string): number;
  unk: string;
}

export interface Span {
  label: string;
  start: number;
  end: number;
  confidence: number;
}

const ASCII_PUNCT = (c: number) => (c >= 33 && c <= 47) || (c >= 58 && c <= 64) || (c >= 91 && c <= 96) || (c >= 123 && c <= 126);
const UNICODE_PUNCT = /\p{P}/u;

function isPunct(ch: string): boolean {
  return ASCII_PUNCT(ch.charCodeAt(0)) || UNICODE_PUNCT.test(ch);
}

/** BERT pre-tokenizer: words between whitespace, with each punctuation character split off as its own word. */
export function preSplit(text: string): { word: string; start: number }[] {
  const out: { word: string; start: number }[] = [];
  let cur = '';
  let curStart = 0;
  const flush = () => {
    if (cur) out.push({ word: cur, start: curStart });
    cur = '';
  };
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    const code = ch.charCodeAt(0);
    if (/\s/.test(ch) || code === 0 || code === 0xfffd || (code < 32 && ch !== '\t' && ch !== '\n' && ch !== '\r')) {
      flush();
    } else if (isPunct(ch)) {
      flush();
      out.push({ word: ch, start: i });
    } else {
      if (!cur) curStart = i;
      cur += ch;
    }
  }
  flush();
  return out;
}

export function toPieces(text: string, wp: WordPiecer): Piece[] {
  const pieces: Piece[] = [];
  const cache = new Map<string, string[]>();
  for (const { word, start } of preSplit(text)) {
    let toks = cache.get(word);
    if (!toks) {
      toks = wp.tokenize(word);
      cache.set(word, toks);
    }
    let pos = start;
    for (const t of toks) {
      if (t === wp.unk) {
        pieces.push({ id: wp.toId(t), start, end: start + word.length });
        pos = start + word.length;
        continue;
      }
      const s = t.startsWith('##') ? t.slice(2) : t;
      pieces.push({ id: wp.toId(t), start: pos, end: Math.min(pos + s.length, start + word.length) });
      pos += s.length;
    }
  }
  return pieces;
}

export interface Window {
  /** piece indexes in this window (without [CLS] / [SEP]) */
  from: number;
  to: number;
}

export function windows(n: number, maxLen = 512, stride = 128): Window[] {
  const content = maxLen - 2;
  if (n <= content) return [{ from: 0, to: n }];
  const out: Window[] = [];
  const step = content - stride;
  for (let from = 0; ; from += step) {
    const to = Math.min(n, from + content);
    out.push({ from, to });
    if (to >= n) break;
  }
  return out;
}

/**
 * From per-window probabilities (rows = [CLS] + pieces + [SEP], columns = tags) to spans.
 * tags[0] is "O", the rest "B-FIELD" / "I-FIELD".
 */
export function decode(text: string, pieces: Piece[], wins: Window[], probs: Float32Array[][], tags: string[]): Span[] {
  const best: { edge: number; p: Float32Array }[] = new Array(pieces.length);
  wins.forEach((w, wi) => {
    const len = w.to - w.from + 2;
    for (let j = 1; j < len - 1; j++) {
      const k = w.from + j - 1;
      const edge = Math.min(j, len - 1 - j);
      if (!best[k] || edge > best[k].edge) best[k] = { edge, p: probs[wi][j] };
    }
  });
  const spans: { label: string; start: number; end: number; ps: number[] }[] = [];
  // the Python decoder works on unique (start, end) offsets in order; pieces are already in order
  for (let k = 0; k < pieces.length; k++) {
    const { p } = best[k];
    let arg = 0;
    for (let t = 1; t < p.length; t++) if (p[t] > p[arg]) arg = t;
    const tag = tags[arg];
    if (tag === 'O') continue;
    const [prefix, label] = [tag.slice(0, 1), tag.slice(2)];
    const last = spans[spans.length - 1];
    const gap = last ? text.slice(last.end, pieces[k].start) : '';
    if (last && last.label === label && (prefix === 'I' || gap.trim() === '') && !COLUMN_GAP.test(gap)) {
      last.end = pieces[k].end;
      last.ps.push(p[arg]);
    } else {
      spans.push({ label, start: pieces[k].start, end: pieces[k].end, ps: [p[arg]] });
    }
  }
  return spans.map((s) => {
    const [start, end] = whole(text, s.start, s.end);
    return { label: s.label, start, end, confidence: s.ps.reduce((a, b) => a + b, 0) / s.ps.length };
  });
}

const COLUMN_GAP = /\n|\t| {2,}/; // never join pieces across a line break or a column gap
const EDGE_PUNCT = ':;,.';
const CURRENCY = /^(rs\.?|pkr)/i;
const VALUE_CHAR = /[A-Za-z0-9,./-]/; // what a value can be made of (not "|", brackets or other OCR junk)
const NUMBER_CHAR = /[0-9,.]/;

/**
 * Grow a span to the whole number or word it starts and ends in ("3971" -> "713971", "dus Motor" -> "Indus Motor"),
 * then drop what isn't the value: "Rs." / "PKR" in front, "/-" behind, and ':' ';' ',' '.' at either end. A number
 * grows only through digits, ',' and '.'. Same as whole() in training/documents/train_extractor.py.
 */
export function whole(text: string, s: number, e: number): [number, number] {
  const piece = text.slice(s, e);
  const numeric = /\d/.test(piece) && !/[A-Za-z]/.test(piece);
  const ok = numeric ? NUMBER_CHAR : VALUE_CHAR;
  while (s > 0 && ok.test(text[s - 1])) s--;
  while (e < text.length && ok.test(text[e])) e++;
  const m = text.slice(s, e).match(CURRENCY);
  if (m && e - s > m[0].length && /[\d\-. ]/.test(text[s + m[0].length])) s += m[0].length;
  let changed = true;
  while (changed && e > s) {
    changed = false;
    if (text.slice(s, e).endsWith('/-')) {
      e -= 2;
      changed = true;
    }
    while (e > s && EDGE_PUNCT.includes(text[e - 1])) {
      e--;
      changed = true;
    }
  }
  while (s < e && (EDGE_PUNCT + '-').includes(text[s])) s++;
  return [s, e];
}

/** One value per field: the most confident span. */
export function bestPerField(text: string, spans: Span[]): Record<string, { value: string; confidence: number; start: number; end: number }> {
  const out: Record<string, { value: string; confidence: number; start: number; end: number }> = {};
  for (const s of spans) {
    if (!out[s.label] || s.confidence > out[s.label].confidence) {
      out[s.label] = { value: text.slice(s.start, s.end).trim(), confidence: s.confidence, start: s.start, end: s.end };
    }
  }
  return out;
}
