// FILE: frontend/lib/amanat.ts | AMANAT: talks to the savings guide service (services/amanat, port 8005)
// Like Nisaab, the page calls its local Python service directly. The service scrapes National Savings, SBP, bank rate
// sheets, PSX and the CDA list every morning, keeps them in its own SQLite file, works out personal plans in code and
// explains them with the same language model as Vakil (SAHARA_LLM_* in frontend/.env.local, read by the service).
// Nothing about the user is stored by the service; chats stay in this browser, per account (amanat.chats.<user id>).

export const AMANAT_URL = (process.env.NEXT_PUBLIC_AMANAT_URL || 'http://localhost:8005').replace(/\/$/, '');
export const amanatChatsKey = (userId: string) => `amanat.chats.${userId}`;

export interface Option {
  id: string; provider: string; name: string; category: string; shariah?: number; rate?: number; rate_kind?: string;
  tenure_months?: number | null; payout?: string; min_amount?: number; max_amount?: number; eligibility?: string;
  tax_key?: string; notes?: string; source_url?: string; as_of?: string; stale?: number; checked?: string;
}

export interface Bucket {
  key: string; title: string; monthly: number; monthly_later: number; lump: number; why: string; vehicle: string;
  rate: number | null; rate_source: string; tax_key: string; tax_rate: number; tax_rule: string; contributed: number;
  projection: { months: number; profit_before_tax: number; tax: number; profit_after_tax: number; value_after_tax: number } | null;
  projection_note?: string; examples?: Option[]; product?: Option; alt?: Option;
  credit?: { credit: number; avg_rate: number; eligible_amount: number; cap: number; tax: number; calculator: string };
}

export interface Plan {
  ok: true; horizon_months: number; goal: string;
  emergency: { target: number; months_of_expenses: number; gap: number; monthly_expenses: number };
  phases: { months_until_emergency_fund_full: number; months_after: number };
  buckets: Bucket[];
  totals: { monthly: number; contributed: number; profit_after_tax_fixed_parts: number };
  nonfiler_extra_tax: number; policy_rate: number | null; warnings: string[]; disclaimer: string; slabs_source: string;
}

export interface Profile {
  monthly_income: number; monthly_spare: number; savings_now: number; age: number; goal: string; risk: string;
  horizon_years?: number; shariah: boolean; filer: boolean; only_earner: boolean; annual_taxable_salary?: number;
  special: string[];
}

export interface SourceState {
  source: string; mode: string; last_success: string | null; age_hours: number | null; overdue: boolean;
  last_change: { name: string; old_value: number; new_value: number; unit?: string | null; as_of: string | null; noticed_at: string } | null;
}

export interface Change {
  item_id: string; source: string; provider: string | null; name: string | null; old_value: number; new_value: number;
  unit?: string | null;
  as_of: string | null; noticed_at: string;
}

export interface Status {
  sources: SourceState[]; changes: Change[]; tables: { source: string; n: number; stale: number }[];
  refresh: { running: boolean; last_run_at: string | null; next_run_at: string | null; trigger: string | null; auto: boolean;
    last_report: { source: string; ok: boolean; skipped?: boolean; fresh: number; kept_stale: number; notes: string[] }[] | null };
  chat_enabled: boolean; model: string | null;
  banks?: { key: string; provider: string; products: number; stale: number; checked: string | null }[];
}

export interface SchemeResult {
  ok: boolean; error?: string; query?: string;
  matches: { name: string; location: string | null; authority: string; city: string; status: string; score: number;
    source_url: string; list_date: string | null; snapshot: boolean }[];
  lists_checked: { authority: string; city: string; schemes: number; as_of: string; snapshot: boolean }[];
  authorities_not_loaded: string[]; notes: string[];
}

export interface OfferResult {
  red_flags: string[]; secp_list_matches: { name: string; source_url: string }[]; secp_list_loaded: boolean; advice: string;
}

export const GOALS: { value: string; label: string }[] = [
  { value: 'emergency', label: 'Build an emergency fund first' },
  { value: 'short', label: 'I need it within a year' },
  { value: 'medium', label: 'I need it in 1 to 3 years' },
  { value: 'long', label: 'Grow it over 3+ years' },
  { value: 'retirement', label: 'Retirement' },
  { value: 'income', label: 'Monthly income from my savings' },
];

export const CATEGORIES: Record<string, string> = {
  nss: 'National Savings', nss_islamic: 'National Savings (Sarwa Islamic)', bank_savings: 'Bank savings account',
  bank_term: 'Bank term deposit', mf_money_market: 'Money market fund', mf_income: 'Income fund',
  mf_fixed_return: 'Fixed-return fund', mf_equity: 'Equity fund', mf_balanced: 'Balanced fund', mf_other: 'Other fund',
  vps_debt: 'Pension (VPS) debt', vps_money_market: 'Pension (VPS) money market', vps_equity: 'Pension (VPS) equity',
  vps_other: 'Pension (VPS) other', etf: 'Exchange-traded fund',
};

export const RATE_KIND: Record<string, string> = {
  fixed: 'fixed', expected: 'expected', trailing_1y: 'last 1 year', annualised_10y: 'a year if held 10 years',
};

export const rs = (n: number | null | undefined) => (n == null ? '–' : 'Rs ' + Math.round(n).toLocaleString('en-PK'));
export const pct = (n: number | null | undefined) => (n == null ? '–' : `${Number(n.toFixed(2))}%`);
/** A figure in its own unit: rupees (gold), index points (KSE-100) or a percentage (rates, returns). */
export const fig = (n: number | null | undefined, unit?: string | null) =>
  n == null ? '–' : unit === 'Rs' ? rs(n) : unit === 'points' ? Math.round(n).toLocaleString('en-PK') : pct(n);

export interface Benchmark {
  key: string; label: string; value: number | null; unit: string | null; as_of: string | null;
  source_url: string | null; stale: number;
}
export const tenure = (m: number | null | undefined) =>
  m === 0 ? 'none' : m == null ? '–' : m % 12 ? `${m} mo` : `${m / 12} yr`;
export const ago = (h: number | null) =>
  h == null ? 'never' : h < 1 ? 'under an hour ago' : h < 48 ? `${Math.round(h)} h ago` : `${Math.round(h / 24)} days ago`;

/** GET/POST to the Amanat service with a clear message when it is not running. */
export async function amanat<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`${AMANAT_URL}${path}`, init);
  } catch {
    throw new Error(`Amanat's service is not running at ${AMANAT_URL}. Start it with start-all.ps1, or `
      + '"uvicorn app:app --port 8005" in services/amanat.');
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = (data as { detail?: unknown; errors?: string[] }).detail ?? (data as { errors?: string[] }).errors;
    throw new Error(typeof d === 'string' ? d : Array.isArray(d) ? d.map(String).join('; ') : `Error ${r.status}`);
  }
  return data as T;
}
