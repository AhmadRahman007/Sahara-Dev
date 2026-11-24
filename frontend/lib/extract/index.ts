// FILE: frontend/lib/extract/index.ts | READ AN UPLOADED DOCUMENT
//
//   file ─► text          PDF text layer, or OCR for photos and scans, in the browser (readText.ts)
//        ─► whose is it?  refused if it's someone else's, in the browser (lib/docOwner.ts)
//        ─► what is it?   M1a document type, in the browser (docType.ts)
//        ─► the fields    M1b field tagger on SAHARA's reader service: only the text is sent, nothing is kept
//                         (fields.ts, services/extract), named for that kind of document (schema.ts)
//        ─► checks        figures that don't make sense are flagged, never changed (checks.ts)
//
// The file itself never leaves the browser.
//
// The user confirms every figure on the board. Anything read by OCR, or tagged with low confidence, is marked for a
// closer look.

import { assertOwnDocument } from '@/lib/docOwner';
import { checkFields, type Check } from './checks';
import { classify, loadDocTypeModel } from './docType';
import { tagFields } from './fields';
import { readDocumentText, type ReadMethod } from './readText';
import { DOC_NAMES, FIELDS, type DocType } from './schema';

export interface ReadField {
  key: string; // the tagger's label, e.g. GROSS
  label: string; // what it is on this document, e.g. "Gross salary"
  value: string;
  confidence: number;
  /** the line of the document the value was read from, so the user can see the evidence */
  evidence: string;
  start: number;
  end: number;
  /** read by OCR or below 0.80 confidence: the user should compare it with the paper */
  check: boolean;
}

export interface ReadDocument {
  fileName: string;
  method: ReadMethod;
  type: DocType;
  typeName: string;
  typeConfidence: number;
  /** true when the document type is a guess (below 0.60) and the user should pick it */
  typeUnsure: boolean;
  fields: ReadField[];
  /** fields this kind of document should have that weren't found, for the user to type in */
  missing: string[];
  checks: Check[];
  warnings: string[];
  text: string;
}

const CONFIDENT = 0.8;
const TYPE_SURE = 0.6;

/** The line holding a value (trimmed to 160 characters around it). */
export function lineAround(text: string, start: number, end: number): string {
  const a = text.lastIndexOf('\n', start - 1) + 1;
  const b = text.indexOf('\n', end);
  const line = text.slice(a, b < 0 ? undefined : b).replace(/\s+/g, ' ').trim();
  if (line.length <= 160) return line;
  const at = Math.max(0, text.slice(a, start).replace(/\s+/g, ' ').length - 70);
  return `…${line.slice(at, at + 160)}…`;
}

/** Fields for an already-read text (also used when the user corrects the document type). */
export async function fieldsFor(text: string, type: DocType, method: ReadMethod, onProgress?: (m: string) => void) {
  const wanted = FIELDS[type] ?? {};
  if (!Object.keys(wanted).length) return { fields: [] as ReadField[], missing: [] as string[], checks: [] as Check[], warnings: [] as string[] };
  let tagged: Awaited<ReturnType<typeof tagFields>>['fields'];
  try {
    tagged = (await tagFields(text, onProgress)).fields;
  } catch (e) {
    console.error('Field reader unavailable:', e);
    return {
      fields: [] as ReadField[], missing: Object.values(wanted) as string[], checks: [] as Check[],
      warnings: [`${e instanceof Error ? e.message : "The document reader isn't available."} Type the figures in from the document.`],
    };
  }
  const fields: ReadField[] = [];
  for (const [key, label] of Object.entries(wanted)) {
    const t = tagged[key];
    if (!t || !label) continue;
    fields.push({ key, label, value: t.value, confidence: t.confidence, evidence: lineAround(text, t.start, t.end),
      start: t.start, end: t.end, check: method === 'ocr' || t.confidence < CONFIDENT });
  }
  const missing = Object.entries(wanted).filter(([k]) => !tagged[k]).map(([, label]) => label as string);
  const checks = checkFields(type, Object.fromEntries(fields.map((f) => [f.key, f.value])));
  return { fields, missing, checks, warnings: [] as string[] };
}

export interface ReadOptions {
  onProgress?: (m: string) => void;
  /** asked when ownership can't be proven from the document (no CNIC, a near-match read by OCR, name only) */
  confirmOwner: (question: string) => Promise<boolean>;
}

export async function readDocument(file: File, { onProgress, confirmOwner }: ReadOptions): Promise<ReadDocument> {
  const { text, method } = await readDocumentText(file, onProgress);
  if (text.replace(/\s/g, '').length < 20) {
    throw new Error("We couldn't read any text in this file. Try a clearer photo, or the PDF from your bank or employer.");
  }
  const warnings: string[] = [];
  const ownerWarning = await assertOwnDocument(text, method, confirmOwner); // throws for someone else's document
  if (ownerWarning) warnings.push(ownerWarning);

  onProgress?.('Working out what this document is…');
  const kind = classify(await loadDocTypeModel(), text);
  const typeUnsure = kind.confidence < TYPE_SURE;
  if (typeUnsure) warnings.push(`This looks most like a ${DOC_NAMES[kind.type].toLowerCase()}, but we're not sure. Pick the right kind if it's wrong.`);
  if (kind.type === 'other') warnings.push("This doesn't look like a document your tax return needs.");

  const { fields, missing, checks, warnings: more } = await fieldsFor(text, kind.type, method, onProgress);
  warnings.push(...more);
  return {
    fileName: file.name, method, type: kind.type, typeName: DOC_NAMES[kind.type], typeConfidence: kind.confidence, typeUnsure,
    fields, missing, checks, warnings, text,
  };
}

export { DOC_NAMES, DOC_TYPES, FIELDS } from './schema';
export type { DocType } from './schema';
