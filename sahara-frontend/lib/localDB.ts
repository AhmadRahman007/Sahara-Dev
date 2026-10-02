const DB_NAME = "saharaDB";
const DB_VERSION = 1;
const STORE_NAME = "documents";

// Open (or create) the local database
function openDB(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);

    // Runs once when DB is first created or version changes
    request.onupgradeneeded = (event) => {
      const db = (event.target as IDBOpenDBRequest).result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        // autoIncrement means IndexedDB assigns an ID automatically
        db.createObjectStore(STORE_NAME, { keyPath: "id", autoIncrement: true });
      }
    };

    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

/** Which of the three FE-1 formats a document was uploaded as. */
export type SourceFormat = "image" | "pdf" | "spreadsheet";

// Shape of a saved document record
export interface SavedDocument {
  id?: number;              // assigned by IndexedDB automatically
  fileName: string;
  savedAt: string;          // ISO date string
  sourceFormat: SourceFormat;
  employeeName: string;
  employeeId: string;
  salary: string;
  month: string;
  // Full extracted text (OCR output, or flattened spreadsheet rows).
  rawText: string;
  // Vector embedding of rawText. Always null until Module 2 (AI Tax Advisor)
  // calls the Ollama server's nomic-embed-text model on this text — see
  // generateEmbeddingStub() in upload/page.tsx. Kept in the schema now so
  // Module 2 can backfill embeddings for every already-uploaded document
  // without re-running OCR.
  embedding: number[] | null;
}

// Save a document record
export async function saveDocument(doc: Omit<SavedDocument, "id">): Promise<number> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    const store = tx.objectStore(STORE_NAME);
    const request = store.add(doc);
    request.onsuccess = () => resolve(request.result as number);
    request.onerror = () => reject(request.error);
  });
}

// Load all saved documents (newest first)
export async function getAllDocuments(): Promise<SavedDocument[]> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const store = tx.objectStore(STORE_NAME);
    const request = store.getAll();
    request.onsuccess = () => {
      const results = request.result as SavedDocument[];
      resolve(results.reverse()); // newest first
    };
    request.onerror = () => reject(request.error);
  });
}

// Load a single document by its ID (added for Module 8 — Tax History detail view)
export async function getDocumentById(id: number): Promise<SavedDocument | undefined> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const store = tx.objectStore(STORE_NAME);
    const request = store.get(id);
    request.onsuccess = () => resolve(request.result as SavedDocument | undefined);
    request.onerror = () => reject(request.error);
  });
}

// Delete a document by its ID
export async function deleteDocument(id: number): Promise<void> {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    const store = tx.objectStore(STORE_NAME);
    const request = store.delete(id);
    request.onsuccess = () => resolve();
    request.onerror = () => reject(request.error);
  });
}