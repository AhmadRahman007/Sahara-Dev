// John Days' workspace, kept in the browser (IndexedDB), one per signed-in user.
//
// It holds the transactions read from the user's bank statements (never the files themselves),
// the other assets and liabilities, the chat with John Days, the last check, and — once the
// wealth statement balances and the user says so — the handover the filing board picks up.

import type { Statement } from "./transactions";

const DB_NAME = "saharaWealthDB";
const DB_VERSION = 1;
const STORE = "workspace";

export interface ItemRow {
  id: string;
  head: string;
  description: string;
  opening?: number;
  closing?: number;
  /** Sold during the year: what it was sold for. */
  soldFor?: number;
}

export interface ChatLine {
  role: "user" | "john";
  text: string;
  at: string;
}

/** What the filing board fills in from a balanced wealth statement (from the backend's check). */
export interface Handover {
  wealth: {
    assets: { head: string; description: string; opening: number; closing: number }[];
    liabilities: { head: string; description: string; opening: number; closing: number }[];
    expenses: Record<string, number>;
  };
  found: Record<string, number>;
  savedAt?: string;
}

export interface WealthWorkspace {
  userId: string;
  statements: Statement[];
  assets: ItemRow[];
  liabilities: ItemRow[];
  telecomTax?: number;
  electricityTax?: number;
  chat: ChatLine[];
  state: Record<string, unknown>;
  handover?: Handover | null;
  /** Set when the user pressed "Use in my return"; the board uses `handover` only then. */
  usedForReturn?: boolean;
  updatedAt?: string;
}

export function emptyWorkspace(userId: string): WealthWorkspace {
  return { userId, statements: [], assets: [], liabilities: [], chat: [], state: {}, handover: null };
}

function openDB(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(STORE)) req.result.createObjectStore(STORE, { keyPath: "userId" });
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function loadWorkspace(userId: string): Promise<WealthWorkspace> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const req = db.transaction(STORE, "readonly").objectStore(STORE).get(userId);
    req.onsuccess = () => resolve({ ...emptyWorkspace(userId), ...(req.result as Partial<WealthWorkspace> | undefined), userId });
    req.onerror = () => reject(req.error);
  });
}

export async function saveWorkspace(ws: WealthWorkspace): Promise<void> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const req = db
      .transaction(STORE, "readwrite")
      .objectStore(STORE)
      .put({ ...ws, updatedAt: new Date().toISOString() });
    req.onsuccess = () => resolve();
    req.onerror = () => reject(req.error);
  });
}

/** The handover for the filing board, if the user has balanced their statement and chosen to use it. */
export async function handoverFor(userId: string): Promise<Handover | null> {
  try {
    const ws = await loadWorkspace(userId);
    return ws.usedForReturn && ws.handover ? ws.handover : null;
  } catch {
    return null;
  }
}

/** Start over: forget the statements, everything entered, the chat and the handover to the return. */
export async function resetWorkspace(userId: string): Promise<WealthWorkspace> {
  const fresh = emptyWorkspace(userId);
  await saveWorkspace(fresh);
  return fresh;
}
