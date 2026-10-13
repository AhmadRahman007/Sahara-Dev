"use client";

import ReactMarkdown from "react-markdown";
import type { Calculation, Citation } from "@/lib/agent/types";
import styles from "./chat.module.css";

interface Props {
  /** Unique per message, so reference links don't clash between answers. */
  messageKey: string;
  answer: string;
  citations: Citation[];
  calculations: Calculation[];
  warnings: string[];
}

/** Turn "[1]" and "[1, 3]" in the answer into links to the matching source. */
function linkReferences(answer: string): string {
  return answer.replace(/\[(\d+(?:\s*,\s*\d+)*)\](?!\()/g, (_, nums: string) =>
    nums
      .split(",")
      .map((n) => `[[${n.trim()}]](#cite-${n.trim()})`)
      .join("")
  );
}

function humanise(key: string): string {
  const words = key.replace(/[_-]+/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") return value.toLocaleString("en-PK", { maximumFractionDigits: 2 });
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "string") return value;
  if (Array.isArray(value) && value.every((v) => typeof v !== "object" || v === null)) {
    return value.map(formatValue).join(", ");
  }
  return JSON.stringify(value);
}

const TITLE_KEYS = ["label", "title", "name", "type", "calculation", "description"];

/** Fields the calculator returns for its own use or that are already shown elsewhere (as warnings or the answer). */
const HIDDEN_KEYS = new Set([
  "ok", "category", "source", "inputs", "summary", "lead", "assumptions", "caveats",
  "needs_verification", "table_name", "steps", "band_above", "salary_share_pct",
]);

function pkr(value: unknown): string {
  return typeof value === "number" ? `Rs. ${value.toLocaleString("en-PK")}` : formatValue(value);
}

/** A tax calculation: the tax-Calculations result (total_tax) or an older estimate (annual_tax). */
function isTaxCalculation(calc: Calculation): boolean {
  return (typeof calc.total_tax === "number" || typeof calc.annual_tax === "number") && Array.isArray(calc.steps);
}

/** A tax calculation: the key figures, then the working as numbered steps. */
function TaxCalculationCard({ calc }: { calc: Calculation }) {
  const rows: [string, string, boolean?][] = [
    ["Taxable income", pkr(calc.taxable_income)],
    ["Tax for the year", pkr(calc.total_tax ?? calc.annual_tax), true],
  ];
  if (typeof calc.monthly_tax === "number") rows.push(["Per month", pkr(calc.monthly_tax)]);
  if (typeof calc.tax_paid === "number") rows.push(["Tax already paid", pkr(calc.tax_paid)]);
  if (typeof calc.balance === "number") {
    rows.push([calc.balance < 0 ? "Refund" : calc.balance > 0 ? "To pay" : "Balance", pkr(Math.abs(calc.balance)), true]);
  }
  if (typeof calc.effective_rate_pct === "number") rows.push(["Effective rate", `${calc.effective_rate_pct}%`]);
  if (typeof calc.marginal_rate_pct === "number") rows.push(["Top rate applied", `${calc.marginal_rate_pct}%`]);

  return (
    <div className={styles.calcCard}>
      <p className={styles.calcTitle}>
        {typeof calc.label === "string" ? calc.label : "Tax calculation"}
        {calc.needs_verification === true && <span className={styles.verifyTag}>CHECK</span>}
      </p>
      <table className={styles.calcTable}>
        <tbody>
          {rows.map(([label, value, strong]) => (
            <tr key={label} className={strong ? styles.calcStrong : undefined}>
              <th>{label}</th>
              <td>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {Array.isArray(calc.steps) && calc.steps.length > 0 && (
        <>
          <p className={styles.calcSubhead}>How it was worked out</p>
          <ol className={styles.calcSteps}>
            {(calc.steps as unknown[]).map((step, i) => (
              <li key={i}>{String(step)}</li>
            ))}
          </ol>
        </>
      )}
      {typeof calc.table_name === "string" && <p className={styles.calcTable_name}>Rates used: {calc.table_name}</p>}
    </div>
  );
}

/**
 * Any other calculation shape: its title, then each remaining field. A list of
 * objects (e.g. slab rows) becomes a nested table.
 */
function CalculationCard({ calc, n }: { calc: Calculation; n: number }) {
  if (isTaxCalculation(calc)) return <TaxCalculationCard calc={calc} />;

  const titleKey = TITLE_KEYS.find((k) => typeof calc[k] === "string");
  const title = titleKey ? String(calc[titleKey]) : `Calculation ${n}`;
  const entries = Object.entries(calc).filter(([k]) => k !== titleKey && !HIDDEN_KEYS.has(k));

  return (
    <div className={styles.calcCard}>
      <p className={styles.calcTitle}>{title}</p>
      <table className={styles.calcTable}>
        <tbody>
          {entries.map(([key, value]) => {
            const rows = Array.isArray(value) && value.length > 0 && value.every((v) => v && typeof v === "object")
              ? (value as Record<string, unknown>[])
              : null;
            if (rows) {
              const columns = Array.from(new Set(rows.flatMap((r) => Object.keys(r))));
              return (
                <tr key={key}>
                  <td colSpan={2}>
                    <p className={styles.calcSubhead}>{humanise(key)}</p>
                    <table className={styles.calcNested}>
                      <thead>
                        <tr>
                          {columns.map((c) => (
                            <th key={c}>{humanise(c)}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((r, i) => (
                          <tr key={i}>
                            {columns.map((c) => (
                              <td key={c}>{formatValue(r[c])}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </td>
                </tr>
              );
            }
            return (
              <tr key={key}>
                <th>{humanise(key)}</th>
                <td>{formatValue(value)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function sourceLine(c: Citation): { title: string; where: string } {
  const page = c.page_range ? `page ${c.page_range}` : "";
  // "61" or "100C" is a section number; anything else (e.g. "First Schedule") is shown as it is.
  const id = c.section_id ? (/^\d+[A-Z]*$/i.test(c.section_id) ? `Section ${c.section_id}` : c.section_id) : "";
  if (!id && !c.section_title) {
    // e.g. the tax calculator's rate table: name the document itself.
    return { title: c.source_document || "Source", where: page };
  }
  const title = id ? `${id}${c.section_title ? ` — ${c.section_title}` : ""}` : String(c.section_title);
  const where = [c.source_document, page].filter(Boolean).join(", ");
  return { title, where };
}

export default function AnswerBlock({ messageKey, answer, citations, calculations, warnings }: Props) {
  const anchor = (n: number | string) => `${messageKey}-cite-${n}`;
  const used = [...citations].filter((c) => c.cited).sort((a, b) => a.index - b.index);
  const related = [...citations].filter((c) => !c.cited).sort((a, b) => a.index - b.index);

  function jumpTo(n: string) {
    const el = document.getElementById(anchor(n));
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add(styles.sourceFlash);
    setTimeout(() => el.classList.remove(styles.sourceFlash), 1400);
  }

  return (
    <div className={styles.answer}>
      {warnings.length > 0 && (
        <ul className={styles.warningBox}>
          {warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}

      <div className={styles.assistantContent}>
        <ReactMarkdown
          components={{
            a: ({ href, children }) => {
              if (href?.startsWith("#cite-")) {
                const n = href.slice("#cite-".length);
                return (
                  <a
                    href={`#${anchor(n)}`}
                    className={styles.citeRef}
                    onClick={(e) => {
                      e.preventDefault();
                      jumpTo(n);
                    }}
                  >
                    {n}
                  </a>
                );
              }
              return (
                <a href={href} target="_blank" rel="noreferrer">
                  {children}
                </a>
              );
            },
          }}
        >
          {linkReferences(answer)}
        </ReactMarkdown>
      </div>

      {calculations.length > 0 && (
        <div className={styles.calcSection}>
          <p className={styles.blockLabel}>Calculation</p>
          {calculations.map((calc, i) => (
            <CalculationCard key={i} calc={calc} n={i + 1} />
          ))}
        </div>
      )}

      {used.length > 0 && (
        <div className={styles.sources}>
          <p className={styles.blockLabel}>Sources</p>
          <ol className={styles.sourceList}>
            {used.map((c) => {
              const { title, where } = sourceLine(c);
              return (
                <li key={`${c.index}-${c.chunk_id}`} id={anchor(c.index)} className={styles.source}>
                  <span className={styles.sourceIdx}>{c.index}</span>
                  <div>
                    <p className={styles.sourceTitle}>
                      {title}
                      {c.needs_verification && <span className={styles.verifyTag}>CHECK</span>}
                    </p>
                    {where && <p className={styles.sourceWhere}>{where}</p>}
                    {c.excerpt && <p className={styles.sourceExcerpt}>{c.excerpt}</p>}
                  </div>
                </li>
              );
            })}
          </ol>
          {used.some((c) => c.needs_verification) && (
            <p className={styles.sourceNote}>CHECK marks a source SAHARA couldn&apos;t fully confirm. Verify it before relying on it.</p>
          )}
        </div>
      )}

      {related.length > 0 && (
        <details className={styles.related}>
          <summary>Also related ({related.length}), not used in this answer</summary>
          <ol className={styles.sourceList}>
            {related.map((c) => {
              const { title, where } = sourceLine(c);
              return (
                <li key={`${c.index}-${c.chunk_id}`} id={anchor(c.index)} className={styles.source}>
                  <span className={styles.sourceIdx}>{c.index}</span>
                  <div>
                    <p className={styles.sourceTitle}>{title}</p>
                    {where && <p className={styles.sourceWhere}>{where}</p>}
                  </div>
                </li>
              );
            })}
          </ol>
        </details>
      )}
    </div>
  );
}
