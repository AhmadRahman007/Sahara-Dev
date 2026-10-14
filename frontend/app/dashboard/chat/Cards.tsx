"use client";

// The pieces a SAHARA reply can carry: the question card, law sources, the confirm summary and the
// result. Every figure shown here comes from tax-Calculations; nothing is worked out in the browser.

import ReactMarkdown from "react-markdown";
import type { Citation, Issue, PendingQuestion } from "@/lib/agent/types";
import styles from "./chat.module.css";

type Obj = Record<string, unknown>;

const rs = (n: unknown) => (typeof n === "number" ? `Rs ${Math.round(n).toLocaleString("en-US")}` : "—");
const texts = (list: unknown): string[] =>
  Array.isArray(list) ? list.map((i) => (typeof i === "string" ? i : (i as Issue).message)).filter(Boolean) : [];

/** Reply text (markdown). */
export function ReplyText({ text }: { text: string }) {
  return (
    <div className={styles.replyText}>
      <ReactMarkdown>{text}</ReactMarkdown>
    </div>
  );
}

// ─────────────────────────────── question ───────────────────────────────
export function QuestionCard({
  question,
  active,
  onAnswer,
}: {
  question: PendingQuestion;
  active: boolean;
  onAnswer: (answer: string) => void;
}) {
  const pct = question.total ? Math.round((100 * (question.step ?? 0)) / question.total) : 0;
  if (!active) return <p className={styles.pastQuestion}>{question.text}</p>;
  return (
    <div className={styles.question}>
      {question.total ? (
        <div className={styles.questionMeta}>
          <span>
            Question {question.step} of {question.total}
          </span>
          <span className={styles.questionBar} aria-hidden>
            <span style={{ width: `${pct}%` }} />
          </span>
        </div>
      ) : null}
      <p className={styles.questionText}>{question.text}</p>
      <div className={styles.questionActions}>
        {question.options.map((o) => (
          <button key={o} type="button" className={styles.answerBtn} onClick={() => onAnswer(o)}>
            {o.charAt(0).toUpperCase() + o.slice(1)}
          </button>
        ))}
        <span className={styles.questionHelp}>Not sure? Ask me what it means.</span>
      </div>
    </div>
  );
}

// ─────────────────────────────── law ───────────────────────────────
function sourceTitle(c: Citation): string {
  const id = c.section_id ? (/^\d+[A-Z]*$/i.test(c.section_id) ? `Section ${c.section_id}` : c.section_id) : "";
  return [id, c.section_title].filter(Boolean).join(": ") || c.source_document || "Source";
}

export function LawSources({ citations }: { citations: Citation[] }) {
  if (!citations.length) return null;
  return (
    <details className={styles.sources}>
      <summary>
        From the law: {citations.length} section{citations.length === 1 ? "" : "s"}
      </summary>
      <ol>
        {citations.map((c) => (
          <li key={c.chunk_id ?? c.index}>
            <span className={styles.sourceTitle}>
              [{c.index}] {sourceTitle(c)}
            </span>
            <span className={styles.sourceWhere}>
              {[c.source_document, c.page_range ? `page ${c.page_range}` : ""].filter(Boolean).join(", ")}
              {c.needs_verification ? " (check this text against the official copy)" : ""}
            </span>
            {c.excerpt && <span className={styles.sourceExcerpt}>{c.excerpt}</span>}
          </li>
        ))}
      </ol>
    </details>
  );
}

// ─────────────────────────────── confirm ───────────────────────────────
export function ConfirmCard({
  result,
  active,
  busy,
  onConfirm,
  onEdit,
}: {
  result: Obj;
  active: boolean;
  busy: boolean;
  onConfirm: () => void;
  onEdit: () => void;
}) {
  const summary = texts(result.summary);
  const warnings = texts(result.warnings);
  return (
    <div className={styles.card}>
      <h4 className={styles.cardTitle}>Please check before I calculate</h4>
      <ul className={styles.summary}>
        {summary.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ul>
      {warnings.length > 0 && (
        <div className={styles.notice}>
          <p className={styles.noticeTitle}>Worth a second look</p>
          <ul>
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}
      {active && (
        <div className={styles.cardActions}>
          <button type="button" className={styles.primaryBtn} onClick={onConfirm} disabled={busy}>
            {busy ? "Calculating…" : "Confirm and calculate"}
          </button>
          <button type="button" className={styles.secondaryBtn} onClick={onEdit} disabled={busy}>
            Make changes
          </button>
        </div>
      )}
    </div>
  );
}

// ─────────────────────────────── result ───────────────────────────────
export function ResultCard({ result, onEdit }: { result: Obj; onEdit?: () => void }) {
  const tax = result.tax as Obj | null;
  const wealth = result.wealth as Obj | null;
  if (!tax) return null;
  const balance = typeof tax.balance === "number" ? tax.balance : 0;
  const outcome = tax.outcome as string;
  const headline = outcome === "refund" ? "Refund due to you" : outcome === "payable" ? "To pay with your return" : "Nothing to pay";
  const rows: [string, unknown][] = [
    ["Taxable income", tax.taxable_income],
    ["Tax for the year", tax.total_tax],
    ["Tax already paid", tax.tax_paid],
  ];
  const notes = texts(tax.notes);
  const hints = texts(wealth?.hints);

  return (
    <div className={`${styles.card} ${styles.result}`}>
      <div className={`${styles.resultHero} ${outcome === "payable" ? styles.resultPay : ""}`}>
        <span className={styles.resultLabel}>{headline}</span>
        <span className={styles.resultFigure}>{rs(Math.abs(balance))}</span>
        <span className={styles.resultYear}>Tax year 2026 (July 2025 to June 2026)</span>
      </div>

      <dl className={styles.resultRows}>
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{rs(value)}</dd>
          </div>
        ))}
      </dl>

      {Array.isArray(tax.steps) && (
        <details className={styles.working}>
          <summary>How it was worked out</summary>
          <ol>
            {(tax.steps as unknown[]).map((s, i) => (
              <li key={i}>{String(s)}</li>
            ))}
          </ol>
        </details>
      )}

      {notes.length > 0 && (
        <div className={styles.notice}>
          <ul>
            {notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </div>
      )}

      <div className={styles.wealthLine}>
        {wealth ? (
          wealth.status === "balanced" ? (
            <p>
              <span className={styles.okDot} aria-hidden /> Your wealth statement balances at {rs(wealth.declared_closing)}.
            </p>
          ) : (
            <>
              <p>
                <span className={styles.warnDot} aria-hidden /> Your wealth statement is off by {rs(Math.abs(Number(wealth.gap)))}.
                It has to balance before you file.
              </p>
              {hints.length > 0 && (
                <ul>
                  {hints.map((h, i) => (
                    <li key={i}>{h}</li>
                  ))}
                </ul>
              )}
            </>
          )
        ) : (
          <p>
            <span className={styles.warnDot} aria-hidden /> Finish your wealth statement on the board to check it balances.
          </p>
        )}
        {wealth && Array.isArray(wealth.steps) && (
          <details className={styles.working}>
            <summary>How the wealth statement adds up</summary>
            <ol>
              {(wealth.steps as unknown[]).map((s, i) => (
                <li key={i}>{String(s)}</li>
              ))}
            </ol>
          </details>
        )}
      </div>

      {onEdit && (
        <div className={styles.cardActions}>
          <button type="button" className={styles.secondaryBtn} onClick={onEdit}>
            Change something on the board
          </button>
        </div>
      )}
    </div>
  );
}
