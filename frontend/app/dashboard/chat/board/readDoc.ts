// Reading a document on the board, entirely in the browser.
//
// The file is read here (PDF text, OCR or spreadsheet), its figures are picked out, and only those
// figures go onto the board — tagged with the document they came from. The file itself and its
// text never leave the device. Name, CNIC, account numbers and NTN are not put on the board.

import { readDocumentText } from "@/lib/intake/extract/readText";
import { assertOwnDocument } from "@/lib/docOwner";
import { parseDocument } from "@/lib/intake/extract/parsers";
import { fromDocument, parseAmount } from "./draft";
import type { Obj, Reader } from "./spec";

export const READER_NAMES: Record<Reader, string> = {
  "salary-certificate": "Salary certificate",
  "bank-statement": "Bank statement",
  "bank-tax-certificate": "Bank tax certificate",
};

export interface Reading {
  /** Values to put on the board, keyed by the form field they fill. */
  values: Obj;
  /** Text values (labels) the reader found. */
  label?: string;
  warnings: string[];
  /** Form fields the reader could not find, for the user to type in. */
  notFound: string[];
}

const FIELD_MAP: Record<Reader, Record<string, [string, string]>> = {
  // reader field -> [form field, label shown in the source quote]
  "salary-certificate": {
    grossSalary: ["gross_salary", "Gross salary"],
    basicSalary: ["basic_salary", "Basic salary"],
    medicalAllowance: ["medical_allowance", "Medical allowance"],
    taxDeducted: ["tax_deducted", "Tax deducted"],
  },
  "bank-statement": {
    openingBalance: ["opening", "Opening balance"],
    closingBalance: ["closing", "Closing balance"],
  },
  "bank-tax-certificate": {
    profit: ["amount", "Profit paid"],
    taxOnProfit: ["tax_deducted", "Tax deducted on profit"],
    zakat: ["zakat_deducted", "Zakat deducted"],
  },
};

const LABEL_FIELD: Record<Reader, string> = {
  "salary-certificate": "employerName",
  "bank-statement": "bankName",
  "bank-tax-certificate": "bankName",
};

export async function readDoc(file: File, reader: Reader, onProgress?: (m: string) => void): Promise<Reading> {
  const { text, method } = await readDocumentText(file, onProgress);
  if (!text.trim()) {
    return { values: {}, warnings: ["No text could be read from this file. Try a clearer photo or the PDF download."], notFound: [] };
  }
  // Refuses someone else's document (throws); otherwise maybe a warning to show.
  const ownerWarning = await assertOwnDocument(text, method);
  const parsed = parseDocument(reader, text);
  if (ownerWarning) parsed.warnings = [ownerWarning, ...parsed.warnings];
  const doc = READER_NAMES[reader];
  const values: Obj = {};
  const notFound: string[] = [];
  let label: string | undefined;
  for (const f of parsed.fields) {
    if (f.key === LABEL_FIELD[reader] && f.value) label = f.value;
    const target = FIELD_MAP[reader][f.key];
    if (!target) continue;
    const n = parseAmount(f.value);
    if (n === undefined) notFound.push(target[1]);
    else values[target[0]] = fromDocument(n, label ? `${doc} - ${label}` : doc, target[1]);
  }
  // Re-tag with the final document name (the label may be found after the first amounts).
  if (label) {
    for (const [k, v] of Object.entries(values)) {
      const o = v as { value: number; source: { quote: string } };
      values[k] = { ...o, source: { kind: "document", document: `${doc} - ${label}`, quote: o.source.quote } };
    }
  }
  return { values, label, warnings: parsed.warnings, notFound };
}
