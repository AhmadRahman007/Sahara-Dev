// FILE: frontend/lib/extract/fields.ts | M1b IN THE BROWSER: RUN THE FIELD TAGGER ON A DOCUMENT'S TEXT
// The model (DistilBERT fine-tuned by training/documents/train_extractor.py, exported to int8 ONNX) is served by
// the app from public/models/m1b/ and runs on the user's device with transformers.js: the document's text never
// leaves the browser. Loaded on first use (about 65 MB, cached by the browser afterwards).

import { bestPerField, decode, toPieces, windows, type Span, type WordPiecer } from './tagger';

type Loaded = {
  run: (ids: number[]) => Promise<Float32Array[]>; // one row of tag probabilities per input id
  wp: WordPiecer;
  cls: number;
  sep: number;
  tags: string[];
};

let loaded: Promise<Loaded> | null = null;

async function load(onProgress?: (m: string) => void): Promise<Loaded> {
  const { AutoModelForTokenClassification, AutoTokenizer, Tensor, env } = await import('@huggingface/transformers');
  env.allowRemoteModels = false;
  env.allowLocalModels = true;
  env.localModelPath = '/models/';
  onProgress?.('Loading the document reader…');
  const tok = await AutoTokenizer.from_pretrained('m1b');
  const model = await AutoModelForTokenClassification.from_pretrained('m1b', {
    dtype: 'q8',
    progress_callback: (p: { status?: string; progress?: number }) => {
      if (p.status === 'progress' && typeof p.progress === 'number') onProgress?.(`Loading the document reader… ${Math.round(p.progress)}%`);
    },
  });
  const config = (model as unknown as { config: { id2label: Record<string, string> } }).config;
  const tags = Object.keys(config.id2label).sort((a, b) => Number(a) - Number(b)).map((k) => config.id2label[k]);
  const run = async (ids: number[]) => {
    const shape = [1, ids.length];
    const out = await model({
      input_ids: new Tensor('int64', BigInt64Array.from(ids.map(BigInt)), shape),
      attention_mask: new Tensor('int64', BigInt64Array.from(ids.map(() => BigInt(1))), shape),
    });
    const logits = out.logits as { data: Float32Array; dims: number[] };
    const T = logits.dims[2];
    const rows: Float32Array[] = [];
    for (let j = 0; j < ids.length; j++) {
      const row = logits.data.slice(j * T, (j + 1) * T);
      let mx = -Infinity;
      for (const v of row) mx = Math.max(mx, v);
      let z = 0;
      for (let t = 0; t < T; t++) z += row[t] = Math.exp(row[t] - mx);
      for (let t = 0; t < T; t++) row[t] /= z;
      rows.push(row);
    }
    return rows;
  };
  const vocab = tok.get_vocab();
  const wp: WordPiecer = {
    tokenize: (w) => tok.tokenize(w),
    toId: (t) => vocab.get(t) ?? tok.unk_token_id,
    unk: tok.unk_token,
  };
  return { run, wp, cls: tok.convert_tokens_to_ids(tok.config?.cls_token ?? '[CLS]') as number, sep: tok.sep_token_id, tags };
}

export interface TaggedField {
  value: string;
  confidence: number;
  start: number;
  end: number;
}

/** Every field the tagger finds in the text: {GROSS: {value: "2,450,000", confidence: 0.98, ...}, ...}. */
export async function tagFields(text: string, onProgress?: (m: string) => void): Promise<{ fields: Record<string, TaggedField>; spans: Span[] }> {
  loaded ??= load(onProgress).catch((e) => {
    loaded = null;
    throw e;
  });
  const m = await loaded;
  const pieces = toPieces(text, m.wp);
  const wins = windows(pieces.length);
  const probs: Float32Array[][] = [];
  for (let i = 0; i < wins.length; i++) {
    if (wins.length > 1) onProgress?.(`Reading part ${i + 1} of ${wins.length}…`);
    const ids = [m.cls, ...pieces.slice(wins[i].from, wins[i].to).map((p) => p.id), m.sep];
    probs.push(await m.run(ids));
  }
  const spans = decode(text, pieces, wins, probs, m.tags);
  return { fields: bestPerField(text, spans), spans };
}
