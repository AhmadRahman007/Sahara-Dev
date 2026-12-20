// FILE: frontend/lib/sahara/filings.ts | SAHARA: APPROVED FILINGS IN SUPABASE (table public.filings)
// One row per user per tax year: the confirmed draft, Nisaab's wealth statement and the IRIS plan. Approving again
// replaces that year's row; earlier years stay, so SAHARA knows past filings. Row-level security limits every
// read and write to the signed-in user (supabase/migrations/20261202_filings.sql). The IRIS extension signs in as
// the same user and reads iris_plan from here.
import type { SupabaseClient } from '@supabase/supabase-js';

export interface FilingSummary {
  tax_year: number;
  status: 'approved' | 'filed';
  approved_at: string;
  updated_at: string;
  outcome: string | null;      // "refund" / "payable" / "nil", from the draft
  balance: number | null;      // tax payable (+) or refund (-)
  has_plan: boolean;
}

type Obj = Record<string, unknown>;

/** The row to store: only figures the user confirmed, never documents. */
export function filingRow(taxYear: number, form: Obj, result: Obj, wealth: Obj | null) {
  const tax = (result.tax ?? null) as Obj | null;
  return {
    tax_year: taxYear,
    status: 'approved' as const,
    draft: { form, tax, wealth_check: result.wealth ?? null, draft: result.draft ?? null },
    wealth,
    iris_plan: result.iris_plan ?? null,
  };
}

/** Save (or replace) this user's filing for the year. */
export async function approveFiling(sb: SupabaseClient, row: ReturnType<typeof filingRow>): Promise<void> {
  const { error } = await sb.from('filings').upsert(row, { onConflict: 'user_id,tax_year' });
  if (error) {
    if (/relation .*filings.* does not exist|Could not find the table/i.test(error.message)) {
      throw new Error("The database has no 'filings' table yet. Run supabase/migrations/20261202_filings.sql once " +
        'in the Supabase SQL editor.');
    }
    throw new Error('Could not save your filing: ' + error.message);
  }
}

/** This user's filings, newest year first (row-level security returns only theirs). */
export async function listFilings(sb: SupabaseClient): Promise<FilingSummary[]> {
  const { data, error } = await sb.from('filings')
    .select('tax_year, status, approved_at, updated_at, draft->tax, iris_plan->schema')
    .order('tax_year', { ascending: false });
  if (error) throw new Error(error.message);
  return (data ?? []).map((r: Obj) => {
    const tax = (r.tax ?? null) as Obj | null;
    return {
      tax_year: Number(r.tax_year),
      status: r.status as FilingSummary['status'],
      approved_at: String(r.approved_at),
      updated_at: String(r.updated_at),
      outcome: tax && typeof tax.outcome === 'string' ? tax.outcome : null,
      balance: tax && typeof tax.balance === 'number' ? tax.balance : null,
      has_plan: !!r.schema,
    };
  });
}

export interface FilingDetail extends FilingSummary {
  /** The confirmed return as saved: answers and figures, the tax, the wealth check and the IRIS draft. */
  draft: Obj;
  iris_plan: Obj | null;
}

/** One past filing with everything saved for it, or null when there is none for that year. */
export async function getFilingDetails(sb: SupabaseClient, taxYear: number): Promise<FilingDetail | null> {
  const { data, error } = await sb.from('filings')
    .select('tax_year, status, approved_at, updated_at, draft, iris_plan').eq('tax_year', taxYear).maybeSingle();
  if (error) throw new Error('Could not open this filing: ' + error.message);
  if (!data) return null;
  const r = data as Obj;
  const draft = (r.draft ?? {}) as Obj;
  const tax = (draft.tax ?? null) as Obj | null;
  return {
    tax_year: Number(r.tax_year), status: r.status as FilingSummary['status'],
    approved_at: String(r.approved_at), updated_at: String(r.updated_at),
    outcome: tax && typeof tax.outcome === 'string' ? tax.outcome : null,
    balance: tax && typeof tax.balance === 'number' ? tax.balance : null,
    has_plan: !!r.iris_plan, draft, iris_plan: (r.iris_plan ?? null) as Obj | null,
  };
}

/** The user says whether this return has been submitted on IRIS. */
export async function setFilingSubmitted(sb: SupabaseClient, taxYear: number, submitted: boolean): Promise<void> {
  const { error } = await sb.from('filings').update({ status: submitted ? 'filed' : 'approved' }).eq('tax_year', taxYear);
  if (error) throw new Error('Could not update this filing: ' + error.message);
}

/** Delete the saved return for a tax year (your own only: the table's policy allows nothing else). The IRIS
 *  extension can no longer load its plan; approving the return again in Sahara saves it anew. */
export async function deleteFiling(sb: SupabaseClient, taxYear: number): Promise<void> {
  const { error } = await sb.from('filings').delete().eq('tax_year', taxYear);
  if (error) throw new Error(error.message);
}
