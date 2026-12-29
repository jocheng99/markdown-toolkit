# Changelog

## 0.2.0

- Read bounded simple frontmatter (title, category, tags and ISO dates), retaining
  original source line numbers without importing a YAML parser.
- Resolve simple reference-style links and indexed Obsidian image attachments;
  never open attachment bytes or use the network.
- Build wiki path indexes once and add unique note-to-note graph analytics:
  backlinks, outgoing links, orphan notes, duplicate titles and category/tag counts.
- Add script-free status/category filters and connected-note details to HTML;
  JSON schema 2 adds metadata and analytics while retaining existing fields.
- Keep guarded report writes, terminal encoding fallback and CLI behavior.
- Add adversarial and feature regression tests; independent CI matrix jobs.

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
