// Works out whether each checklist item is finished.

import { emptyRow, type ChecklistItem, type FieldItem } from "./config";
import { EXTRACTOR_FIELDS } from "./extract/parsers";
import type { IntakeRecord, Row, UploadEntry } from "./storage";

export type ItemStatus = "missing" | "in-progress" | "review" | "done";

/** Rows for a fill-in item; a non-repeatable item always has exactly one. */
export function rowsFor(item: FieldItem, record: IntakeRecord): Row[] {
  const saved = record.values[item.id];
  if (saved && saved.length > 0) return saved;
  return [emptyRow(item)];
}

function rowComplete(item: FieldItem, row: Row): boolean {
  return item.inputs.every((input) => !input.required || (row[input.key] ?? "").trim() !== "");
}

/** Required fields read from a document must be filled before it can be confirmed. */
export function canConfirm(entry: UploadEntry, extractor: keyof typeof EXTRACTOR_FIELDS): boolean {
  return EXTRACTOR_FIELDS[extractor]
    .filter((spec) => spec.required)
    .every((spec) => (entry.fields.find((f) => f.key === spec.key)?.value ?? "").trim() !== "");
}

export function itemStatus(item: ChecklistItem, record: IntakeRecord): ItemStatus {
  if (item.kind === "upload") {
    const entries = record.uploads[item.id] ?? [];
    if (entries.length === 0) return "missing";
    return entries.some((e) => e.status === "review") ? "review" : "done";
  }
  const rows = rowsFor(item, record);
  if (rows.every((row) => rowComplete(item, row))) return "done";
  const touched = rows.some((row) => Object.entries(row).some(([key, value]) => {
    const input = item.inputs.find((i) => i.key === key);
    return value.trim() !== "" && value !== (input?.defaultValue ?? "");
  }));
  return touched ? "in-progress" : "missing";
}

/** Strip commas, spaces and "Rs" so amounts are stored as plain numbers. */
export function cleanAmount(value: string): string {
  const trimmed = value.replace(/rs\.?|pkr|[,\s/-]+$/gi, "").replace(/[,\s]/g, "");
  return trimmed.replace(/[^\d.-]/g, "");
}

export function formatAmount(value: string): string {
  if (value.trim() === "") return "—";
  const n = Number(value);
  if (Number.isNaN(n)) return value;
  return `PKR ${n.toLocaleString("en-PK", { maximumFractionDigits: 2 })}`;
}

export function newId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}
