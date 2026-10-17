// FILE: frontend/app/dashboard/wealth/page.tsx | WEALTH STATEMENT PAGE (Nisaab)
"use client";

// Nisaab, the wealth statement advisor.
//
// The user uploads the statements of all their bank accounts. Every transaction is read and sorted
// here in the browser; the user explains the highlighted ones and adds what they own outside the bank.
// After every change the totals (never the files, never account numbers) go to the backend
// (POST /message, kind = "wealth"), where tax-Calculations works out the gap and Nisaab explains
// it, citing the law. Once it balances, "Use in my return" saves the figures for the filing board.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import ReactMarkdown from "react-markdown";
import { supabase } from "@/lib/supabaseClient";
import Link from "next/link";
import type { MessageResponse, WealthCheck, WealthFinding } from "@/lib/agent/types";
import { readDocumentText } from "@/lib/intake/extract/readText";
import {
  CATEGORY_LABELS,
  IN_CATEGORIES,
  OUT_CATEGORIES,
  needsReview,
  pairOwnTransfers,
  readStatement,
  recategorize,
  redactDescription,
  totalsByCategory,
  type Category,
  type Transaction,
} from "@/lib/wealth/transactions";
import { emptyWorkspace, loadWorkspace, resetWorkspace, saveWorkspace, type ItemRow, type WealthWorkspace } from "@/lib/wealth/store";
import styles from "./wealth.module.css";

const ASSET_HEADS: [string, string][] = [
  ["property", "Property"],
  ["motor_vehicle", "Motor vehicle"],
  ["precious_possession", "Gold / jewellery"],
  ["investment", "Investment (shares, funds, certificates, prize bonds, loans given)"],
  ["cash", "Cash in hand"],
  ["household_effects", "Household effects"],
  ["personal_items", "Personal items"],
  ["equipment", "Equipment"],
  ["animal", "Animal"],
  ["in_others_name", "In spouse's / children's name"],
  ["other", "Any other asset"],
];
const LIABILITY_HEADS: [string, string][] = [
  ["loan", "Loan / borrowing"],
  ["mortgage", "Mortgage"],
  ["payable", "Credit card / payable"],
  ["advance_received", "Advance received"],
];
const CHECK_DELAY_MS = 700;

function greeting() {
  return {
    role: "john" as const,
    at: new Date().toISOString(),
    text:
      "Hi, I'm **Nisaab**, your wealth statement advisor. Upload the statements of **all** your bank accounts " +
      "for 1 July 2025 to 30 June 2026 (JazzCash and Easypaisa too). I'll read every transaction here in your " +
      "browser, sort them, and show you exactly what's needed to make your wealth statement balance.",
  };
}

const rs = (n: number) => `Rs ${Math.round(n).toLocaleString("en-US")}`;
const newId = () => Math.random().toString(36).slice(2, 10);

function num(s: string): number | undefined {
  const c = s.replace(/[,\s]|rs\.?/gi, "");
  return c === "" || isNaN(Number(c)) ? undefined : Number(c);
}

function AmountBox({ value, onChange, label }: { value?: number; onChange: (v?: number) => void; label: string }) {
  const [text, setText] = useState<string | null>(null);
  const shown = text ?? (value === undefined ? "" : value.toLocaleString("en-US"));
  return (
    <input
      aria-label={label}
      className={styles.amount}
      inputMode="decimal"
      placeholder="0"
      value={shown}
      onFocus={() => setText(shown)}
      onChange={(e) => {
        setText(e.target.value);
        onChange(num(e.target.value));
      }}
      onBlur={() => setText(null)}
    />
  );
}

/** The figures sent to the backend: totals and the rows to explain, with account numbers removed. */
function workspacePayload(ws: WealthWorkspace) {
  const review = needsReview(ws.statements);
  const all = ws.statements.flatMap((s) => s.transactions);
  const large = all.filter((t) => t.amount >= 300_000 && !review.includes(t));
  return {
    accounts: ws.statements.map((s) => ({ name: s.account, opening: s.opening, closing: s.closing })),
    assets: ws.assets
      .filter((a) => a.opening !== undefined || a.closing !== undefined)
      .map((a) => ({
        head: a.head,
        description: a.description,
        opening: a.opening ?? 0,
        closing: a.closing ?? 0,
        ...(a.soldFor !== undefined ? { sold_for: a.soldFor } : {}),
      })),
    liabilities: ws.liabilities.map((x) => ({ head: x.head, description: x.description, opening: x.opening ?? 0, closing: x.closing ?? 0 })),
    totals: totalsByCategory(ws.statements),
    review: [...review, ...large].map((t) => ({
      id: t.id,
      date: t.date,
      description: redactDescription(t.description),
      amount: t.amount,
      direction: t.direction,
      category: t.category === "own_transfer" && !t.pairId ? "own_transfer" : t.category,
      flag: t.flag ?? null,
    })),
    telecom_tax: ws.telecomTax ?? 0,
    electricity_tax: ws.electricityTax ?? 0,
  };
}

function CategorySelect({ t, onChange }: { t: Transaction; onChange: (c: Category) => void }) {
  const options = t.direction === "in" ? IN_CATEGORIES : OUT_CATEGORIES;
  return (
    <select
      className={`${styles.select} ${t.category.startsWith("unexplained") ? styles.selectFlag : ""}`}
      value={t.category}
      aria-label={`What was ${rs(t.amount)} on ${t.date}?`}
      onChange={(e) => onChange(e.target.value as Category)}
    >
      {options.map((c) => (
        <option key={c} value={c}>
          {CATEGORY_LABELS[c]}
        </option>
      ))}
    </select>
  );
}

function TxnRow({ t, onChange, highlight }: { t: Transaction; onChange: (c: Category) => void; highlight?: boolean }) {
  return (
    <tr className={highlight ? styles.rowFlag : undefined} id={`txn-${t.id}`}>
      <td className={styles.tdDate}>{t.date.split("-").reverse().join("-")}</td>
      <td>
        {t.description}
        <span className={styles.tdAccount}>{t.account}</span>
        {t.flag && <span className={styles.flagText}>{t.flag}</span>}
      </td>
      <td className={`${styles.tdAmount} ${t.direction === "in" ? styles.in : styles.out}`}>
        {t.direction === "in" ? "+" : "−"}
        {t.amount.toLocaleString("en-US")}
      </td>
      <td>
        <CategorySelect t={t} onChange={onChange} />
      </td>
    </tr>
  );
}

function FindingCard({ f, onJump }: { f: WealthFinding; onJump: (id: string) => void }) {
  return (
    <div className={`${styles.finding} ${f.severity === "fix" ? styles.findingFix : f.severity === "tip" ? styles.findingTip : ""}`}>
      <p className={styles.findingTitle}>{f.title}</p>
      <p className={styles.findingDetail}>{f.detail}</p>
      {f.txn_ids.length > 0 && (
        <button type="button" className={styles.linkBtn} onClick={() => onJump(f.txn_ids[0])}>
          Show the {f.txn_ids.length} highlighted transaction{f.txn_ids.length === 1 ? "" : "s"}
        </button>
      )}
      {f.sections.length > 0 && (
        <p className={styles.law}>
          {f.sections.map((s) => (
            <span key={s.section} className={styles.lawChip} title={s.why}>
              s.{s.section}: {s.why}
            </span>
          ))}
        </p>
      )}
      {f.law?.map((l, i) =>
        l.excerpt ? (
          <details key={i} className={styles.lawText}>
            <summary>The law: section {l.section_id}</summary>
            <p>{l.excerpt}</p>
          </details>
        ) : null
      )}
    </div>
  );
}

export default function WealthPage() {
  const router = useRouter();
  const [ws, setWs] = useState<WealthWorkspace | null>(null);
  const [check, setCheck] = useState<WealthCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [input, setInput] = useState("");
  const [talking, setTalking] = useState(false);
  const [reading, setReading] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [saved, setSaved] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const checkTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const chatEnd = useRef<HTMLDivElement>(null);

  // sign-in, then the saved workspace
  useEffect(() => {
    (async () => {
      const { data } = await supabase.auth.getUser();
      if (!data.user) return router.push("/auth/login");
      let saved: WealthWorkspace;
      try {
        saved = await loadWorkspace(data.user.id);
      } catch {
        saved = emptyWorkspace(data.user.id);
      }
      if (!saved.chat.length) saved.chat = [greeting()];
      setWs(saved);
    })();
  }, [router]);

  useEffect(() => {
    chatEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [ws?.chat.length, talking]);

  const post = useCallback(async (w: WealthWorkspace, text: string, quiet: boolean) => {
    const res = await fetch("/api/message", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: "wealth", text, wealth: workspacePayload(w), state: quiet ? { quiet: true } : {} }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Nisaab couldn't check this right now.");
    return data as MessageResponse;
  }, []);

  // Re-check quietly whenever the figures change.
  const update = useCallback(
    (next: WealthWorkspace) => {
      setWs(next);
      setSaved(false);
      saveWorkspace(next).catch(() => {});
      if (checkTimer.current) clearTimeout(checkTimer.current);
      if (!next.statements.length && !next.assets.length) return setCheck(null);
      checkTimer.current = setTimeout(async () => {
        setChecking(true);
        try {
          const r = await post(next, "", true);
          setCheck(r.wealth ?? null);
        } catch {
          /* the meter keeps its last value */
        } finally {
          setChecking(false);
        }
      }, CHECK_DELAY_MS);
    },
    [post]
  );

  async function ask(text: string, base?: WealthWorkspace) {
    const from = base ?? ws;
    if (!from || talking) return;
    const withUser: WealthWorkspace = text
      ? { ...from, chat: [...from.chat, { role: "user", text, at: new Date().toISOString() }] }
      : from;
    setWs(withUser);
    setInput("");
    setTalking(true);
    let reply: string;
    try {
      const r = await post(withUser, text, false);
      if (r.wealth) setCheck(r.wealth);
      reply = r.reply;
    } catch (e) {
      reply = e instanceof Error ? e.message : "Something went wrong.";
    }
    const next = { ...withUser, chat: [...withUser.chat, { role: "john" as const, text: reply, at: new Date().toISOString() }] };
    setWs(next);
    saveWorkspace(next).catch(() => {});
    setTalking(false);
  }

  async function addFiles(files: FileList) {
    if (!ws) return;
    let statements = [...ws.statements];
    for (const file of Array.from(files)) {
      setReading(`Reading ${file.name}…`);
      try {
        const { text } = await readDocumentText(file, (m) => setReading(`${file.name}: ${m}`));
        const st = readStatement(text, file.name);
        statements.push(st);
      } catch (e) {
        setReading(`${file.name}: ${e instanceof Error ? e.message : "couldn't be read"}`);
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
    statements = pairOwnTransfers(statements);
    setReading(null);
    const next = { ...ws, statements };
    update(next);
    const n = statements.reduce((a, s) => a + s.transactions.length, 0);
    const flagged = needsReview(statements).length;
    await ask(
      `I've uploaded ${statements.length} statement${statements.length === 1 ? "" : "s"} (${n} transactions). ${flagged} need explaining. What should I do next?`,
      next
    );
  }

  const highlighted = useMemo(() => new Set((check?.findings ?? []).flatMap((f) => f.txn_ids)), [check]);
  if (!ws) return <div className={styles.loading}>Loading</div>;

  const all = ws.statements.flatMap((s) => s.transactions).sort((a, b) => a.date.localeCompare(b.date));
  const review = needsReview(ws.statements);
  const setCat = (id: string, c: Category) => update({ ...ws, statements: recategorize(ws.statements, id, c) });
  const jump = (id: string) => {
    setShowAll(true);
    setTimeout(() => document.getElementById(`txn-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
  };
  const setItems = (key: "assets" | "liabilities", items: ItemRow[]) => update({ ...ws, [key]: items });
  const status = check?.status;
  const statusText =
    status === "balanced"
      ? "Balanced"
      : status === "needs_explaining"
        ? `${review.length} to explain`
        : check
          ? `${rs(Math.abs(check.gap))} off`
          : "Not checked yet";

  function itemsEditor(key: "assets" | "liabilities") {
    const items = ws![key];
    const heads = key === "assets" ? ASSET_HEADS : LIABILITY_HEADS;
    const change = (id: string, patch: Partial<ItemRow>) => setItems(key, items.map((i) => (i.id === id ? { ...i, ...patch } : i)));
    return (
      <div className={styles.items}>
        {items.map((it) => (
          <div className={styles.itemRow} key={it.id}>
            <select className={styles.select} aria-label="Kind" value={it.head} onChange={(e) => change(it.id, { head: e.target.value })}>
              {heads.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
            <input
              className={styles.text}
              aria-label="Description"
              placeholder="Description"
              value={it.description}
              onChange={(e) => change(it.id, { description: e.target.value })}
            />
            <AmountBox label="On 30 June 2025" value={it.opening} onChange={(v) => change(it.id, { opening: v })} />
            <AmountBox label="On 30 June 2026" value={it.closing} onChange={(v) => change(it.id, { closing: v })} />
            {key === "assets" && (
              <AmountBox label="Sold for (if sold this year)" value={it.soldFor} onChange={(v) => change(it.id, { soldFor: v })} />
            )}
            <button type="button" className={styles.removeBtn} onClick={() => setItems(key, items.filter((i) => i.id !== it.id))}>
              Remove
            </button>
          </div>
        ))}
        <button
          type="button"
          className={styles.addBtn}
          onClick={() => setItems(key, [...items, { id: newId(), head: heads[0][0], description: "" }])}
        >
          + {key === "assets" ? "Add something you own" : "Add a loan or amount you owe"}
        </button>
      </div>
    );
  }

  return (
    <div className={styles.page}>
      <header className={styles.topbar}>
        <Link href="/dashboard" className={styles.homeLink} aria-label="Back to dashboard">
  <img src="/sahara-mark.svg" alt="" width={30} height={30} />
  <span>SAHARA</span>
</Link>
<span className={styles.divider} aria-hidden="true" />
        <div className={styles.who}>
          <span className={styles.jd} aria-hidden>
            N
          </span>
          <div>
            <p className={styles.name}>Nisaab</p>
            <p className={styles.role}>Wealth statement advisor · tax year 2026</p>
          </div>
        </div>
        <button
          type="button"
          className={`${styles.resetBtn} ${confirmReset ? styles.resetConfirm : ""}`}
          onClick={async () => {
            if (!confirmReset) {
              setConfirmReset(true);
              setTimeout(() => setConfirmReset(false), 4000);
              return;
            }
            if (checkTimer.current) clearTimeout(checkTimer.current);
            const fresh = await resetWorkspace(ws.userId);
            fresh.chat = [greeting()];
            await saveWorkspace(fresh);
            setWs(fresh);
            setCheck(null);
            setSaved(false);
            setShowAll(false);
            setConfirmReset(false);
          }}
        >
          {confirmReset ? "Click again to erase everything" : "Start over"}
        </button>
        <span className={`${styles.pill} ${status === "balanced" ? styles.pillOk : check ? styles.pillWarn : ""}`}>
          {checking ? "Checking…" : statusText}
        </span>
        <Link href="/dashboard" className={styles.dashLink}>Dashboard</Link>
      </header>

      <div className={styles.layout}>
        {/* ── chat ── */}
        <section className={styles.chat} aria-label="Chat with Nisaab">
          <div className={styles.messages}>
            {ws.chat.map((m, i) => (
              <div key={i} className={m.role === "user" ? styles.userMsg : styles.johnMsg}>
                {m.role === "john" && (
                  <span className={styles.jdSmall} aria-hidden>
                    N
                  </span>
                )}
                <div className={m.role === "user" ? styles.userBubble : styles.johnText}>
                  {m.role === "john" ? <ReactMarkdown>{m.text}</ReactMarkdown> : m.text}
                </div>
              </div>
            ))}
            {talking && <div className={styles.typing}>Nisaab is looking…</div>}
            <div ref={chatEnd} />
          </div>
          <form
            className={styles.composer}
            onSubmit={(e) => {
              e.preventDefault();
              if (input.trim()) ask(input.trim());
            }}
          >
            <textarea
              rows={2}
              value={input}
              placeholder="Ask Nisaab, e.g. “what do I do about the Rs 500,000 from my father?”"
              aria-label="Message Nisaab"
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (input.trim()) ask(input.trim());
                }
              }}
            />
            <button type="submit" disabled={talking || !input.trim()}>
              Send
            </button>
          </form>
        </section>

        {/* ── workspace ── */}
        <main className={styles.work}>
          {/* balance meter */}
          <section className={`${styles.meter} ${status === "balanced" ? styles.meterOk : ""}`}>
            {check ? (
              <>
                <div className={styles.meterHead}>
                  <div>
                    <p className={styles.meterLabel}>
                      {status === "balanced"
                        ? "Your wealth statement balances"
                        : status === "needs_explaining"
                          ? "Money that still needs explaining"
                          : "The wealth statement is off by"}
                    </p>
                    <p className={styles.meterFigure}>
                      {status === "balanced"
                        ? rs(check.declared_closing)
                        : status === "needs_explaining"
                          ? rs(check.unexplained_in + check.unexplained_out)
                          : rs(Math.abs(check.gap))}
                    </p>
                  </div>
                  {status === "balanced" && (
                    <button
                      type="button"
                      className={styles.useBtn}
                      onClick={async () => {
                        const next = { ...ws, handover: { ...check.handover!, savedAt: new Date().toISOString() }, usedForReturn: true };
                        await saveWorkspace(next);
                        setWs(next);
                        setSaved(true);
                      }}
                    >
                      Use in my return
                    </button>
                  )}
                </div>
                {saved && (
                  <p className={styles.savedNote}>
                    Saved. When you file, your wealth statement and the Zakat, donations and gifts found here are filled in for you.{" "}
                    <a href="/dashboard/chat">Start filing</a>
                  </p>
                )}
                <dl className={styles.flows}>
                  <div>
                    <dt>Net assets, 30 June 2025</dt>
                    <dd>{rs(check.opening_net_assets)}</dd>
                  </div>
                  {Object.entries(check.inflows).map(([k, v]) => (
                    <div key={k}>
                      <dt>+ {k}</dt>
                      <dd>{rs(v)}</dd>
                    </div>
                  ))}
                  {Object.entries(check.outflows).map(([k, v]) => (
                    <div key={k}>
                      <dt>− {k}</dt>
                      <dd>{rs(v)}</dd>
                    </div>
                  ))}
                  <div className={styles.flowTotal}>
                    <dt>Should be on 30 June 2026</dt>
                    <dd>{rs(check.expected_closing)}</dd>
                  </div>
                  <div className={styles.flowTotal}>
                    <dt>You have on 30 June 2026</dt>
                    <dd>{rs(check.declared_closing)}</dd>
                  </div>
                </dl>
              </>
            ) : (
              <p className={styles.meterEmpty}>Upload your bank statements to start. Nothing leaves your browser except totals.</p>
            )}
          </section>

          {/* statements */}
          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h2>Bank statements</h2>
              <button type="button" className={styles.primary} onClick={() => fileInput.current?.click()} disabled={!!reading}>
                Upload statements
              </button>
              <input
                ref={fileInput}
                type="file"
                multiple
                hidden
                accept=".pdf,image/*,.xlsx,.xls,.csv"
                onChange={(e) => {
                  if (e.target.files?.length) addFiles(e.target.files);
                  e.target.value = "";
                }}
              />
            </div>
            {reading && <p className={styles.note}>{reading}</p>}
            {ws.statements.length === 0 ? (
              <p className={styles.note}>One statement per account, for 1 July 2025 to 30 June 2026. PDFs from your bank app work best.</p>
            ) : (
              <ul className={styles.statements}>
                {ws.statements.map((s) => (
                  <li key={s.id}>
                    <div>
                      <strong>{s.account}</strong>
                      <span className={styles.note}>
                        {s.transactions.length} transactions · {rs(s.opening)} → {rs(s.closing)}
                      </span>
                      {s.warnings.map((w) => (
                        <span key={w} className={styles.warn}>
                          {w}
                        </span>
                      ))}
                    </div>
                    <button
                      type="button"
                      className={styles.removeBtn}
                      onClick={() => update({ ...ws, statements: pairOwnTransfers(ws.statements.filter((x) => x.id !== s.id)) })}
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* to explain */}
          {review.length > 0 && (
            <section className={`${styles.card} ${styles.cardFlag}`}>
              <h2>Explain these {review.length} transactions</h2>
              <p className={styles.note}>Choose what each one was. Money in or out that isn&apos;t explained can be taxed as income.</p>
              <table className={styles.table}>
                <tbody>
                  {review.map((t) => (
                    <TxnRow key={t.id} t={t} highlight onChange={(c) => setCat(t.id, c)} />
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {/* findings and tips */}
          {check && (check.findings.length > 0 || check.tips.length > 0) && (
            <section className={styles.card}>
              <h2>What Nisaab found</h2>
              {check.findings.map((f, i) => (
                <FindingCard key={i} f={f} onJump={jump} />
              ))}
              {check.tips.length > 0 && <h3 className={styles.subhead}>Legal ways to pay less tax</h3>}
              {check.tips.map((f, i) => (
                <FindingCard key={`t${i}`} f={f} onJump={jump} />
              ))}
            </section>
          )}

          {/* other assets and liabilities */}
          <section className={styles.card}>
            <h2>What you own outside the bank</h2>
            <p className={styles.note}>
              At what you paid, on 30 June 2025 and 30 June 2026: property, car, gold, investments, cash at home. 0 if you didn&apos;t have it then.
            </p>
            {itemsEditor("assets")}
            <h2 className={styles.mt}>What you owe</h2>
            {itemsEditor("liabilities")}
          </section>

          <section className={styles.card}>
            <h2>Tax inside your bills</h2>
            <p className={styles.note}>
              From your mobile operator&apos;s tax certificate and your electricity bills. It&apos;s counted as tax paid, so it&apos;s taken out of those expenses.
            </p>
            <div className={styles.billRow}>
              <label>
                Phone and internet (s.236)
                <AmountBox label="Phone and internet tax" value={ws.telecomTax} onChange={(v) => update({ ...ws, telecomTax: v })} />
              </label>
              <label>
                Electricity (s.235)
                <AmountBox label="Electricity tax" value={ws.electricityTax} onChange={(v) => update({ ...ws, electricityTax: v })} />
              </label>
            </div>
          </section>

          {all.length > 0 && (
            <section className={styles.card}>
              <div className={styles.cardHead}>
                <h2>All transactions ({all.length})</h2>
                <button type="button" className={styles.linkBtn} onClick={() => setShowAll(!showAll)}>
                  {showAll ? "Hide" : "Show all"}
                </button>
              </div>
              {showAll && (
                <table className={styles.table}>
                  <tbody>
                    {all.map((t) => (
                      <TxnRow key={t.id} t={t} highlight={highlighted.has(t.id)} onChange={(c) => setCat(t.id, c)} />
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
