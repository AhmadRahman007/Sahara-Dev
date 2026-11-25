"""Stage 2: parse the Income Tax Ordinance pages (stored by stage 1) into provisions and footnotes. No LLM.

Reads   page + span rows for one doc_id
Writes  line       every visual line: zone (body / header / page_number / footnote) and owning provision
        provision  front matter, chapters, parts, sections, subsections, schedules, schedule parts
        footnote   marker, text, action, amending instrument, the provision it belongs to
        build_run / build_issue, and reports/02_parse_<doc>.json (+ an inventory draft to review)

Checks (each problem becomes a build_issue; see README for the full list):
  - heading-shaped lines that were not accepted as sections (stray line or missed heading)
  - gaps in section numbers that no "Section N omitted" footnote explains
  - running page header ("Chapter III – ...") vs the chapter the section is under in the body
  - every footnote marker in the text has a footnote on the same page, and every footnote has a marker
  - duplicate ids, part/schedule gaps, unbalanced [ ], unusually long or short sections
  - golden headings (checks/golden_<doc>.csv) and, once reviewed, the full inventory (checks/inventory_<doc>.csv)
Inside the salaried scope (checks/scope_salaried.csv) these are ERRORs and fail the run; outside it, WARNs.

Usage (from DRAG/sqlite_build/):
  python 02_parse_sections.py --doc-id ITO2001 --sample ITO/s149,ITO/s12
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import db
import parse_lib as P

STAGE = "02_parse_sections"
FORM_PAGE_CODES = ("superseded_text_in_body", "quoted_text_in_body", "quoted_text_missing")
CHECKS = db.HERE / "checks"


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:  # -sig: Excel's "CSV UTF-8" starts with a BOM
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(fh) if (r.get("prov_id") or "").strip()]


def schedule_parts_by_header(header_by_page: dict[int, str]) -> dict[str, int]:
    """First pdf page of each schedule part named in the running header ("PART-IX  FIRST SCHEDULE")."""
    first: dict[str, int] = {}
    for p, h in sorted(header_by_page.items()):
        m = re.match(r"PART\s*-\s*([IVXL]+)\s+(FIRST|SECOND|THIRD)\s+SCHEDULE", h or "")
        if m:
            first.setdefault(f"{m.group(2)}/{m.group(1)}", p)
    return first


def load_lines(conn, doc_id: str, prefix: str = "ITO"):
    pages = conn.execute("SELECT pdf_page, printed_page, height FROM page WHERE doc_id = ? ORDER BY pdf_page", (doc_id,)).fetchall()
    if not pages:
        sys.exit(f"No pages for {doc_id}: run 01_extract_pages.py first.")
    spans = defaultdict(list)
    for row in conn.execute(
            "SELECT pdf_page, block_no, line_no, x0, y0, x1, y1, size, flags, font, text FROM span WHERE doc_id = ? ORDER BY pdf_page, span_no",
            (doc_id,)):
        spans[row[0]].append(dict(zip(("block_no", "line_no", "x0", "y0", "x1", "y1", "size", "flags", "font", "text"), row[1:])))
    lines_by_page = {p: P.build_page_lines(p, spans[p]) for p, _, _ in pages}
    body_size = P.body_font_size([l for ls in lines_by_page.values() for l in ls])
    header_by_page, verdicts, had_notes = {}, {}, False
    for p, printed, height in pages:
        h, verdicts[p] = P.classify_page(lines_by_page[p], height, printed, body_size, had_notes, P.profile_for(prefix))
        if h:
            header_by_page[p] = h
        had_notes = any(l.zone == "footnote" for l in lines_by_page[p])
    # Rules: the cover and the table of contents (pp.1-12, no arabic page number) list every chapter and rule;
    # parsed as law they gave duplicate chapters and rules (run 24). They stay in the page table, zone "front".
    if P.profile_for(prefix).front_until_numbered:
        first = next((p for p, printed, _ in pages if printed and str(printed).isdigit()), None)
        for p, _, _ in pages:
            if first is not None and p < first:
                for l in lines_by_page[p]:
                    l.zone = "front"
                header_by_page.pop(p, None)
                verdicts[p] = ("front", "cover or table of contents: not parsed")
    return pages, lines_by_page, body_size, header_by_page, verdicts


def heads(texts) -> list[str]:
    return [" ".join(t.split())[:60] for t in texts]


def previous_baseline(conn, doc_id: str, run_id: int):
    """Per-page footnote heads of the previous stage-2 run: from page_stats, or (first time) from the footnote
    table, which still holds the previous run's result at this point."""
    prev = conn.execute("SELECT MAX(run_id) FROM page_stats WHERE doc_id = ? AND run_id < ?", (doc_id, run_id)).fetchone()[0]
    if prev:
        return prev, {p: json.loads(h) for p, h in conn.execute(
            "SELECT pdf_page, footnote_heads FROM page_stats WHERE run_id = ? AND doc_id = ?", (prev, doc_id))}
    rows = conn.execute("SELECT pdf_page, text FROM footnote WHERE doc_id = ? ORDER BY pdf_page, CAST(marker AS INTEGER)", (doc_id,)).fetchall()
    if not rows:
        return None, {}
    base = defaultdict(list)
    for p, text in rows:
        base[p] += heads([text])
    return "previous footnote table", dict(base)


def check_footnote_regression(base: dict, notes, page_nums) -> list:
    """A page may not have fewer footnotes than in the previous run unless every lost footnote's opening text is
    still inside a footnote of that page or the page before (merged into another footnote, not lost)."""
    cur = defaultdict(list)
    for f in notes:
        cur[f.page].append(f)
    issues = []
    for p in page_nums:
        before, now = base.get(p, []), cur.get(p, [])
        if len(now) >= len(before):
            continue
        now_heads = set(heads(f.text for f in now))
        pool = " ".join(" ".join(f.text.split()) for f in cur.get(p, []) + cur.get(p - 1, []))
        lost = [h for h in before if h not in now_heads and h[:40] not in pool]
        if lost:
            issues.append(P.Issue("ERROR", "footnote_count_dropped",
                                  f"{len(before)} footnotes in the previous run, {len(now)} now; not found anywhere: '{lost[0]}'"
                                  + (f" and {len(lost) - 1} more" if len(lost) > 1 else ""), p, object_id=f"p{p}"))
        else:
            issues.append(P.Issue("INFO", "footnote_count_dropped_explained",
                                  f"{len(before)} -> {len(now)} footnotes; the text of each one no longer separate is inside another footnote",
                                  p, object_id=f"p{p}"))
    return issues


def scope_pages(provs, scope_ids: set[str]) -> set[int]:
    """Pages covered by in-scope provisions and everything under them."""
    children = defaultdict(list)
    for p in provs:
        children[p.parent_id].append(p)
    pages, stack = set(), [p for p in provs if p.prov_id in scope_ids]
    while stack:
        p = stack.pop()
        pages |= {l.page for l in p.lines}
        stack += children[p.prov_id]
    return pages


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc-id", required=True)
    ap.add_argument("--db", type=Path, default=db.DEFAULT_DB)
    ap.add_argument("--prefix", default="ITO", help="prov_id prefix (ITO for the Ordinance)")
    ap.add_argument("--sample", default="", help="comma-separated prov_ids to print")
    ap.add_argument("--checks-dir", type=Path, default=CHECKS)
    ap.add_argument("--dump-pages", default="",
                    help="comma-separated pdf pages: print every line with its zone, x, y and font size (for tuning)")
    args = ap.parse_args()

    conn = db.connect(args.db)
    if not conn.execute("SELECT 1 FROM source_doc WHERE doc_id = ?", (args.doc_id,)).fetchone():
        sys.exit(f"{args.doc_id} is not in the database: run 01_extract_pages.py first.")
    run_id = db.start_run(conn, STAGE, {k: str(v) for k, v in vars(args).items()})

    pages, lines_by_page, body_size, header_by_page, verdicts = load_lines(conn, args.doc_id, args.prefix)
    baseline_from, baseline = previous_baseline(conn, args.doc_id, run_id)
    sections_before = {r[0] for r in conn.execute("SELECT prov_id FROM provision WHERE doc_id = ? AND kind = 'section'", (args.doc_id,))}
    page_nums = [p for p, _, _ in pages]
    printed = {p: pr for p, pr, _ in pages}

    notes, issues, fn_parse_stats = P.parse_footnotes(lines_by_page)
    res = P.parse_structure(lines_by_page, args.prefix, notes)
    issues += res.issues
    P.attach_footnotes(notes, res.body)
    provs = res.provisions

    fn_issues, fn_stats = P.check_footnotes(res.body, notes, page_nums)
    issues += fn_issues
    issues += P.check_rejected(res.rejected, res.body)
    gap_issues = P.check_gaps(provs, notes, P.profile_for(args.prefix).unit)
    front = [l for pg in sorted(lines_by_page) for l in lines_by_page[pg] if l.zone == "front" and l.text.strip()]
    issues += P.check_toc(provs, front, gap_issues)
    issues += gap_issues
    issues += P.check_running_header(provs, header_by_page)
    part_issues = P.check_parts(provs)
    # Rules: say which missing schedule parts the running headers name (pages printed as images, no heading in
    # the text) and which appear nowhere (check by hand). The WARN stays.
    by_header = schedule_parts_by_header(header_by_page)
    for i in part_issues:
        m = re.match(r"(\S+)/sch(\d+): PART (\d+) is followed by PART (\d+)", i.message)
        if i.code == "part_gap" and m and by_header:
            sched = P.ORDINALS[int(m.group(2)) - 1]
            seen, unseen = [], []
            for n in range(int(m.group(3)) + 1, int(m.group(4))):
                key = f"{sched}/{P.roman(n)}"
                (seen if key in by_header else unseen).append(f"Part {P.roman(n)}" + (f" (p{by_header[key]})" if key in by_header else ""))
            i.message += (f"; named in the running header but no heading in the text (page printed as an image): {', '.join(seen) or '-'}"
                          f"; not named anywhere (check by hand): {', '.join(unseen) or '-'}")
    issues += part_issues
    issues += P.check_superseded(provs, notes)
    for p, (verdict, detail) in verdicts.items():
        if verdict in ("extended", "only_B"):
            issues.append(P.Issue("INFO", "footnote_zone_extended", detail, p, object_id=f"p{p}"))
        elif verdict in ("disagree", "disagree_continuation"):
            kind = "continued footnote text only" if verdict == "disagree_continuation" else "footnote text on this page"
            issues.append(P.Issue("ERROR", "footnote_zone_disagreement",
                                  f"the two footnote-zone methods disagree ({kind}); using the run-3 method (A). {detail}",
                                  p, object_id=f"p{p}", scoped=True))
    if baseline:
        issues += check_footnote_regression(baseline, notes, page_nums)
    issues += P.check_brackets(provs)
    issues += P.check_outliers(provs)

    golden = read_csv(args.checks_dir / f"golden_{args.doc_id}.csv")
    issues += P.check_expected(provs, golden, "golden", "golden heading")
    inventory_path = args.checks_dir / f"inventory_{args.doc_id}.csv"
    inventory = [r for r in read_csv(inventory_path) if r.get("checked_by")]
    if inventory_path.exists() and not inventory:
        # the file is there but no row could be read (wrong columns or encoding): never let that pass as "not reviewed"
        issues.append(P.Issue("ERROR", "inventory_unreadable",
                              f"{inventory_path.name} exists but no row with prov_id and checked_by was read from it"))
        inventory_status = "file present but unreadable"
    elif inventory:
        issues += P.check_inventory(provs, inventory)
        inventory_status = f"compared with {len(inventory)} reviewed rows in {inventory_path.name}"
    else:
        issues.append(P.Issue("WARN", "inventory_not_reviewed",
                              f"no reviewed {inventory_path.name} yet: check reports/inventory_draft_{args.doc_id}.csv against the book"))
        inventory_status = "not reviewed yet (draft written)"

    # severity: scoped issues are ERRORs on salaried-scope pages, WARNs elsewhere
    # one scope file for all documents: each run uses only the ids of its own document (prefix), so the
    # Ordinance's scope never shows up as "not found" in the Rules
    scope_ids = {r["prov_id"] for r in read_csv(args.checks_dir / "scope_salaried.csv")
                 if r["prov_id"].startswith(args.prefix + "/")}
    missing_scope = sorted(scope_ids - {p.prov_id for p in provs})
    for sid in missing_scope:
        issues.append(P.Issue("ERROR", "scope_id_not_found", f"{sid} is listed in scope_salaried.csv but was not parsed", object_id=sid))
    in_scope = scope_pages(provs, scope_ids)
    for i in issues:
        if i.scoped and i.page is not None:
            i.severity = "ERROR" if i.page in in_scope else "WARN"

    # ---- needs_verification: pages whose footnote zone is known to be unreliable (group B: law tables in small
    # type read as footnotes): the listed pages plus every page the two zone methods still disagree on
    nv_pages = {int(r["pdf_page"]): r["reason"] for r in
                (dict(x) for x in csv.DictReader(open(args.checks_dir / "needs_verification_pages.csv", encoding="utf-8-sig")))
                if r.get("doc_id") == args.doc_id} if (args.checks_dir / "needs_verification_pages.csv").exists() else {}
    # Form pages reviewed and listed by Laiba (2026-11-25, Rules): the form is printed as an image or sits inside a
    # rule, so its quoted old text cannot be read. On a LISTED page only, these three checks are WARN, not ERROR;
    # the provisions are flagged needs_verification below. Pages the zone methods merely disagree on stay ERROR.
    reviewed = set(nv_pages)
    for i in issues:
        if i.code in FORM_PAGE_CODES and i.page in reviewed and i.severity == "ERROR":
            i.severity = "WARN"
            i.message += f" [listed in needs_verification_pages.csv: {nv_pages[i.page][:60]}]"
    for p, (v, d) in verdicts.items():
        if v in ("disagree", "disagree_continuation"):
            nv_pages.setdefault(p, f"footnote-zone methods disagree on this page ({d[:80]})")
    nv_prov = {}
    for pr in provs:
        hit = sorted({l.page for l in pr.lines} & set(nv_pages))
        if hit:
            nv_prov[pr.prov_id] = f"p{hit[0]}: {nv_pages[hit[0]]}" + (f" (+{len(hit) - 1} more page(s))" if len(hit) > 1 else "")
    for sid in sorted(nv_prov):
        if any(sid == s or sid.startswith(s + "/") for s in scope_ids):
            issues.append(P.Issue("ERROR", "scope_needs_verification", f"{sid} is in the salaried scope but needs verification: {nv_prov[sid]}",
                                  object_id=sid))

    # ---- write
    # later stages point at provisions (amendment.target_prov_id, concept.prov_id): check those links when the
    # rewrite is complete, not row by row, so a provision deleted and written again keeps its links
    conn.execute("PRAGMA defer_foreign_keys = ON")
    with conn:
        conn.execute("DELETE FROM footnote WHERE doc_id = ?", (args.doc_id,))
        conn.execute("DELETE FROM line WHERE doc_id = ?", (args.doc_id,))
        conn.execute("UPDATE provision SET parent_id = NULL WHERE doc_id = ?", (args.doc_id,))
        conn.execute("DELETE FROM provision WHERE doc_id = ?", (args.doc_id,))
        body_no = {id(l): n for n, l in enumerate(res.body)}
        conn.executemany(
            "INSERT INTO provision VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(p.prov_id, args.doc_id, p.parent_id, p.kind, p.number, p.sort_key, p.heading, p.text, p.text_marked,
              p.status, p.start_page or 0, p.end_page or 0, p.start_line, p.end_line, p.parse_rule,
              hashlib.sha256(p.text.encode("utf-8")).hexdigest(), int(p.prov_id in nv_prov), nv_prov.get(p.prov_id))
             for p in provs],
        )
        conn.executemany(
            "INSERT INTO line VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(args.doc_id, l.page, l.idx, body_no.get(id(l)), l.zone, l.owner, l.text, l.y0, l.x0, l.size, int(l.bold))
             for p in page_nums for l in lines_by_page[p]],
        )
        seen = Counter()
        rows = []
        for f in notes:
            seen[(f.page, f.marker)] += 1
            marker = f.marker if seen[(f.page, f.marker)] == 1 else f"{f.marker}~{seen[(f.page, f.marker)]}"
            nv = next((p for p in range(f.page, (f.end_page or f.page) + 1) if p in nv_pages), None)
            rows.append((args.doc_id, f.page, marker, f.end_page, f.text, f.action, f.by_instrument, f.prov_id,
                         int(nv is not None), f"p{nv}: {nv_pages[nv]}" if nv is not None else None))
        conn.executemany("INSERT INTO footnote VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        by_page = defaultdict(list)
        for f in notes:
            by_page[f.page].append(f)
        conn.executemany("INSERT INTO page_stats VALUES (?, ?, ?, ?, ?, ?, ?)",
                         [(run_id, args.doc_id, p, len(by_page[p]), sum(1 for l in lines_by_page[p] if l.zone == "footnote"),
                           json.dumps(heads(f.text for f in by_page[p]), ensure_ascii=False), verdicts[p][0]) for p in page_nums])
        # links to provisions that this run no longer has: amendments become unresolved (re-run 03_amendments.py);
        # concept rows are hand-entered, so their loss is an ERROR that names them
        gone = "SELECT prov_id FROM provision"
        lost = conn.execute(f"SELECT amend_id, target_prov_id FROM amendment WHERE target_prov_id IS NOT NULL "
                            f"AND target_prov_id NOT IN ({gone})").fetchall()
        if lost:
            conn.execute(f"UPDATE amendment SET target_prov_id = NULL, resolution = 'unresolved', needs_verification = 1, "
                         f"verification_note = 'target removed by stage-2 run {run_id}: re-run 03_amendments.py' "
                         f"WHERE target_prov_id IS NOT NULL AND target_prov_id NOT IN ({gone})")
            issues.append(P.Issue("WARN", "amendment_target_removed",
                                  f"{len(lost)} amendment(s) pointed at provisions this run does not have "
                                  f"(e.g. {lost[0][0]} -> {lost[0][1]}); re-run 03_amendments.py"))
        lost_c = conn.execute(f"SELECT term, prov_id FROM concept WHERE prov_id NOT IN ({gone})").fetchall()
        if lost_c:
            conn.execute(f"DELETE FROM concept WHERE prov_id NOT IN ({gone})")
            issues.append(P.Issue("ERROR", "concept_target_removed",
                                  f"{len(lost_c)} concept row(s) pointed at provisions this run does not have and were removed: "
                                  + "; ".join(f"{t} -> {pid}" for t, pid in lost_c[:20])))
        for i in issues:
            db.add_issue(conn, run_id, STAGE, i.severity, i.code, i.message, doc_id=args.doc_id, pdf_page=i.page, object_id=i.object_id)

    # ---- inventory draft for human review
    reports = args.db.resolve().parent / "reports"
    reports.mkdir(exist_ok=True)
    draft = reports / f"inventory_draft_{args.doc_id}.csv"
    with draft.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["prov_id", "kind", "heading", "pdf_page", "printed_page", "checked_by", "note"])
        for p in provs:
            if p.kind in ("chapter", "part", "section", "schedule", "schedule_part", "division"):
                w.writerow([p.prov_id, p.kind, p.heading, p.start_page, printed.get(p.start_page), "", ""])

    # ---- summary
    blocking = db.unwaived_errors(conn, run_id)
    status = "failed" if blocking else "passed"
    kinds = Counter(p.kind for p in provs)
    zones = Counter(l.zone for ls in lines_by_page.values() for l in ls)
    note_sizes = Counter(l.size for ls in lines_by_page.values() for l in ls if l.zone == "footnote")
    secs = [p for p in provs if p.kind == "section"]
    grouped = conn.execute(
        "SELECT severity, code, COUNT(*), GROUP_CONCAT(pdf_page) FROM build_issue WHERE run_id = ? GROUP BY severity, code ORDER BY severity, code",
        (run_id,)).fetchall()

    def first_pages(csv_pages):
        ps = sorted({int(x) for x in (csv_pages or "").split(",") if x})
        return ps[:12] + (["…"] if len(ps) > 12 else [])

    summary = {
        "status": status,
        "run_id": run_id,
        "doc_id": args.doc_id,
        "counts": dict(kinds),
        "footnotes": len(notes),
        "footnotes_continued_across_pages": sum(1 for f in notes if f.end_page),
        "footnotes_with_action": sum(1 for f in notes if f.action),
        "footnotes_with_instrument": sum(1 for f in notes if f.by_instrument),
        "line_zones": dict(zones),
        "body_font_size": body_size,
        "footnote_font_sizes": [f"{s}pt: {n} lines" for s, n in note_sizes.most_common(3)],
        "pages_with_footnotes": len({l.page for ls in lines_by_page.values() for l in ls if l.zone == "footnote"}),
        "pages_with_running_header": len(header_by_page),
        # Rules: where each schedule part starts according to the running header ("PART-IX  FIRST SCHEDULE"),
        # to find the pages of schedule parts the body headings did not give
        "schedule_parts_by_header": schedule_parts_by_header(header_by_page) or None,
        "sections_with_bold_heading": f"{sum(1 for p in secs if p.parse_rule.endswith('+bold'))} of {len(secs)}",
        "first_and_last_section": [secs[0].prov_id, secs[-1].prov_id] if secs else None,
        "markers_by_superscript_flag": sum(l.text.count("{{fn:") - l.inferred_markers for ls in lines_by_page.values() for l in ls),
        "markers_by_size_and_position": sum(l.inferred_markers for ls in lines_by_page.values() for l in ls),
        "rejected_heading_candidates": len(res.rejected),
        "footnote_zone_verdicts": dict(Counter(v for v, _ in verdicts.values())),
        "footnote_regression_baseline": f"run {baseline_from}" if isinstance(baseline_from, int) else baseline_from,
        "sections_added_since_previous_run": sorted({p.prov_id for p in secs} - sections_before) if sections_before else None,
        "sections_removed_since_previous_run": sorted(sections_before - {p.prov_id for p in secs}) if sections_before else None,
        **fn_stats,
        **fn_parse_stats,
        "needs_verification": {"pages": len(nv_pages), "provisions": sorted(nv_prov),
                               "footnotes": sum(1 for r in rows if r[8])},
        "salaried_scope_pages": len(in_scope),
        "scope_ids_not_found": missing_scope,
        "golden_checked": len(golden),
        "inventory": inventory_status,
        "issues": [{"severity": s, "code": c, "count": n, "pdf_pages": first_pages(pp)} for s, c, n, pp in grouped],
        "blocking_errors": len(blocking),
    }
    # pages that left the disagreement list since the previous run, and whether each is a placeholder-only page
    prev_stats = conn.execute("SELECT MAX(run_id) FROM page_stats WHERE doc_id = ? AND run_id < ?", (args.doc_id, run_id)).fetchone()[0]
    if prev_stats:
        before = {p for (p,) in conn.execute("SELECT pdf_page FROM page_stats WHERE run_id = ? AND doc_id = ? AND zone_verdict = 'disagree'",
                                             (prev_stats, args.doc_id))}
        now = {p for p, (v, _) in verdicts.items() if v == "disagree"}
        left = sorted(before - now)
        summary["disagreements_before_and_after"] = f"{len(before)} (run {prev_stats}) -> {len(now)} (this run)"
        summary["pages_that_left_the_disagreement_list"] = {
            p: (f"{verdicts[p][0]}, placeholder-only page" if "placeholders only" in verdicts[p][1]
                else f"{verdicts[p][0]}, NOT a placeholder-only page") for p in left}
        summary["pages_that_joined_the_disagreement_list"] = sorted(now - before)
    prev = conn.execute("SELECT MAX(run_id) FROM build_run WHERE stage = ? AND run_id < ? AND args_json LIKE ?",
                        (STAGE, run_id, f'%"doc_id": "{args.doc_id}"%')).fetchone()[0]
    if prev:
        counts = lambda r: dict(conn.execute("SELECT code, COUNT(*) FROM build_issue WHERE run_id = ? AND severity IN ('ERROR','WARN') GROUP BY code", (r,)))
        before, after = counts(prev), counts(run_id)
        summary["changes_since_previous_run"] = {
            "previous_run_id": prev,
            "codes": {c: f"{before.get(c, 0)} -> {after.get(c, 0)}" for c in sorted(set(before) | set(after)) if before.get(c, 0) != after.get(c, 0)},
            "details": f"python diff_runs.py {prev} {run_id}",
        }
    db.finish_run(conn, run_id, status, summary)
    detail = conn.execute("SELECT severity, code, pdf_page, object_id, message FROM build_issue WHERE run_id = ? ORDER BY severity, code, pdf_page",
                          (run_id,)).fetchall()
    report = reports / f"02_parse_{args.doc_id}.json"
    report.write_text(json.dumps({**summary, "issue_detail": [dict(zip(("severity", "code", "pdf_page", "object_id", "message"), d)) for d in detail]},
                                 indent=2, ensure_ascii=False), encoding="utf-8")

    scope_ids_list = sorted(scope_ids)
    on_scope = [i for i in issues if i.severity in ("ERROR", "WARN")
                and ((i.page is not None and i.page in in_scope)
                     or any((i.object_id or "") == s or (i.object_id or "").startswith(s + "/") for s in scope_ids_list))]
    disagreements = sorted((p, d) for p, (v, d) in verdicts.items() if v == "disagree")
    continuation_only = sorted(p for p, (v, _) in verdicts.items() if v == "disagree_continuation")
    lines_out = ["=== PASTE FROM HERE ===", json.dumps(summary, indent=2, ensure_ascii=False)]
    lines_out.append(f"\n--- {len(on_scope)} ERROR/WARN on salaried-scope pages or provisions ---")
    for i in sorted(on_scope, key=lambda i: (i.page or 0, i.code)):
        lines_out.append(f"{i.severity} [{i.code}] p{i.page} {i.object_id or ''}: {i.message[:160]}")
    lines_out.append(f"\n--- {len(disagreements)} pages where the footnote-zone methods disagree on text that is NOT just a "
                     f"footnote continued from the previous page ---")
    for p, d in disagreements:
        lines_out.append(f"p{p}: {d[:220]}")
    lines_out.append(f"\n--- {len(continuation_only)} pages where they disagree only on text continued from the previous page: "
                     f"{continuation_only} ---")
    lines_out.append("\n--- Division gaps ---")
    for i in sorted((i for i in issues if i.code in ("division_gap", "division_gap_explained", "division_candidate_rejected")),
                    key=lambda i: (i.page or 0)):
        lines_out.append(f"{i.severity} [{i.code}] p{i.page}: {i.message[:170]}")
    print("\n".join(lines_out))
    if blocking:
        print(f"\n--- first {min(25, len(blocking))} of {len(blocking)} blocking errors ---")
        for code, _, page, obj, msg in blocking[:25]:
            print(f"[{code}] p{page}: {msg}")
    by_id = {p.prov_id: p for p in provs}
    notes_by_prov = defaultdict(list)
    for f in notes:
        notes_by_prov[f.prov_id].append(f)
    for sid in [s.strip() for s in args.sample.split(",") if s.strip()]:
        p = by_id.get(sid)
        print(f"\n--- sample {sid} ---")
        if p is None:
            print("(not found)")
            continue
        print(f"heading: {p.heading!r}  parent: {p.parent_id}  pdf pages {p.start_page}-{p.end_page} "
              f"(printed {printed.get(p.start_page)}-{printed.get(p.end_page)})  rule: {p.parse_rule}")
        print(f"subsections: {[q.number for q in provs if q.parent_id == sid and q.kind == 'subsection']}")
        print(p.text_marked[:700])
        for f in notes_by_prov[sid][:6]:
            print(f"  footnote p{f.page} #{f.marker}: {f.text[:110]}  [action={f.action}, by={f.by_instrument}]")
    for pg in [int(x) for x in args.dump_pages.split(",") if x.strip()]:
        print(f"\n--- dump pdf_page {pg} (zone | x0 | y0 | size | bold | text) ---")
        for l in lines_by_page.get(pg, []):
            print(f"{l.zone[:4]:4} | {l.x0:6.1f} | {l.y0:6.1f} | {l.size or 0:4.1f} | {'B' if l.bold else ' '} | {l.text[:100]}")
    print("=== TO HERE ===")
    print(f"Full issue list: {report}\nInventory draft to review: {draft}")
    console = reports / f"02_console_{args.doc_id}.txt"
    console.write_text("\n".join(lines_out) + "\n", encoding="utf-8")
    print(f"This summary, as a UTF-8 file to attach: {console}")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
