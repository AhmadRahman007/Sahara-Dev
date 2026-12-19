// The board's draft: the tax-Calculations form being filled in, plus helpers to read and change it,
// work out what's still needed, and turn document readings into form values.
//
// Amounts are stored as plain numbers when typed, or as { value, source } when read from a
// document, which is exactly what the form accepts. Empty = not answered (never sent as 0).

import { SECTIONS, type Answers, type Issue, type Block, type FieldSpec, type GroupBlock, type ListBlock, type Obj, type SectionSpec } from "./spec";

export type Path = (string | number)[];

/** "employers[0].tax_deducted" or "employers.0.tax_deducted" -> ["employers", 0, "tax_deducted"] */
export function toPath(p: string): Path {
  if (!p) return [];
  return p
    .replace(/\[(\d+)\]/g, ".$1")
    .split(".")
    .filter((s) => s !== "")
    .map((s) => (/^\d+$/.test(s) ? Number(s) : s));
}

export function pathKey(path: Path): string {
  return path.join(".");
}

export function getAt(obj: unknown, path: Path): unknown {
  let cur: unknown = obj;
  for (const k of path) {
    if (cur === null || cur === undefined || typeof cur !== "object") return undefined;
    cur = (cur as Record<string | number, unknown>)[k];
  }
  return cur;
}

/** A copy of obj with the value at path replaced (undefined removes it). */
export function setAt(obj: unknown, path: Path, value: unknown): Obj {
  if (path.length === 0) return value as Obj;
  const [head, ...rest] = path;
  const base: Obj | unknown[] = Array.isArray(obj)
    ? [...obj]
    : obj && typeof obj === "object"
      ? { ...(obj as Obj) }
      : typeof head === "number"
        ? []
        : {};
  const child = (base as Record<string | number, unknown>)[head];
  const next = rest.length === 0 ? value : setAt(child, rest, value);
  if (next === undefined && !Array.isArray(base)) delete (base as Obj)[head as string];
  else (base as Record<string | number, unknown>)[head] = next;
  return base as Obj;
}

export function removeAt(obj: Obj, listPath: Path, index: number): Obj {
  const list = (getAt(obj, listPath) as unknown[] | undefined) ?? [];
  return setAt(obj, listPath, list.filter((_, i) => i !== index));
}

// ─────────────────────────────── amounts ───────────────────────────────
export interface DocSource {
  kind: "document";
  document: string;
  quote: string;
}

export function amountValue(v: unknown): number | undefined {
  if (typeof v === "number") return v;
  if (v && typeof v === "object" && typeof (v as Obj).value === "number") return (v as Obj).value as number;
  return undefined;
}

export function amountSource(v: unknown): DocSource | undefined {
  if (v && typeof v === "object" && (v as Obj).source) return (v as Obj).source as DocSource;
  return undefined;
}

export function fromDocument(value: number, document: string, label: string): Obj {
  return { value, source: { kind: "document", document, quote: `${label}: ${formatRs(value)}` } };
}

export function formatRs(n: number): string {
  return n.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** "3,060,000" / "Rs. 3060000.00" -> 3060000; anything else -> undefined. A minus sign only when `signed`. */
export function parseAmount(s: string, signed = false): number | undefined {
  const cleaned = s.replace(/rs\.?|pkr|,|\s/gi, "");
  if (!cleaned) return undefined;
  if (!(signed ? /^-?\d+(\.\d{0,2})?$/ : /^\d+(\.\d{0,2})?$/).test(cleaned)) return undefined;
  return Number(cleaned);
}

// ─────────────────────────────── what's visible, what's missing ───────────────────────────────
export function isEmpty(field: FieldSpec, v: unknown): boolean {
  if (field.kind === "amount") return amountValue(v) === undefined;
  if (field.kind === "text") return typeof v !== "string" || v.trim() === "";
  return v === undefined || v === null;
}

export function visibleFields(fields: FieldSpec[], item: Obj): FieldSpec[] {
  return fields.filter((f) => !f.when || f.when(item));
}

export function blockVisible(block: Block, draft: Obj): boolean {
  if (block.type === "action") return true;
  return !block.when || block.when(draft);
}

export function groupOn(block: GroupBlock, draft: Obj): boolean {
  return !block.toggle || getAt(draft, toPath(block.toggle.path)) !== undefined;
}

export interface Progress {
  done: number;
  total: number;
}

/** Is this field optional for these answers? (`requiredWhen` decides when it is set.) */
export function isOptional(f: FieldSpec, answers: Answers): boolean {
  return f.requiredWhen ? !f.requiredWhen(answers) : !!f.optional;
}

/** Required fields filled vs. required fields shown, for one section (worked out in the browser). */
export function sectionProgress(section: SectionSpec, draft: Obj, answers: Answers): Progress {
  let done = 0;
  let total = 0;
  const count = (fields: FieldSpec[], item: Obj) => {
    for (const f of visibleFields(fields, item)) {
      if (isOptional(f, answers)) continue;
      total += 1;
      if (!isEmpty(f, item[f.key])) done += 1;
    }
  };
  let anyToggle = false;
  let anyToggleOn = false;
  for (const block of section.blocks) {
    if (block.type === "action" || !blockVisible(block, draft)) continue;
    if (block.type === "group") {
      if (block.toggle) {
        anyToggle = true;
        if (!groupOn(block, draft)) continue;
        anyToggleOn = true;
      }
      count(block.fields, (getAt(draft, toPath(block.path)) as Obj) ?? {});
    } else {
      const items = (getAt(draft, toPath(block.path)) as Obj[] | undefined) ?? [];
      const min = block.min ? block.min(draft, answers) : 0;
      // Cards still to add count as their visible required fields (an empty card shows them).
      const padded = [...items, ...Array(Math.max(min - items.length, 0)).fill({})] as Obj[];
      padded.forEach((it) => count(block.fields, it ?? {}));
    }
  }
  if (anyToggle && !anyToggleOn) total += 1; // at least one kind of income must be ticked
  return { done, total };
}

/** Has the user since filled in the field an issue was about? (then the "missing" note is hidden) */
export function filledIn(draft: Obj, field: string): boolean {
  const v = getAt(draft, toPath(field));
  if (v === undefined || v === null || v === "") return false;
  if (Array.isArray(v)) return v.length > 0;
  if (typeof v === "object") {
    if ("value" in (v as Obj)) return amountValue(v) !== undefined;
    return false; // a whole section (e.g. "wealth"): only the next check can tell
  }
  return true;
}

export function issuesFor(section: SectionSpec, issues: Issue[]): Issue[] {
  return issues.filter((i) => section.prefixes.some((p) => i.field === p || i.field.startsWith(p + ".") || i.field.startsWith(p + "[")));
}

/** Issues on a specific field, keyed by "employers.0.tax_deducted". */
export function issueIndex(issues: Issue[]): Map<string, Issue[]> {
  const map = new Map<string, Issue[]>();
  for (const i of issues) {
    const key = pathKey(toPath(i.field));
    map.set(key, [...(map.get(key) ?? []), i]);
  }
  return map;
}

/** Is this issue on a field the board shows (so it's marked there), or only about the section? */
export function fieldPaths(sections: SectionSpec[], draft: Obj): Set<string> {
  const out = new Set<string>();
  for (const s of sections) {
    for (const b of s.blocks) {
      if (b.type === "group") {
        const base = toPath(b.path);
        b.fields.forEach((f) => out.add(pathKey([...base, f.key])));
      } else if (b.type === "list") {
        const base = toPath(b.path);
        const items = (getAt(draft, base) as Obj[] | undefined) ?? [];
        out.add(pathKey(base));
        const n = Math.max(items.length, 1);
        for (let i = 0; i < n; i++) {
          out.add(pathKey([...base, i]));
          b.fields.forEach((f) => out.add(pathKey([...base, i, f.key])));
        }
      }
    }
  }
  return out;
}

// ─────────────────────────────── building the form to send ───────────────────────────────
/**
 * Remove values the board no longer shows: a field hidden by an earlier choice (e.g. 231B typed in,
 * then "bought" changed to "owned") or a list hidden by a "no" (e.g. electricity bills). Otherwise
 * a figure the user can't see would still be sent and counted.
 */
export function pruneHidden(draft: Obj): Obj {
  let out = draft;
  const pruneItem = (item: Obj, fields: FieldSpec[]): Obj => {
    let o = item;
    for (const f of fields) {
      if (f.when && !f.when(item) && o[f.key] !== undefined) {
        o = { ...o };
        delete o[f.key];
      }
    }
    return o;
  };
  for (const section of SECTIONS) {
    for (const b of section.blocks) {
      if (b.type === "action") continue;
      const path = toPath(b.path);
      const current = path.length ? getAt(out, path) : out;
      if (current === undefined) continue;
      if (b.when && !b.when(out)) {
        if (b.type === "list") out = setAt(out, path, undefined);
        continue;
      }
      if (b.type === "list" && Array.isArray(current)) {
        out = setAt(out, path, (current as Obj[]).map((it) => pruneItem(it ?? {}, b.fields)));
      } else if (b.type === "group" && current && typeof current === "object") {
        const pruned = pruneItem(current as Obj, b.fields);
        out = path.length ? setAt(out, path, pruned) : pruned;
      }
    }
  }
  return out;
}

/** Drop hidden values and empty strings the form doesn't need; everything else is sent as is. */
export function formToSend(rawDraft: Obj, confirmed: boolean): Obj {
  const draft = pruneHidden(rawDraft);
  const clean = (v: unknown): unknown => {
    if (Array.isArray(v)) return v.map(clean);
    if (v && typeof v === "object") {
      const o: Obj = {};
      for (const [k, x] of Object.entries(v as Obj)) {
        if (x === undefined) continue;
        if (typeof x === "string" && x.trim() === "" && k !== "label" && k !== "description" && k !== "month") continue;
        o[k] = clean(x);
      }
      return o;
    }
    return v;
  };
  return { ...(clean(draft) as Obj), tax_year: 2026, confirmed };
}

// ─────────────────────────────── shortcuts ───────────────────────────────
/** Wealth-statement items for the vehicles and property already on the board (not yet listed). */
export function assetsFromAnswers(draft: Obj): Obj[] {
  const listed = (getAt(draft, ["wealth", "assets"]) as Obj[] | undefined) ?? [];
  const existing = listed.map((a) => `${a.head}|${a.description}`);
  // also already listed if an asset of the same kind has the same cost (e.g. filled in by Nisaab)
  const sameCost = (head: string, cost?: number) =>
    cost !== undefined && listed.some((a) => a.head === head && (amountValue(a.closing) === cost || amountValue(a.opening) === cost));
  const out: Obj[] = [];
  const add = (head: string, items: Obj[] | undefined, fallback: string) => {
    (items ?? []).forEach((it, i) => {
      const description = (typeof it.label === "string" && it.label.trim()) || `${fallback} ${i + 1}`;
      const cost = amountValue(it.cost);
      if (existing.includes(`${head}|${description}`) || sameCost(head, cost)) return;
      const state = it.state;
      out.push({
        head,
        description,
        opening: state === "bought" ? 0 : cost,
        closing: state === "sold" ? 0 : cost,
      });
    });
  };
  add("motor_vehicle", draft.vehicles as Obj[] | undefined, "Vehicle");
  add("property", draft.properties as Obj[] | undefined, "Property");
  return out;
}

export function listMin(block: ListBlock, draft: Obj, answers: Answers): number {
  return block.min ? block.min(draft, answers) : 0;
}

// ─────────────────────────────── from Nisaab ───────────────────────────────
export interface HandoverLike {
  wealth: { assets: Obj[]; liabilities: Obj[]; expenses: Record<string, number> };
  found: Record<string, number>;
}

/**
 * Fill the board from a balanced wealth statement (Nisaab). Only empty places are filled: anything
 * the user has already typed is kept. Returns null when there was nothing to fill.
 */
export function applyHandover(draft: Obj, h: HandoverLike, answers: Answers,
  /** The expense figures the previous statement put on the board: a head still holding its figure is replaced. */
  prevExpenses?: Record<string, number> | null): Obj | null {
  let d = draft;
  const empty = (path: Path) => getAt(d, path) === undefined;
  const put = (path: Path, v: unknown) => {
    if (empty(path)) d = setAt(d, path, v);
  };
  // Assets and debts: Nisaab's are added unless the same kind and description is already listed; expense heads are
  // filled only where empty.
  const merge = (key: "assets" | "liabilities") => {
    const listed = (getAt(d, ["wealth", key]) as Obj[] | undefined) ?? [];
    const seen = new Set(listed.map((a) => `${a.head}|${String(a.description ?? "").trim().toLowerCase()}`));
    const add = h.wealth[key].filter((a) => !seen.has(`${a.head}|${String(a.description ?? "").trim().toLowerCase()}`));
    if (add.length) d = setAt(d, ["wealth", key], [...listed.filter((a) => Object.keys(a).length), ...add]);
  };
  merge("assets");
  merge("liabilities");
  // Expense heads: filled where empty. A newer statement (it splits the spending better) replaces them all, but only
  // while every head still holds what the previous statement put there: once the user typed one, all are kept, as
  // replacing the others would count that spending twice.
  const amountAt = (k: string) => {
    const now = getAt(d, ["wealth", "expenses", k]);
    return typeof now === "number" ? now : now && typeof now === "object" ? (now as Obj).value as number | undefined : undefined;
  };
  const untouched = !!prevExpenses && Object.keys(h.wealth.expenses).every((k) => {
    const n = amountAt(k);
    return n === undefined || Math.abs(n - (prevExpenses[k] ?? 0)) < 1;
  });
  for (const [k, v] of Object.entries(h.wealth.expenses)) {
    if (getAt(d, ["wealth", "expenses", k]) === undefined || (untouched && amountAt(k) !== v)) d = setAt(d, ["wealth", "expenses", k], v);
  }
  const f = h.found;
  if (answers.zakat_donations_pension) {
    put(["contributions", "zakat_deducted"], f.zakat_deducted ?? 0);
    put(["contributions", "donations"], f.donations ?? 0);
    put(["contributions", "vps_contribution"], f.vps_contribution ?? 0);
  }
  if (answers.gifts) {
    put(["gifts", "gifts_given"], f.gifts_given ?? 0);
    if (f.gifts_received && !((getAt(d, ["gifts", "gifts_received"]) as Obj[] | undefined) ?? []).length) {
      // No label: Nisaab sees only "by bank"; the user types who gave it (IRIS asks for the giver by name / CNIC)
      d = setAt(d, ["gifts", "gifts_received"], [{ amount: f.gifts_received, through_bank: true }]);
    }
  }
  if (answers.other_income && f.remittances) put(["other_income", "remittances"], f.remittances);
  if (f.telecom_tax_paid) put(["bills", "telecom_tax_paid"], f.telecom_tax_paid);
  return d === draft ? null : d;
}
