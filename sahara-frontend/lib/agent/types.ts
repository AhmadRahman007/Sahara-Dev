// The contract with the Python agent server (DRAG/agents/schemas.py).
// Keep these types in step with schemas.py: the server rejects anything else.
// Never send name, CNIC, employee ID or other identity details — only figures.

export type FilerType = "salaried" | "business" | "freelancer";

export interface AgentProfile {
  filer_types: FilerType[];
  tax_year?: number | null; // null = current tax year
  entity_type?: string | null; // "individual", "AOP", "company", ...
  filer_status?: "filer" | "non_filer" | null;
}

export interface SalaryContext {
  amount?: number | null;
  basis: "gross" | "net"; // tax needs gross; net is after deductions
  period: "monthly" | "annual";
  month?: string | null; // e.g. "July 2026"
}

export interface Turn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatRequest {
  question: string; // 1–2000 characters
  profile: AgentProfile;
  salary_context?: SalaryContext | null;
  business_income_annual?: number; // taxable profit per year, not turnover
  other_income_annual?: number;
  history: Turn[];
}

export interface Citation {
  index: number; // the [n] used in the answer
  chunk_id: string;
  section_id?: string | null;
  section_title?: string | null;
  source_document?: string | null;
  page_range?: string | null;
  needs_verification: boolean;
  cited: boolean; // false = closest match shown for reference, not used in the answer
}

export type Calculation = Record<string, unknown>;

export interface ChatResponse {
  answer: string;
  citations: Citation[];
  calculations: Calculation[];
  warnings: string[];
  agent_used: string;
}

export const MAX_QUESTION_CHARS = 2000;
/** How many earlier messages to send with each question, so follow-ups make sense. */
export const HISTORY_TURNS = 10;
