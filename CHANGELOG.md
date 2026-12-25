# Changelog

## 0.1.1

- Fix: an inaccessible or overlong local link destination produces its own
  diagnostic instead of aborting the note scan.
- Fix: terminal encodings that cannot display some note names or paths now use
  backslash escapes instead of aborting; UTF-8 JSON and HTML retain the text.
- Document cloning, isolated installation on Windows/macOS/Linux, expected
  example diagnostics, and safe issue reporting.
- Add cross-platform CI coverage and tests that verify the checked-in example
  reports match the scanner's output.

## 0.1.0

- Initial offline Markdown note index, heading extraction, supported local and
  Obsidian-style link diagnostics, and JSON/HTML reports.
- Read-only scans and guarded report output, with fictional examples and tests.
