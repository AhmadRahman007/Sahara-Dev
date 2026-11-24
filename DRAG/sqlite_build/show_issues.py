"""Print the issues of the last stage-2 run, filtered by code, one per line (UTF-8 file, no PowerShell quoting).

Usage (from DRAG/sqlite_build/):
  python show_issues.py --doc-id RULES2002 --codes section_gap,toc_rule_not_parsed,part_gap
Writes reports/issues_<doc>.txt and prints it.
"""

from __future__ import annotations

import argparse
import json
import sys

import db


def main() -> int:
    db.utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc-id", required=True)
    ap.add_argument("--codes", default="", help="comma-separated issue codes (empty: all ERROR and WARN)")
    args = ap.parse_args()
    report = db.HERE / "reports" / f"02_parse_{args.doc_id}.json"
    if not report.exists():
        sys.exit(f"{report} not found: run 02_parse_sections.py first")
    detail = json.loads(report.read_text(encoding="utf-8"))["issue_detail"]
    codes = {c.strip() for c in args.codes.split(",") if c.strip()}
    rows = [d for d in detail if (d["code"] in codes if codes else d["severity"] in ("ERROR", "WARN"))]
    lines = [f"{d['severity']:5} {d['code']:24} p{d['pdf_page']}  {d['object_id'] or ''}  {d['message']}" for d in rows]
    out = db.HERE / "reports" / f"issues_{args.doc_id}.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\n{len(rows)} issues; written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
