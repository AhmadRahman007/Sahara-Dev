// The contract with the SAHARA backend's single endpoint, POST /message (backend/main.py).
// Keep these types in step with backend/main.py and backend/conversation.py.
// Never send name, CNIC, employee ID or other identity details: only answers and figures.

/** What the backend decided to do with the message. */
export type Route = "intake" | "law" | "board" | "confirm" | "calculator" | "handoff";

/** Opaque conversation state: the backend returns it with every reply; send it back unchanged. */
export type ConversationState = Record<string, unknown>;

export interface MessageRequest {
  kind: "chat" | "form";
  /** What the user typed (kind = "chat"). Empty text starts or resumes the conversation. */
  text?: string;
  /** The filled-in board (kind = "form"), in the tax-Calculations TaxForm shape. */
  form?: Record<string, unknown>;
  state: ConversationState;
}

/** The question the backend wants answered next. */
export interface PendingQuestion {
  id: string; // e.g. "answers.vehicles"
  text: string;
  options: string[]; // ["yes", "no"]
}

/** A field the board still needs, or an error in it. */
export interface Issue {
  field: string; // e.g. "employers[0].tax_deducted"
  message: string;
}

export interface Citation {
  index: number;
  chunk_id: string;
  section_id?: string | null;
  section_title?: string | null;
  source_document?: string | null;
  page_range?: string | null;
  needs_verification: boolean;
  /** False = closest match shown for reference, not used in a written answer. */
  cited?: boolean;
  /** A short piece of the law's text. */
  excerpt?: string;
}

export type Calculation = Record<string, unknown>;

export interface LawResult {
  available: boolean;
  /** Written answer; null until the answer model is connected. */
  answer: string | null;
  citations: Citation[];
}

export interface BoardRequest {
  form: Record<string, unknown>;
  missing: Issue[];
  errors?: Issue[];
}

export interface MessageResponse {
  route: Route;
  reply: string;
  question: PendingQuestion | null;
  state: ConversationState;
  law: LawResult | null;
  board: BoardRequest | null;
  /** The form layer's result (summary, warnings, tax, wealth) once the board is submitted. */
  result: Record<string, unknown> | null;
  handoff_reason: string | null;
}

export const MAX_MESSAGE_CHARS = 2000;
