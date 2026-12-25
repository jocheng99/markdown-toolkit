"""Command-line interface for Markdown Toolkit."""

import argparse
from pathlib import Path
import sys

from .report import write_reports
from .scan import scan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan local Markdown notes and validate supported links without modifying notes."
    )
    parser.add_argument("root", type=Path, help="directory containing Markdown notes")
    parser.add_argument("--out", type=Path, help="optional output directory outside notes root")
    parser.add_argument("--exclude", action="append", default=[], help="exclude a file or directory basename (repeatable)")
    parser.add_argument("--no-wikilinks", action="store_true", help="disable Obsidian-style wikilink checks")
    parser.add_argument("--force", action="store_true", help="allow overriding existing reports only")
    parser.add_argument("--strict", action="store_true", help="exit with status 1 when any diagnostics occur")
    args = parser.parse_args(argv)
    if args.force and args.out is None:
        parser.error("--force requires --out")
    try:
        report = scan(args.root, excludes=set(args.exclude), wikilinks=not args.no_wikilinks)
        for k, v in report["summary"].items():
            print(f"{k}: {v}")
        for i in report["issues"]:
            print(f'{i["path"]}:{i["line"]}: {i["status"]}: {i["target"]!r}')
        if args.out is not None:
            for p in write_reports(report, args.out, args.root, force=args.force):
                print(f"saved: {p}")
        return int(args.strict and bool(report["issues"]))
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
