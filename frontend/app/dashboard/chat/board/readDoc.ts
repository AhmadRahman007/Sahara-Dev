// Reading a document on the board with SAHARA's own reader (the Qwen model behind /api/reader).
//
// The board slot already knows what the document is, so the reader is told its type and reads only that type's
// figures. Each figure goes onto the board tagged with the document and the label it was read next to. The file is
// sent for this one reading and never stored. Name and CNIC are used only for the ownership check, never put on the
// board.

import { checkOwnerFields, getOwner } from "@/lib/docOwner";
import { readWithReader } from "@/lib/sahara/readDoc";
import { fromDocument, parseAmount } from "./draft";
import type { Obj, Reader } from "./spec";

export const READER_NAMES: Record<Reader, string> = {
  "salary-certificate": "Salary certificate",
  "bank-statement": "Bank statement",
  "bank-tax-certificate": "Bank tax certificate",
  "electricity-bill": "Electricity bill",
  "token-tax-receipt": "Token tax receipt",
  "telecom-certificate": "Mobile / internet tax certificate",
};

/** The reader's document type for each board reader. */
const DOC_TYPE: Record<Reader, string> = {
  "salary-certificate": "salary_certificate",
  "bank-statement": "bank_statement",
  "bank-tax-certificate": "bank_tax_certificate",
  "electricity-bill": "electricity_bill",
  "token-tax-receipt": "token_tax_receipt",
  "telecom-certificate": "wht_certificate",
};

/** reader label -> [form field, name shown in the source quote, text field?] */
const FIELD_MAP: Record<Reader, Record<string, [string, string, boolean?]>> = {
  "salary-certificate": {
    GROSS: ["gross_salary", "Gross salary"],
    BASIC: ["basic_salary", "Basic salary"],
    MEDICAL: ["medical_allowance", "Medical allowance"],
    TAX: ["tax_deducted", "Tax deducted"],
  },
  "bank-statement": {
    OPENING: ["opening", "Opening balance"],
    CLOSING: ["closing", "Closing balance"],
  },
  "bank-tax-certificate": {
    PROFIT: ["amount", "Profit paid"],
    TAX: ["tax_deducted", "Tax deducted on profit"],
    ZAKAT: ["zakat_deducted", "Zakat deducted"],
  },
  "electricity-bill": {
    PERIOD: ["month", "Bill month", true],
    AMOUNT: ["bill", "Amount payable"],
    TAX: ["tax", "Income tax"],
  },
  "token-tax-receipt": {
    TAX: ["token_tax_234", "Income tax u/s 234"],
  },
  "telecom-certificate": {
    TAX: ["telecom_tax_paid", "Advance tax collected (s.236)"],
  },
};

export interface Reading {
  /** Values to put on the board, keyed by the form field they fill. */
  values: Obj;
  /** Who issued it (employer, bank), used as the item's label. */
  label?: string;
  warnings: string[];
  /** Form fields the reader could not find, for the user to type in. */
  notFound: string[];
}

/** What the reader saw, before the ownership question (if any) is answered. */
export interface Pending {
  reading: Reading;
  /** Ask the user this before using the reading ("Is this your document?"). */
  confirm?: string;
}

export async function readDoc(file: File, reader: Reader): Promise<Pending> {
  const result = await readWithReader(file, DOC_TYPE[reader]);
  const owner = await getOwner();
  if (!owner) throw new Error("You are signed out. Sign in again to add documents.");
  const check = checkOwnerFields(result.fields.HOLDER?.value, result.fields.HOLDER_CNIC?.value, owner);
  if (check.status === "not-yours") throw new Error(check.reason);

  const doc = READER_NAMES[reader];
  const label = result.fields.ISSUER?.value || undefined;
  const document = label ? `${doc} - ${label}` : doc;
  const values: Obj = {};
  const notFound: string[] = [];
  for (const [key, [target, name, isText]] of Object.entries(FIELD_MAP[reader])) {
    const f = result.fields[key];
    if (isText) {
      if (f?.value) values[target] = f.value;
      continue;
    }
    const n = f?.value ? parseAmount(f.value) : undefined;
    if (n === undefined) notFound.push(name);
    else values[target] = fromDocument(n, document, f?.printed_label || name);
  }
  const warnings: string[] = [];
  if (result.matches_expected === false) {
    warnings.push(`This doesn't look like a ${doc.toLowerCase()}${result.looks_like ? ` (it looks like a ${result.looks_like.replace(/_/g, " ")})` : ""}. Check the figures carefully.`);
  }
  return { reading: { values, label, warnings, notFound }, confirm: check.status === "confirm" ? check.question : undefined };
}
