// The contract with the SAHARA backend's single endpoint, POST /message (backend/main.py).
// Keep these types in step with backend/main.py and backend/agent.py (the father agent).
// Never send name, CNIC, employee ID or other identity details: only answers and figures.

/** What the backend decided to do with the message. */
export type Route = "intake" | "law" | "chat" | "board" | "confirm" | "calculator" | "handoff" | "wealth" | "vakil";

/** Opaque conversation state: the backend returns it with every reply; send it back unchanged. */
export type ConversationState = Record<string, unknown>;

export interface MessageRequest {
  kind: "chat" | "form" | "wealth" | "vakil";
  /** What the user typed (kind = "chat"). Empty text starts or resumes the conversation. */
  text?: string;
  /** The filled-in board (kind = "form"), in the tax-Calculations TaxForm shape. */
  form?: Record<string, unknown>;
  /** Nisaab's workspace (kind = "wealth"): balances, category totals, rows to explain. */
  wealth?: Record<string, unknown>;
  state: ConversationState;
}

/** The question the backend wants answered next. */
export interface PendingQuestion {
  id: string; // e.g. "answers.vehicles"
  text: string;
  options: string[]; // ["yes", "no"]
  /** Progress through the questions: "Question 5 of 16". */
  step?: number;
  total?: number;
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
  /** Written answer (from the sections found), or a note when there is none. */
  answer: string | null;
  citations: Citation[];
  /** The law agent the orchestrator chose (salaried, business, freelancer or general). */
  agent?: { name: string; title: string; confidence?: number } | null;
  /** Added under the answer by the business / freelancer agents. */
  note?: string | null;
}

export interface BoardRequest {
  /** The yes / no answers: which sections the board shows. */
  answers: Record<string, boolean>;
  /** The form as last submitted (null when the board first opens). */
  form: Record<string, unknown> | null;
  missing: Issue[];
  errors?: Issue[];
  warnings?: Issue[];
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
  /** Nisaab's check (kind = "wealth"). */
  wealth?: WealthCheck | null;
  /** Filing chat: a general tax-law question to ask Vakil instead (shown as a button that opens Vakil). */
  vakil?: { question: string } | null;
}

export interface WealthLaw {
  section_id?: string | null;
  section_title?: string | null;
  excerpt?: string | null;
}

export interface WealthFinding {
  kind: string;
  severity: "fix" | "check" | "tip";
  title: string;
  detail: string;
  amount: number;
  txn_ids: string[];
  sections: { section: string; why: string }[];
  fix?: string | null;
  law?: WealthLaw[];
}

export interface WealthCheck {
  status: "balanced" | "needs_explaining" | "gap";
  opening_net_assets: number;
  inflows: Record<string, number>;
  outflows: Record<string, number>;
  expected_closing: number;
  declared_closing: number;
  gap: number;
  gap_after_explaining: number;
  unexplained_in: number;
  unexplained_out: number;
  findings: WealthFinding[];
  tips: WealthFinding[];
  handover: {
    wealth: {
      assets: { head: string; description: string; opening: number; closing: number }[];
      liabilities: { head: string; description: string; opening: number; closing: number }[];
      expenses: Record<string, number>;
    };
    found: Record<string, number>;
  } | null;
}

export const MAX_MESSAGE_CHARS = 2000;
