// FILE: frontend/lib/extract/fields.ts | M1b: ASK SAHARA'S READER SERVICE FOR THE FIELDS IN A DOCUMENT'S TEXT
// The field tagger (fine-tuned DistilBERT, full accuracy) runs on SAHARA's reader service (services/extract). Only the
// text this browser already extracted is sent, never the file; the service reads it, answers and keeps nothing.
// The service's reading is checked to equal the training code's exactly (services/extract/test_reader.py).

export interface TaggedField {
  value: string;
  confidence: number;
  start: number;
  end: number;
}

export interface Span {
  label: string;
  start: number;
  end: number;
  confidence: number;
}

const READER_URL = process.env.NEXT_PUBLIC_READER_URL || 'http://localhost:8001';

/** Every field the tagger finds in the text: {GROSS: {value: "2,450,000", confidence: 0.98, start, end}, ...}. */
export async function tagFields(text: string, onProgress?: (m: string) => void): Promise<{ fields: Record<string, TaggedField>; spans: Span[] }> {
  onProgress?.('Reading the figures…');
  let res: Response;
  try {
    res = await fetch(`${READER_URL}/fields`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
  } catch {
    throw new Error("SAHARA's document reader can't be reached right now.");
  }
  if (!res.ok) throw new Error(res.status === 422 ? 'This document is too long to read in one go.' : "SAHARA's document reader couldn't read this document.");
  const out = (await res.json()) as { fields: Record<string, TaggedField>; spans: Span[] };
  return { fields: out.fields, spans: out.spans };
}
