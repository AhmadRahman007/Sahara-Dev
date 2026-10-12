// Turns the user's confirmed intake into the context the agent server accepts.
// Only figures leave the device — never name, CNIC or employer details.

import type { IntakeRecord } from "@/lib/intake/storage";
import type { AgentProfile, SalaryContext } from "./types";

export interface AgentContext {
  profile: AgentProfile;
  salary_context: SalaryContext | null;
  /** What we're sending, in plain words, to show the user. */
  summary: { label: string; value: string }[];
}

const TAX_YEAR = 2026;

function confirmedField(record: IntakeRecord, itemId: string, key: string): string | null {
  const entry = (record.uploads[itemId] ?? []).find((e) => e.status === "confirmed");
  const value = entry?.fields.find((f) => f.key === key)?.value?.trim();
  return value ? value : null;
}

export function buildAgentContext(record: IntakeRecord | null): AgentContext {
  const profile: AgentProfile = {
    filer_types: ["salaried"],
    tax_year: TAX_YEAR,
    entity_type: "individual",
    filer_status: null,
  };
  const summary: { label: string; value: string }[] = [{ label: "Tax year", value: "2026 (July 2025 – June 2026)" }];

  if (!record) return { profile, salary_context: null, summary };

  // Filing last year is the best signal we have that the user is on the Active Taxpayer List.
  if (record.answers.P6 === "yes") {
    profile.filer_status = "filer";
    summary.push({ label: "Status", value: "Filer" });
  } else if (record.answers.P6 === "no") {
    profile.filer_status = "non_filer";
    summary.push({ label: "Status", value: "Not yet a filer" });
  }

  let salary_context: SalaryContext | null = null;
  const gross = Number(confirmedField(record, "salary-certificate", "grossSalary"));
  if (gross > 0) {
    salary_context = { amount: gross, basis: "gross", period: "annual", month: null };
    summary.push({ label: "Gross salary", value: `PKR ${gross.toLocaleString("en-PK")} a year` });
  }

  return { profile, salary_context, summary };
}
