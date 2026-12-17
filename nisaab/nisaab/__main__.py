"""Local JSON and CSV entry points. Private inputs stay on the local filesystem."""
import argparse
import json
from pathlib import Path

from . import analyse_wealth_statement
from .import_csv import import_statement


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m nisaab")
    sub = parser.add_subparsers(dest="command", required=True)
    analyze = sub.add_parser("analyse", help="analyse one owner's JSON request")
    analyze.add_argument("input", type=Path)
    ingest = sub.add_parser("import-csv", help="convert an explicitly mapped PKR bank export")
    ingest.add_argument("input", type=Path)
    ingest.add_argument("--mapping", type=Path, required=True)
    ingest.add_argument("--account", required=True)
    ingest.add_argument("--opening", required=True)
    ingest.add_argument("--closing", required=True)
    args = parser.parse_args()
    try:
        if args.command == "import-csv":
            with args.input.open(encoding="utf-8-sig", newline="") as source:
                result = import_statement(source, json.loads(args.mapping.read_text(encoding="utf-8")),
                                          args.account, args.opening, args.closing)
        else:
            result = analyse_wealth_statement(**json.loads(args.input.read_text(encoding="utf-8-sig")))
    except (KeyError, ValueError, TypeError, OSError) as exc:
        parser.exit(2, f"Nisaab: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
