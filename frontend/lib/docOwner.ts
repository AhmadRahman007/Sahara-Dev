// FILE: frontend/lib/docOwner.ts | IS THIS UPLOADED DOCUMENT THE SIGNED-IN USER'S?
// Every upload (Sahara's board, Nisaab's statements, the intake page) is checked here before anything is read
// into the account. A return may only use the filer's own documents.
//
//   1. A CNIC on the document decides. Exactly yours: accepted. A different CNIC: refused. Read from a photo and one
//      digit off yours: the user is asked to confirm (an identity check never accepts a near-match silently).
//   2. No CNIC: the holder's name next to a label ("Employee Name", "Account Title", "certify that Mr. ...").
//      A different name: refused. Your name: the user is asked to confirm (a name alone is weaker evidence).
//   3. Neither found: the user is asked to confirm, since many genuine documents (bills) print neither.
//
// The owner's details come from the `profiles` row (falling back to the sign-up details), not from anything the
// page can change.

import { supabase } from '@/lib/supabaseClient';
import { cnicNumbersOnCard, formatCnic, typedCnicDigits } from '@/lib/cnicCheck';

export interface Owner {
  cnic: string | null; // 13 digits
  names: string[]; // full name on CNIC, first name, last name
}

export type OwnerCheck =
  | { status: 'yours' }
  | { status: 'confirm'; question: string }
  | { status: 'not-yours'; reason: string };

export class NotYourDocumentError extends Error {
  constructor(reason: string) {
    super(reason);
    this.name = 'NotYourDocumentError';
  }
}

/** The signed-in user's CNIC and names. */
export async function getOwner(): Promise<Owner | null> {
  const { data } = await supabase.auth.getUser();
  const user = data.user;
  if (!user) return null;
  const { data: p } = await supabase
    .from('profiles')
    .select('cnic_number, full_name_on_cnic, first_name, last_name')
    .eq('id', user.id)
    .maybeSingle();
  const m = user.user_metadata ?? {};
  const src = p ?? m;
  return {
    cnic: typedCnicDigits(String(src.cnic_number ?? '')),
    names: [src.full_name_on_cnic, src.first_name, src.last_name].filter((s): s is string => typeof s === 'string' && !!s.trim()),
  };
}

// ───────────────────────── CNICs on the document ─────────────────────────

const CNIC_LABEL = /\b(?:c\.?\s?n\.?\s?i\.?\s?c|n\.?\s?i\.?\s?c|identity\s+card)\b/i;

/** CNICs printed on the document: the dashed form anywhere, a bare 13-digit number only next to a CNIC label. */
export function cnicsOnDocument(text: string): string[] {
  const found = new Set<string>();
  const dashed = cnicNumbersOnCard(text.replace(/(?<![0-9])[0-9]{13}(?![0-9])/g, ' ')); // dashed form only
  dashed.forEach((d) => found.add(d));
  for (const line of text.split(/\r?\n/)) {
    if (!CNIC_LABEL.test(line)) continue;
    for (const m of line.match(/(?<![0-9])[0-9]{13}(?![0-9])/g) ?? []) found.add(m);
  }
  return [...found];
}

function hamming(a: string, b: string): number {
  if (a.length !== b.length) return Infinity;
  let n = 0;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) n++;
  return n;
}

export function maskCnic(digits: string): string {
  const f = formatCnic(digits);
  return `${f.slice(0, 5)}-*******-${f.slice(-1)}`;
}

// ───────────────────────── Holder's name on the document ─────────────────────────

const HONORIFICS = new Set(['MR', 'MRS', 'MS', 'MISS', 'DR', 'ENGR', 'PROF', 'SYED', 'SYEDA', 'HAFIZ', 'MUHAMMAD', 'MOHAMMAD',
  'MUHAMMED', 'MOHAMMED', 'MOHD', 'MUHAMMAD', 'BIN', 'BINT', 'BINTE', 'SO', 'DO', 'WO']);

const NAME_LABEL = new RegExp(
  String.raw`(?:employee(?:'s)?\s*name|name\s*of\s*(?:the\s*)?(?:employee|account\s*holder|taxpayer|depositor|customer)|` +
  String.raw`account\s*title|title\s*of\s*(?:the\s*)?account|account\s*holder(?:'s)?\s*name|customer\s*name|taxpayer\s*name)` +
  String.raw`\s*[:\-–]?\s*([A-Za-z][A-Za-z .'\-]{2,60})`,
  'i'
);
const PROSE = [
  /certif(?:y|ied)\s+that\s+(?:(?:mr|mrs|ms|miss|dr)\.?\s+)?([A-Z][A-Za-z.'\-]+(?:\s+[A-Z][A-Za-z.'\-]+){0,4})/,
  /\b(?:paid\s+to|deducted\s+from|in\s+favou?r\s+of)\s+(?:(?:mr|mrs|ms|miss|dr)\.?\s+)?([A-Z][A-Za-z.'\-]+(?:\s+[A-Z][A-Za-z.'\-]+){0,4})/,
];
const STOP_AFTER_NAME = /\s{2,}|,|\b(?:cnic|nic|ntn|designation|employee\s*no|account|a\/c|s\/o|d\/o|w\/o|son|daughter|wife)\b/i;

/** The name of whoever the document belongs to, if a label or a certificate sentence names them. */
export function holderNameOnDocument(text: string): string | null {
  for (const line of text.split(/\r?\n/)) {
    const m = line.match(NAME_LABEL);
    if (m) return m[1].split(STOP_AFTER_NAME)[0].trim() || null;
  }
  for (const re of PROSE) {
    const m = text.match(re);
    if (m) return m[1].split(STOP_AFTER_NAME)[0].trim() || null;
  }
  return null;
}

function tokens(name: string): string[] {
  return name.toUpperCase().split(/[^A-Z]+/).filter((w) => w.length > 1 && !HONORIFICS.has(w));
}

function closeWord(a: string, b: string): boolean {
  if (a === b) return true;
  if (Math.min(a.length, b.length) < 5 || Math.abs(a.length - b.length) > 1) return false;
  // one OCR slip in a longer word
  let i = 0, j = 0, edits = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { i++; j++; continue; }
    if (++edits > 1) return false;
    if (a.length > b.length) i++; else if (b.length > a.length) j++; else { i++; j++; }
  }
  return edits + (a.length - i) + (b.length - j) <= 1;
}

/** True if the name on the document is the account holder's (same words, OCR slips and titles allowed). */
export function sameName(onDocument: string, ownerNames: string[]): boolean {
  const doc = tokens(onDocument);
  const mine = ownerNames.flatMap(tokens);
  if (!doc.length || !mine.length) return false;
  const hits = doc.filter((w) => mine.some((m) => closeWord(w, m))).length;
  return hits >= Math.min(2, doc.length);
}

// ───────────────────────── The check ─────────────────────────

export function checkDocumentOwner(text: string, owner: Owner, method?: string): OwnerCheck {
  const cnics = cnicsOnDocument(text);
  if (cnics.length && owner.cnic) {
    if (cnics.includes(owner.cnic)) return { status: 'yours' };
    const near = method === 'ocr' ? cnics.find((c) => hamming(c, owner.cnic!) === 1) : undefined;
    if (near) {
      return { status: 'confirm', question: `The CNIC on this photo reads ${formatCnic(near)}, one digit different from yours. That is probably a misread. Is this your own document?` };
    }
    return {
      status: 'not-yours',
      reason: `This document belongs to CNIC ${cnics.map(maskCnic).join(', ')}, not the CNIC on your account. Only your own documents can be added to your account.`,
    };
  }
  const name = holderNameOnDocument(text);
  if (name && owner.names.length) {
    if (sameName(name, owner.names)) {
      return { status: 'confirm', question: `This document is in the name of "${name}" but shows no CNIC. Is it your own document?` };
    }
    return {
      status: 'not-yours',
      reason: `This document is in the name of "${name}", not the name on your account. Only your own documents can be added to your account.`,
    };
  }
  return {
    status: 'confirm',
    question: "This document shows no name or CNIC we can check (bills often don't). Is it in your own name?",
  };
}

/**
 * For the upload paths. Throws NotYourDocumentError if the document is someone else's, or if it needs the user's
 * confirmation and they don't give it. Returns a note to show when the user confirmed it themselves.
 */
export async function assertOwnDocument(text: string, method: string | undefined,
  confirm: (question: string) => Promise<boolean>): Promise<string | undefined> {
  const owner = await getOwner();
  if (!owner) throw new NotYourDocumentError('You are signed out. Sign in again to upload documents.');
  const check = checkDocumentOwner(text, owner, method);
  if (check.status === 'not-yours') throw new NotYourDocumentError(check.reason);
  if (check.status === 'confirm') {
    if (!(await confirm(check.question))) throw new NotYourDocumentError('Not added: only your own documents can be used for your return.');
    return 'You confirmed this is your own document.';
  }
  return undefined;
}

// ───────────────────────── The same check from the reader's fields ─────────────────────────

/**
 * Same rules as checkDocumentOwner, for the Modal reader, which returns who the document is for as fields
 * (HOLDER, HOLDER_CNIC) instead of the document's text. Bills often name nobody, so that case asks the user.
 */
export function checkOwnerFields(holder: string | undefined, holderCnic: string | undefined, owner: Owner): OwnerCheck {
  const digits = (holderCnic ?? '').replace(/\D/g, '');
  if (digits.length === 13 && owner.cnic) {
    if (digits === owner.cnic) return { status: 'yours' };
    if (hamming(digits, owner.cnic) === 1) {
      return { status: 'confirm', question: `The CNIC on this document reads ${formatCnic(digits)}, one digit different from yours. That is probably a misread. Is this your own document?` };
    }
    return { status: 'not-yours', reason: `This document belongs to CNIC ${maskCnic(digits)}, not the CNIC on your account. Only your own documents can be added to your account.` };
  }
  const name = holder?.trim();
  if (name && owner.names.length) {
    if (sameName(name, owner.names)) {
      return { status: 'confirm', question: `This document is in the name of "${name}" but shows no CNIC. Is it your own document?` };
    }
    return { status: 'not-yours', reason: `This document is in the name of "${name}", not the name on your account. Only your own documents can be added to your account.` };
  }
  return { status: 'confirm', question: "This document shows no name or CNIC we can check (bills often don't). Is it in your own name?" };
}
