"use client";

// The filing board, shown inside the chat once the questions are done.
//
// Left: the sections this person needs (from their yes / no answers), each with how much is filled.
// Right: the open section — the documents it needs, upload buttons where SAHARA can read the
// document in the browser, and the fields. "Check my board" sends the form to the backend, which
// checks it with tax-Calculations; whatever it says is still needed is marked on the board.

import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui";
import Link from "next/link";
import DocUpload from "./DocUpload";
import Field from "./Field";
import {
  amountSource,
  amountValue,
  assetsFromAnswers,
  blockVisible,
  fieldPaths,
  filledIn,
  getAt,
  groupOn,
  issueIndex,
  issuesFor,
  isOptional,
  listMin,
  pathKey,
  removeAt,
  sectionProgress,
  setAt,
  toPath,
  type Path,
} from "./draft";
import type { Reading } from "./readDoc";
import { sectionsFor, type Answers, type Block, type Issue, type FieldSpec, type ListBlock, type Obj, type SectionSpec } from "./spec";
import styles from "./board.module.css";

interface Props {
  answers: Answers;
  draft: Obj;
  onDraft: (draft: Obj) => void;
  /** What the backend said is missing at the last check (hidden once the user fills it in). */
  missing: Issue[];
  /** What the backend said is wrong at the last check. */
  errors: Issue[];
  warnings: Issue[];
  /** Has the user pressed Check at least once (then empty required fields are marked). */
  checked: boolean;
  busy: boolean;
  onCheck: () => void;
  /** A note shown under the title (e.g. figures filled in from Nisaab). */
  notice?: string;
  /** Nisaab's balanced wealth statement waiting in this browser, if there is one. */
  nisaab?: { sentAt: string } | null;
  onUseNisaab?: () => void;
}

export default function Board({ answers, draft, onDraft, missing, errors, warnings, checked, busy, onCheck, notice, nisaab, onUseNisaab }: Props) {
  const sections = useMemo(() => sectionsFor(answers), [answers]);
  const issues = [...missing.filter((i) => !filledIn(draft, i.field)), ...errors];
  // Open on the first section with something to fix (after a check), otherwise the first section.
  const [openId, setOpenId] = useState(() => (sections.find((s) => issuesFor(s, issues).length) ?? sections[0])?.id);
  // Changing section from far down a long one (Next at the bottom of Property) lands at the top of the new one,
  // not in the middle of it (audit 19 Dec 2026)
  const bodyRef = useRef<HTMLDivElement>(null);
  const goTo = (id: string) => {
    setOpenId(id);
    requestAnimationFrame(() => {
      const el = bodyRef.current;
      // (scroll-margin-top keeps it clear of the phone's sticky top bar)
      if (el && el.getBoundingClientRect().top < (parseFloat(getComputedStyle(el).scrollMarginTop) || 0)) el.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  };
  const open = sections.find((s) => s.id === openId) ?? sections[0];
  // One highlight slides to the open section in the rail
  const railRef = useRef<HTMLElement>(null);
  const gliderRef = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const place = () => {
      const rail = railRef.current, g = gliderRef.current;
      const on = rail?.querySelector<HTMLElement>('[aria-current="step"]');
      if (!rail || !g || !on) return;
      g.style.transform = `translate(${on.offsetLeft}px, ${on.offsetTop}px)`;
      g.style.width = `${on.offsetWidth}px`;
      g.style.height = `${on.offsetHeight}px`;
      if (rail.scrollWidth > rail.clientWidth) on.scrollIntoView({ block: "nearest", inline: "nearest" });
    };
    place();
    const ro = new ResizeObserver(place);
    if (railRef.current) ro.observe(railRef.current);
    return () => ro.disconnect();
  }, [open?.id, sections.length]);

  const progress = sections.map((s) => sectionProgress(s, draft, answers));
  const totals = progress.reduce((a, p) => ({ done: a.done + p.done, total: a.total + p.total }), { done: 0, total: 0 });
  const byField = issueIndex(issues);
  const shownFields = fieldPaths(sections, draft);
  const unplaced = issues.filter((i) => !shownFields.has(pathKey(toPath(i.field))));

  const set = (path: Path, value: unknown) => onDraft(setAt(draft, path, value));
  const openIndex = sections.findIndex((s) => s.id === open?.id);

  // ─────────────── documents ───────────────
  const readInto = (base: Path, reading: Reading, labelKey?: string) => {
    let next = draft;
    for (const [k, v] of Object.entries(reading.values)) next = setAt(next, [...base, k], v);
    if (labelKey && reading.label && !getAt(next, [...base, labelKey])) next = setAt(next, [...base, labelKey], reading.label);
    onDraft(next);
  };

  const action = (block: Extract<Block, { type: "action" }>) => {
    if (block.id === "nisaab") {
      return (
        <div className={styles.actionRow} key={block.id}>
          {nisaab && onUseNisaab ? (
            <button type="button" className={styles.ghostBtn} onClick={onUseNisaab}>
              Use my balanced wealth statement from Nisaab
            </button>
          ) : (
            <Link className={styles.ghostBtn} href="/dashboard/wealth?for=sahara">Balance it with Nisaab</Link>
          )}
          <p className={styles.actionNote}>
            {nisaab
              ? `Nisaab sent a balanced statement (${new Date(nisaab.sentAt).toLocaleString("en-PK")}). It fills your assets, debts and household spending below; anything you've typed stays.`
              : "Nisaab reads your bank statements, balances your wealth and sends it back here. Or fill it in below yourself."}
          </p>
        </div>
      );
    }
    if (block.id === "bank-statement") {
      return (
        <div className={styles.actionRow} key={block.id}>
          <DocUpload
            reader="bank-statement"
            label="Add a bank account from its statement"
            onRead={(r) => {
              const assets = ((getAt(draft, ["wealth", "assets"]) as Obj[]) ?? []).slice();
              assets.push({ head: "cash", description: r.label ? `${r.label} account` : "Bank account", ...r.values });
              onDraft(setAt(draft, ["wealth", "assets"], assets));
            }}
          />
          <p className={styles.actionNote}>One statement per account, for 1 July 2025 to 30 June 2026. Its opening and closing balances go in as a bank account below.</p>
        </div>
      );
    }
    if (block.id === "telecom-certificate") {
      // One certificate per operator (and per connection): each one read is added to the total.
      return (
        <div className={styles.actionRow} key={block.id}>
          <DocUpload
            reader="telecom-certificate"
            onRead={(r) => {
              const add = r.values.telecom_tax_paid as { value: number; source: { quote: string } } | undefined;
              if (!add) return;
              const current = getAt(draft, ["bills", "telecom_tax_paid"]);
              const before = amountValue(current);
              const quote = amountSource(current)?.quote;
              const total = Math.round(((before ?? 0) + add.value) * 100) / 100;
              const value = before === undefined || !quote
                ? add
                : { value: total, source: { kind: "document", document: "Mobile / internet tax certificates", quote: `${quote}; ${add.source.quote}` } };
              onDraft(setAt(draft, ["bills", "telecom_tax_paid"], value));
            }}
          />
          <p className={styles.actionNote}>Add one certificate per operator; each is added to the total below. A typed total is replaced by the first certificate.</p>
        </div>
      );
    }
    if (block.id === "bank-tax-certificate") {
      return (
        <div className={styles.actionRow} key={block.id}>
          <DocUpload
            reader="bank-tax-certificate"
            onRead={(r) => {
              let next = draft;
              const { zakat_deducted, ...profit } = r.values;
              if (Object.keys(profit).length) {
                next = setAt(next, ["other_income", "bank_profit"], { ...((getAt(next, ["other_income", "bank_profit"]) as Obj) ?? {}), ...profit });
              }
              if (zakat_deducted !== undefined && answers.zakat_donations_pension) {
                next = setAt(next, ["contributions", "zakat_deducted"], zakat_deducted);
              }
              onDraft(next);
            }}
          />
          <p className={styles.actionNote}>Fills in your bank profit and the tax on it{answers.zakat_donations_pension ? ", and the Zakat deducted" : ""}.</p>
        </div>
      );
    }
    const missing = assetsFromAnswers(draft);
    if (!missing.length) return null;
    return (
      <div className={styles.actionRow} key={block.id}>
        <button
          type="button"
          className={styles.ghostBtn}
          onClick={() => onDraft(setAt(draft, ["wealth", "assets"], [...((getAt(draft, ["wealth", "assets"]) as Obj[]) ?? []), ...missing]))}
        >
          Add my {missing.length === 1 ? "vehicle or property" : `${missing.length} vehicles and properties`} from the sections above
        </button>
      </div>
    );
  };

  // ─────────────── fields ───────────────
  const fields = (specs: FieldSpec[], base: Path, item: Obj) => (
    <div className={styles.fields}>
      {specs
        .filter((f) => !f.when || f.when(item))
        .map((f) => {
          const path = [...base, f.key];
          return (
            <Field
              key={pathKey(path)}
              field={{ ...f, optional: isOptional(f, answers) }}
              value={item[f.key]}
              onChange={(v) => set(path, v)}
              issues={byField.get(pathKey(path))}
              showEmpty={checked}
            />
          );
        })}
    </div>
  );

  const list = (block: ListBlock) => {
    const path = toPath(block.path);
    const items = (getAt(draft, path) as Obj[] | undefined) ?? [];
    const min = listMin(block, draft, answers);
    const max = block.max ? block.max(answers) : 50;
    const shown = items.length === 0 && min > 0 ? [{}] : items; // always show the first card when one is needed
    const listIssues = byField.get(pathKey(path)) ?? [];
    return (
      <div className={styles.list} key={block.path} data-list={block.path}>
        {block.title && <h4 className={styles.blockTitle}>{block.title}</h4>}
        {listIssues.map((i, n) => (
          <p key={n} className={styles.issue} role="alert">
            {i.message}
          </p>
        ))}
        {shown.length === 0 && block.empty && <p className={styles.emptyNote}>{block.empty}</p>}
        {shown.map((item, i) => (
          <div className={styles.item} key={i} data-item={i}>
            <div className={styles.itemHead}>
              <span className={styles.itemName}>
                {(typeof item.label === "string" && item.label) || (typeof item.description === "string" && item.description) || `${block.itemName} ${i + 1}`}
              </span>
              {block.reader && (
                <DocUpload reader={block.reader} onRead={(r) => readInto([...path, i], r, "label")} />
              )}
              {(items.length > min || (min === 0 && items.length > 0)) && i < items.length && (
                <button type="button" className={styles.removeBtn} onClick={() => onDraft(removeAt(draft, path, i))} aria-label={`Remove ${block.itemName.toLowerCase()} ${i + 1}`}>
                  Remove
                </button>
              )}
            </div>
            {fields(block.fields, [...path, i], item ?? {})}
            {byField.get(pathKey([...path, i]))?.map((iss, n) => (
              <p key={n} className={styles.issue} role="alert">
                {iss.message}
              </p>
            ))}
          </div>
        ))}
        {shown.length < max && (
          <button
            type="button"
            className={styles.addBtn}
            onClick={() => onDraft(setAt(draft, path, [...shown, block.newItem ? block.newItem() : {}]))}
          >
            + {shown.length === 0 ? block.addLabel : block.addLabel.replace(/^Add (a|an) /, "Add another ")}
          </button>
        )}
      </div>
    );
  };

  const block = (b: Block) => {
    if (b.type === "action") return action(b);
    if (!blockVisible(b, draft)) return null;
    if (b.type === "list") return list(b);
    const path = toPath(b.path);
    if (b.toggle) {
      const on = groupOn(b, draft);
      return (
        <div className={`${styles.toggleGroup} ${on ? styles.toggleGroupOn : ""}`} key={b.toggle.path} data-group={b.toggle.path}>
          <label className={styles.toggle}>
            <input
              type="checkbox"
              checked={on}
              onChange={(e) => set(toPath(b.toggle!.path), e.target.checked ? b.toggle!.empty : undefined)}
            />
            <span>{b.toggle.label}</span>
          </label>
          {on && fields(b.fields, path, (getAt(draft, path) as Obj) ?? {})}
        </div>
      );
    }
    return (
      <div className={styles.group} key={b.path || "top"} data-group={b.path || "top"}>
        {b.title && <h4 className={styles.blockTitle}>{b.title}</h4>}
        {b.note && <p className={styles.actionNote}>{b.note}</p>}
        {fields(b.fields, path, ((path.length ? getAt(draft, path) : draft) as Obj) ?? {})}
      </div>
    );
  };

  const sectionIssues = (s: SectionSpec) => issuesFor(s, issues);
  const sectionWarnings = open ? issuesFor(open, warnings) : [];
  const generalIssues = open ? sectionIssues(open).filter((i) => unplaced.includes(i)) : [];

  if (!open) return null;

  return (
    <section className={styles.board} aria-label="Your filing board">
      <header className={styles.boardHead}>
        <div>
          <h3 className={styles.boardTitle}>Your filing board</h3>
          <p className={styles.boardSub}>
            {`${totals.done} of ${totals.total} details filled. Documents go to SAHARA's own reader for one reading and are never stored.`}
          </p>
        </div>
        <div className={styles.meter} role="progressbar" aria-valuemin={0} aria-valuemax={totals.total} aria-valuenow={totals.done}>
          <span style={{ width: `${totals.total ? (100 * totals.done) / totals.total : 0}%` }} />
        </div>
      </header>
      {notice && <p className={styles.notice}>{notice}</p>}

      <div className={styles.boardBody} ref={bodyRef}>
        <nav ref={railRef} className={styles.rail} aria-label="Board sections">
          <span ref={gliderRef} className={styles.railGlider} aria-hidden />
          {sections.map((s, i) => {
            const p = progress[i];
            const n = sectionIssues(s).length;
            const complete = p.total > 0 && p.done >= p.total && n === 0;
            return (
              <button
                type="button"
                key={s.id}
                className={`${styles.railItem} ${s.id === open.id ? styles.railItemOn : ""}`}
                aria-current={s.id === open.id ? "step" : undefined}
                onClick={() => goTo(s.id)}
              >
                <span className={`${styles.railMark} ${complete ? styles.railDone : n ? styles.railFlag : ""}`} aria-hidden>
                  {complete ? (
                    <svg width="12" height="12" viewBox="0 0 12 12">
                      <path d="M2.5 6.2 5 8.5l4.5-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  ) : n ? (
                    "!"
                  ) : null}
                </span>
                <span className={styles.railText}>
                  <span className={styles.railTitle}>{s.title}</span>
                  <span className={styles.railCount}>
                    {n ? `${n} to fix` : `${p.done} / ${p.total}`}
                  </span>
                </span>
              </button>
            );
          })}
        </nav>

        <div className={styles.panel} key={open.id}>
          <div className={styles.panelHead} key={open.id}>
            <h4 className={styles.panelTitle}>{open.title}</h4>
            <p className={styles.panelIntro}>{open.intro}</p>
          </div>

          {open.docs.length > 0 && (
            <div className={styles.docs}>
              <p className={styles.docsTitle}>Documents for this section</p>
              <ul>
                {open.docs.map((d) => (
                  <li key={d.name}>
                    <span className={styles.docName}>{d.name}</span>
                    <span className={styles.docWhy}>{d.why}</span>
                    {d.reader && <span className={styles.docReadable}>SAHARA can read this</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {generalIssues.map((i, n) => (
            <p key={n} className={styles.issueBanner} role="alert">
              {i.message}
            </p>
          ))}
          {sectionWarnings.map((w, n) => (
            <p key={n} className={styles.warnBanner}>
              {w.message}
            </p>
          ))}

          {open.blocks.map(block)}

          <div className={styles.panelNav}>
            {openIndex > 0 && (
              <button type="button" className={styles.ghostBtn} onClick={() => goTo(sections[openIndex - 1].id)}>
                Back: {sections[openIndex - 1].title}
              </button>
            )}
            {openIndex < sections.length - 1 && (
              <button type="button" className={styles.ghostBtn} onClick={() => goTo(sections[openIndex + 1].id)}>
                Next: {sections[openIndex + 1].title}
              </button>
            )}
          </div>
        </div>
      </div>

      <footer className={styles.boardFoot}>
        <p className={styles.footNote}>
          {totals.done < totals.total
            ? "You can check at any time. SAHARA will tell you what's still missing."
            : "Everything's filled in. Check it and SAHARA will show you a summary to confirm."}
        </p>
        <Button size="lg" onClick={onCheck} busy={busy} busyLabel="Checking…">Check my board</Button>
      </footer>
    </section>
  );
}
