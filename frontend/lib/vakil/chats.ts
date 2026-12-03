// FILE: frontend/lib/vakil/chats.ts | VAKIL'S CHAT HISTORY: SAVED IN THIS BROWSER, PER ACCOUNT
// Pure functions (no React), so tests/vakilChats.test.mjs can run them directly. The page (app/dashboard/vakil)
// keeps the list in state and writes it with saveChats. Nothing is sent to a server: like Sahara's filing, a user's
// chats stay in this browser under their own account (key vakil.chats.<user id>), newest first, at most MAX_CHATS.

export interface ChatMessage { role: 'user' | 'assistant'; text: string }

export interface Chat<M extends ChatMessage = ChatMessage> {
  id: string;
  title: string;          // the first question, shortened
  taxYear: number;
  created: number;        // ms since 1970
  updated: number;
  msgs: M[];
}

export const MAX_CHATS = 30;
const TITLE_CHARS = 60;

export const chatsKey = (userId: string) => `vakil.chats.${userId}`;

export function newChatId(now: number = Date.now()): string {
  return `${now.toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

/** The chat's name in the side panel: its first question, on one line, shortened. */
export function titleFrom(msgs: ChatMessage[]): string {
  const first = msgs.find((m) => m.role === 'user')?.text.replace(/\s+/g, ' ').trim() ?? '';
  if (!first) return 'New chat';
  return first.length > TITLE_CHARS ? first.slice(0, TITLE_CHARS - 1).trimEnd() + '…' : first;
}

/** The list with this chat added or replaced (keeping when it was started), newest first, at most MAX_CHATS. */
export function upsertChat<M extends ChatMessage>(chats: Chat<M>[], chat: Omit<Chat<M>, 'created' | 'title' | 'updated'>,
  now: number = Date.now()): Chat<M>[] {
  const old = chats.find((c) => c.id === chat.id);
  const next: Chat<M> = { ...chat, title: titleFrom(chat.msgs), created: old?.created ?? now, updated: now };
  return [next, ...chats.filter((c) => c.id !== chat.id)].sort((a, b) => b.updated - a.updated).slice(0, MAX_CHATS);
}

export function removeChat<M extends ChatMessage>(chats: Chat<M>[], id: string): Chat<M>[] {
  return chats.filter((c) => c.id !== id);
}

/** Whatever is saved, read safely: anything broken or not shaped like a chat is dropped, never thrown. */
export function parseChats<M extends ChatMessage = ChatMessage>(raw: string | null): Chat<M>[] {
  if (!raw) return [];
  try {
    const list = JSON.parse(raw);
    if (!Array.isArray(list)) return [];
    return list.filter((c): c is Chat<M> => !!c && typeof c.id === 'string' && Array.isArray(c.msgs)
      && c.msgs.length > 0 && typeof c.updated === 'number')
      .map((c) => ({ ...c, title: typeof c.title === 'string' && c.title ? c.title : titleFrom(c.msgs),
        taxYear: typeof c.taxYear === 'number' ? c.taxYear : 2027, created: typeof c.created === 'number' ? c.created : c.updated }))
      .sort((a, b) => b.updated - a.updated).slice(0, MAX_CHATS);
  } catch {
    return [];
  }
}

/** Writes the list. If the browser's storage is full, the oldest chats are dropped until it fits; if storage is
 *  blocked, nothing is written. Returns the list that was actually kept, so the panel shows what is saved. */
export function saveChats<M extends ChatMessage>(storage: Pick<Storage, 'setItem' | 'removeItem'> | null, key: string,
  chats: Chat<M>[]): Chat<M>[] {
  if (!storage) return chats;
  let list = chats;
  for (;;) {
    try {
      if (list.length) storage.setItem(key, JSON.stringify(list));
      else storage.removeItem(key);
      return list;
    } catch {
      if (list.length <= 1) return list;   // even one chat does not fit, or storage is blocked: keep it in memory
      list = list.slice(0, -1);
    }
  }
}
