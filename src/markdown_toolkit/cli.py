"""Command-line interface for Markdown Toolkit."""

import argparse
from pathlib import Path
import sys
from typing import TextIO

from . import __version__
from .report import write_reports
from .scan import scan


def _print_line(text: str, stream: TextIO) -> None:
    """Keep Unicode in reports, escaping unrepresentable console characters."""
    line = text + "\n"
    try:
        stream.write(line)
    except UnicodeEncodeError as exc:
        encoding = getattr(stream, "encoding", None) or exc.encoding
        # Preserve characters supported by the stream and display the others
        # as backslash escapes. Do not reconfigure global stdout or stderr.
        try:
            safe = line.encode(encoding, errors="backslashreplace").decode(encoding)
            stream.write(safe)
        except (LookupError, UnicodeError):
            # A custom stream may not advertise its real codec.
            stream.write(line.encode("ascii", errors="backslashreplace").decode("ascii"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan local Markdown notes and validate supported links without modifying notes."
    )
    parser.add_argument("--version", action="version", version=__version__)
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
            _print_line(f"{k}: {v}", sys.stdout)
        for i in report["issues"]:
            _print_line(f'{i["path"]}:{i["line"]}: {i["status"]}: {i["target"]!r}', sys.stdout)
        if args.out is not None:
            for p in write_reports(report, args.out, args.root, force=args.force):
                _print_line(f"saved: {p}", sys.stdout)
        return int(args.strict and bool(report["issues"]))
    except (ValueError, OSError) as exc:
        _print_line(f"error: {exc}", sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
