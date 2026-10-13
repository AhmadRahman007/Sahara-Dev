// Stores each user's intake (screening answers, typed details, figures read
// from uploaded documents) in the browser (IndexedDB), keyed by their Supabase
// user id so two accounts on one browser never share data.
//
// Original files are never stored — only the figures the user confirmed, the
// file name, and the extracted text (kept for the AI consultant later).

import type { Answers } from "./config";

const DB_NAME = "saharaIntakeDB";
const DB_VERSION = 1;
const STORE = "screening";

export type Row = Record<string, string>;

export interface ExtractedField {
  key: string;
  label: string;
  value: string;
  /** "high" = found next to its label; "low" = a guess the user must check. */
  confidence: "high" | "low";
  type: "amount" | "text";
}

export type ReadMethod = "pdf-text" | "ocr" | "spreadsheet" | "none";

export interface UploadEntry {
  id: string;
  fileName: string;
  method: ReadMethod;
  fields: ExtractedField[];
  warnings: string[];
  rawText: string;
  status: "review" | "confirmed";
  addedAt: string;
}

export interface IntakeRecord {
  userId: string;
  answers: Answers;
  /** Typed details, per checklist item id. Repeatable items have several rows. */
  values: Record<string, Row[]>;
  /** Uploaded documents, per checklist item id. */
  uploads: Record<string, UploadEntry[]>;
  startedAt?: string;
  updatedAt: string;
}

function emptyRecord(userId: string): IntakeRecord {
  return { userId, answers: {}, values: {}, uploads: {}, updatedAt: new Date().toISOString() };
}

function openDB(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: "userId" });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function loadIntake(userId: string): Promise<IntakeRecord> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const request = db.transaction(STORE, "readonly").objectStore(STORE).get(userId);
    request.onsuccess = () => {
      const saved = request.result as Partial<IntakeRecord> | undefined;
      // Older records only had answers; fill in the newer parts.
      resolve({ ...emptyRecord(userId), ...saved, userId });
    };
    request.onerror = () => reject(request.error);
  });
}

export async function saveIntake(record: IntakeRecord): Promise<void> {
  const db = await openDB();
  const toSave: IntakeRecord = { ...record, updatedAt: new Date().toISOString() };
  return new Promise((resolve, reject) => {
    const request = db.transaction(STORE, "readwrite").objectStore(STORE).put(toSave);
    request.onsuccess = () => resolve();
    request.onerror = () => reject(request.error);
  });
}

export async function loadAnswers(userId: string): Promise<Answers> {
  return (await loadIntake(userId)).answers;
}

/** Saves answers without touching the rest of the intake. */
export async function saveAnswers(userId: string, answers: Answers): Promise<void> {
  const record = await loadIntake(userId);
  await saveIntake({ ...record, answers });
}
