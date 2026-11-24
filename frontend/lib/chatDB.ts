import type {
  BoardRequest,
  Calculation,
  Citation,
  ConversationState,
  LawResult,
  PendingQuestion,
  Route,
} from "@/lib/agent/types";

const CHAT_DB_NAME = "saharaChatDB";
const CHAT_DB_VERSION = 1;
const CONVERSATIONS_STORE = "conversations";
const MESSAGES_STORE = "messages";

function openChatDB(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(CHAT_DB_NAME, CHAT_DB_VERSION);

    request.onupgradeneeded = (event) => {
      const db = (event.target as IDBOpenDBRequest).result;
      
      // Conversations store
      if (!db.objectStoreNames.contains(CONVERSATIONS_STORE)) {
        const convStore = db.createObjectStore(CONVERSATIONS_STORE, { 
          keyPath: "id", 
          autoIncrement: true 
        });
        convStore.createIndex("createdAt", "createdAt", { unique: false });
      }

      // Messages store
      if (!db.objectStoreNames.contains(MESSAGES_STORE)) {
        const msgStore = db.createObjectStore(MESSAGES_STORE, { 
          keyPath: "id", 
          autoIncrement: true 
        });
        msgStore.createIndex("conversationId", "conversationId", { unique: false });
        msgStore.createIndex("timestamp", "timestamp", { unique: false });
      }
    };

    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export interface Conversation {
  id?: number;
  /** The signed-in user who owns this filing: two accounts on one browser never see each other's filings. */
  userId?: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  /** The backend's conversation state, sent back with the next message. */
  state?: ConversationState;
  /** The board being filled in (tax-Calculations form shape); stays in the browser until Check. */
  board?: Record<string, unknown>;
}

export interface Message {
  id?: number;
  conversationId: number;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  embedding?: number[]; // Vector embedding for semantic search
  // Extra detail on assistant replies from the backend.
  route?: Route;
  question?: PendingQuestion | null;
  citations?: Citation[];
  calculations?: Calculation[];
  warnings?: string[];
  law?: LawResult | null;
  board?: BoardRequest | null;
  result?: Record<string, unknown> | null;
  /** A general tax-law question the filing chat sent to Vakil. */
  vakil?: { question: string } | null;
  isError?: boolean;
}

// Create new conversation
export async function createConversation(title: string, userId: string): Promise<number> {
  const db = await openChatDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(CONVERSATIONS_STORE, "readwrite");
    const store = tx.objectStore(CONVERSATIONS_STORE);
    const now = new Date().toISOString();
    
    const request = store.add({
      userId,
      title,
      createdAt: now,
      updatedAt: now,
    });
    
    request.onsuccess = () => resolve(request.result as number);
    request.onerror = () => reject(request.error);
  });
}

// Save message
export async function saveMessage(msg: Omit<Message, "id">, userId: string): Promise<number> {
  const db = await openChatDB();
  if (!(await owns(db, msg.conversationId, userId))) throw new Error("This filing belongs to another account.");
  return new Promise((resolve, reject) => {
    const tx = db.transaction(MESSAGES_STORE, "readwrite");
    const store = tx.objectStore(MESSAGES_STORE);
    const request = store.add(msg);
    
    request.onsuccess = () => resolve(request.result as number);
    request.onerror = () => reject(request.error);
  });
}

// Get this user's conversations, newest first. Filings saved before conversations had an owner belong to nobody
// and are never shown (they used to be handed to whichever account opened the chat first).
export async function getAllConversations(userId: string): Promise<Conversation[]> {
  const db = await openChatDB();
  return new Promise((resolve, reject) => {
    const request = db.transaction(CONVERSATIONS_STORE, "readonly").objectStore(CONVERSATIONS_STORE).getAll();
    request.onsuccess = () => resolve((request.result as Conversation[]).filter((c) => !!userId && c.userId === userId).reverse());
    request.onerror = () => reject(request.error);
  });
}

/** True if the conversation exists and belongs to this user. Every read or change of a filing goes through this. */
async function owns(db: IDBDatabase, id: number, userId: string): Promise<boolean> {
  return new Promise((resolve, reject) => {
    const request = db.transaction(CONVERSATIONS_STORE, "readonly").objectStore(CONVERSATIONS_STORE).get(id);
    request.onsuccess = () => resolve(!!userId && (request.result as Conversation | undefined)?.userId === userId);
    request.onerror = () => reject(request.error);
  });
}

// Get messages for a conversation
export async function getMessages(conversationId: number, userId: string): Promise<Message[]> {
  const db = await openChatDB();
  if (!(await owns(db, conversationId, userId))) return [];
  return new Promise((resolve, reject) => {
    const tx = db.transaction(MESSAGES_STORE, "readonly");
    const store = tx.objectStore(MESSAGES_STORE);
    const index = store.index("conversationId");
    const request = index.getAll(conversationId);
    
    request.onsuccess = () => resolve(request.result as Message[]);
    request.onerror = () => reject(request.error);
  });
}

// Update conversation title
export async function updateConversationTitle(id: number, title: string, userId: string): Promise<void> {
  const db = await openChatDB();
  if (!(await owns(db, id, userId))) return;
  return new Promise((resolve, reject) => {
    const tx = db.transaction(CONVERSATIONS_STORE, "readwrite");
    const store = tx.objectStore(CONVERSATIONS_STORE);
    const getRequest = store.get(id);
    
    getRequest.onsuccess = () => {
      const conv = getRequest.result;
      if (conv) {
        conv.title = title;
        conv.updatedAt = new Date().toISOString();
        const updateRequest = store.put(conv);
        updateRequest.onsuccess = () => resolve();
        updateRequest.onerror = () => reject(updateRequest.error);
      } else {
        resolve();
      }
    };
    getRequest.onerror = () => reject(getRequest.error);
  });
}

// Save the backend's conversation state
export async function updateConversationState(id: number, state: ConversationState, userId: string): Promise<void> {
  const db = await openChatDB();
  if (!(await owns(db, id, userId))) return;
  return new Promise((resolve, reject) => {
    const tx = db.transaction(CONVERSATIONS_STORE, "readwrite");
    const store = tx.objectStore(CONVERSATIONS_STORE);
    const getRequest = store.get(id);

    getRequest.onsuccess = () => {
      const conv = getRequest.result;
      if (!conv) return resolve();
      conv.state = state;
      conv.updatedAt = new Date().toISOString();
      const updateRequest = store.put(conv);
      updateRequest.onsuccess = () => resolve();
      updateRequest.onerror = () => reject(updateRequest.error);
    };
    getRequest.onerror = () => reject(getRequest.error);
  });
}

// Save the board draft
export async function updateConversationBoard(id: number, board: Record<string, unknown>, userId: string): Promise<void> {
  const db = await openChatDB();
  if (!(await owns(db, id, userId))) return;
  return new Promise((resolve, reject) => {
    const tx = db.transaction(CONVERSATIONS_STORE, "readwrite");
    const store = tx.objectStore(CONVERSATIONS_STORE);
    const getRequest = store.get(id);

    getRequest.onsuccess = () => {
      const conv = getRequest.result;
      if (!conv) return resolve();
      conv.board = board;
      conv.updatedAt = new Date().toISOString();
      const updateRequest = store.put(conv);
      updateRequest.onsuccess = () => resolve();
      updateRequest.onerror = () => reject(updateRequest.error);
    };
    getRequest.onerror = () => reject(getRequest.error);
  });
}

// Delete conversation and its messages
export async function deleteConversation(id: number, userId: string): Promise<void> {
  const db = await openChatDB();
  if (!(await owns(db, id, userId))) return;
  return new Promise((resolve, reject) => {
    const tx = db.transaction([CONVERSATIONS_STORE, MESSAGES_STORE], "readwrite");
    
    // Delete conversation
    const convStore = tx.objectStore(CONVERSATIONS_STORE);
    convStore.delete(id);
    
    // Delete all messages in this conversation
    const msgStore = tx.objectStore(MESSAGES_STORE);
    const index = msgStore.index("conversationId");
    const range = IDBKeyRange.only(id);
    const request = index.openCursor(range);
    
    request.onsuccess = (event) => {
      const cursor = (event.target as IDBRequest).result;
      if (cursor) {
        cursor.delete();
        cursor.continue();
      }
    };
    
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}