"use client";

// The pieces a SAHARA reply can carry: the question card, law sources, the confirm summary and the
// result. Every figure shown here comes from tax-Calculations; nothing is worked out in the browser.

import { useState } from "react";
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

export function LawSources({ citations, agent }: { citations: Citation[]; agent?: string | null }) {
  if (!citations.length) return null;
  return (
    <details className={styles.sources}>
      <summary>
        {agent ? `${agent} · ` : ""}From the law: {citations.length} section{citations.length === 1 ? "" : "s"}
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
  const headline =
    outcome === "refund" ? "You overpaid this much tax" : outcome === "payable" ? "Pay this before you file" : "Nothing to pay";
  const sub =
    outcome === "refund"
      ? "Shown as a refund in your return. FBR doesn't pay it automatically: apply in IRIS within three years (s.170)."
      : outcome === "payable"
        ? "Create a PSID in IRIS and pay it before you submit your return."
        : "The tax already deducted covers your tax for the year.";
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
        <span className={styles.resultYear}>{sub}</span>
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

// ─────────────────────────────── IRIS filing draft ───────────────────────────────
interface DraftLine {
  label: string;
  value: number | string;
  note?: string;
}
interface DraftSection {
  id: string;
  title: string;
  where: string;
  lines: DraftLine[];
  note?: string;
}
export interface FilingDraft {
  title: string;
  outcome: string;
  balance: number;
  wealth_balanced: boolean;
  deadline: string;
  steps: string[];
  sections: DraftSection[];
  documents: { name: string; supports: string }[];
  documents_note: string;
  enter_yourself: string[];
  checks: string[];
  disclaimer: string;
  /** Exact IRIS instructions for the SAHARA IRIS Autofill extension (tax-Calculations/iris_autofill.py). */
  autofill?: Record<string, unknown>;
}

// The SAHARA IRIS Autofill extension's fixed ID (set by the "key" in extension/autofill/manifest.json).
const EXTENSION_ID = process.env.NEXT_PUBLIC_SAHARA_EXTENSION_ID || "ojooekkmnhbfcfcidmoojolclhbhjlbm";

type SendState = "idle" | "sending" | "sent" | "no-extension";

/** Hand the autofill plan to the extension. It only accepts messages from SAHARA's own address. */
function sendPlanToExtension(plan: Record<string, unknown>): Promise<SendState> {
  const rt = (window as unknown as { chrome?: { runtime?: { sendMessage?: Function; lastError?: unknown } } }).chrome?.runtime;
  if (!rt?.sendMessage) return Promise.resolve("no-extension");
  return new Promise((resolve) => {
    try {
      rt.sendMessage!(EXTENSION_ID, { type: "sahara-plan", plan }, (reply?: { ok?: boolean }) => {
        resolve(!rt.lastError && reply?.ok ? "sent" : "no-extension");
      });
    } catch {
      resolve("no-extension");
    }
  });
}

const shown = (v: number | string) => (typeof v === "number" ? `Rs ${v.toLocaleString("en-US")}` : `Rs ${v}`);

function esc(s: string): string {
  return s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
}

/** The draft as a standalone page the user can keep, print, or open next to IRIS. */
function draftHtml(d: FilingDraft): string {
  const list = (items: string[]) => `<ul>${items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>`;
  const sections = d.sections
    .map(
      (s) => `<section><h2>${esc(s.title)}</h2><p class="where">In IRIS: ${esc(s.where)}</p>
<table>${s.lines
        .map((l) => `<tr><td>${esc(l.label)}${l.note ? `<div class="note">${esc(l.note)}</div>` : ""}</td><td class="num">${esc(shown(l.value))}</td></tr>`)
        .join("")}</table>${s.note ? `<p class="note">${esc(s.note)}</p>` : ""}</section>`
    )
    .join("");
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(d.title)}</title><style>
body{font-family:"IBM Plex Sans","Segoe UI",Arial,sans-serif;color:#14231d;max-width:820px;margin:32px auto;padding:0 16px;line-height:1.5}
h1{font-size:26px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 2px}.where,.note{color:#5a6a63;font-size:13px;margin:2px 0 8px}
table{width:100%;border-collapse:collapse;font-size:14px}td{border-bottom:1px solid #dce4df;padding:7px 4px;vertical-align:top}
td.num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums;font-weight:600}
.box{background:#f2f5f3;border-radius:10px;padding:12px 16px;margin:16px 0}li{margin:3px 0}
@media print{body{margin:0}.box{border:1px solid #ccc}}
</style></head><body>
<h1>${esc(d.title)}</h1><p>${d.outcome === "refund" ? "Tax overpaid (claimable from FBR, s.170)" : d.outcome === "payable" ? "Tax to pay before filing" : "Balance"}: <strong>${esc(shown(Math.abs(d.balance)))}</strong>. Deadline: ${esc(d.deadline)}.</p>
<div class="box"><strong>Steps in IRIS</strong><ol>${d.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol></div>
${sections}
<h2>Documents to keep</h2><p class="note">${esc(d.documents_note)}</p>
<table>${d.documents.map((x) => `<tr><td>${esc(x.name)}</td><td>${esc(x.supports)}</td></tr>`).join("")}</table>
<h2>Enter these yourself in IRIS</h2>${list(d.enter_yourself)}
${d.checks.length ? `<h2>Check before filing</h2>${list(d.checks)}` : ""}
<p class="note">${esc(d.disclaimer)}</p></body></html>`;
}

export function DraftCard({ draft }: { draft: FilingDraft }) {
  function download() {
    const blob = new Blob([draftHtml(draft)], { type: "text/html" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "SAHARA-IRIS-draft-2026.html";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const [send, setSend] = useState<SendState>("idle");
  async function sendToIris() {
    if (!draft.autofill) return;
    setSend("sending");
    setSend(await sendPlanToExtension(draft.autofill));
  }
  function downloadPlan() {
    if (!draft.autofill) return;
    const blob = new Blob([JSON.stringify(draft.autofill, null, 1)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "sahara-iris-plan-2026.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <div className={`${styles.card} ${styles.draft}`}>
      <div className={styles.draftHead}>
        <div>
          <h4 className={styles.cardTitle}>Your IRIS filing draft</h4>
          <p className={styles.draftSub}>
            What to enter on each IRIS screen, and the documents to keep. Deadline: {draft.deadline}.
          </p>
        </div>
        <div className={styles.draftActions}>
          {draft.autofill && (
            <button type="button" className={styles.primaryBtn} onClick={sendToIris} disabled={send === "sending"}>
              {send === "sent" ? "Sent to IRIS ✓" : send === "sending" ? "Sending…" : "Send to IRIS"}
            </button>
          )}
          <button type="button" className={styles.secondaryBtn} onClick={download}>
            Download draft
          </button>
        </div>
      </div>

      {send === "sent" && (
        <div className={styles.notice}>
          Sent. Open <a href="https://iris.fbr.gov.pk" target="_blank" rel="noreferrer">IRIS</a>, open your 2026 return,
          and press <b>Fill my return</b> in the SAHARA panel. SAHARA never saves or submits for you.
        </div>
      )}
      {send === "no-extension" && (
        <div className={styles.notice}>
          The SAHARA IRIS Autofill extension isn&apos;t installed in this browser. Install it, or{" "}
          <button type="button" className={styles.linkBtn} onClick={downloadPlan}>download the plan file</button> and
          load it from the extension&apos;s menu.
        </div>
      )}

      {!draft.wealth_balanced && (
        <div className={styles.notice}>Your wealth statement doesn&apos;t balance yet. IRIS won&apos;t accept the return until it does.</div>
      )}

      <ol className={styles.draftSteps}>
        {draft.steps.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ol>

      {draft.sections.map((s) => (
        <details key={s.id} className={styles.draftSection}>
          <summary>
            <span>{s.title}</span>
            <span className={styles.draftWhere}>{s.where}</span>
          </summary>
          <table className={styles.draftTable}>
            <tbody>
              {s.lines.map((l, i) => (
                <tr key={i}>
                  <td>
                    {l.label}
                    {l.note && <span className={styles.draftNote}>{l.note}</span>}
                  </td>
                  <td>{shown(l.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {s.note && <p className={styles.draftNote}>{s.note}</p>}
        </details>
      ))}

      <details className={styles.draftSection} open>
        <summary>
          <span>Documents to keep</span>
          <span className={styles.draftWhere}>Not uploaded; kept for six years</span>
        </summary>
        <ul className={styles.draftDocs}>
          {draft.documents.map((d) => (
            <li key={d.name}>
              <span>{d.name}</span>
              <span className={styles.draftNote}>{d.supports}</span>
            </li>
          ))}
        </ul>
        <p className={styles.draftNote}>{draft.documents_note}</p>
      </details>

      <details className={styles.draftSection}>
        <summary>
          <span>Enter these yourself in IRIS</span>
          <span className={styles.draftWhere}>SAHARA doesn&apos;t collect them</span>
        </summary>
        <ul className={styles.draftDocs}>
          {draft.enter_yourself.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      </details>

      {draft.checks.length > 0 && (
        <div className={styles.notice}>
          <p className={styles.noticeTitle}>Check before filing</p>
          <ul>
            {draft.checks.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      )}
      <p className={styles.draftDisclaimer}>{draft.disclaimer}</p>
    </div>
  );
}
