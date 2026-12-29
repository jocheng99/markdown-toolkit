"""Offline reports. Source strings are escaped and never rendered as HTML."""

import html
import json
import os
import tempfile
from pathlib import Path

STYLE = """
:root{color-scheme:light;font:16px/1.55 system-ui,sans-serif;color:#17233b;background:#f4f7fb}
main{max-width:1060px;margin:0 auto;padding:32px}
h1{font-size:2rem;margin-bottom:4px}h2{font-size:1.35rem;margin:30px 0 12px}
.subtitle,.muted{color:#52647f}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:12px;margin:24px 0}
.card,article{background:white;border:1px solid #d9e2ef;border-radius:10px;padding:16px;box-shadow:0 2px 4px #17233b09}
.card strong{display:block;font-size:1.7rem;color:#123e79}
article{margin-bottom:12px}
article h3{margin:0 0 3px}code{font-size:.88em;overflow-wrap:anywhere;background:#eef3fa;padding:2px 5px;border-radius:4px}
ol{margin-bottom:0;padding-left:26px}li{overflow-wrap:anywhere;margin:3px 0}
table{border-collapse:collapse;width:100%;background:white;border:1px solid #d9e2ef}
th,td{text-align:left;padding:11px;border-bottom:1px solid #e1e7ef;vertical-align:top;overflow-wrap:anywhere}
th{background:#e8eef7}td:nth-child(2){font-variant-numeric:tabular-nums}.status{color:#8a3f0a;font-weight:650}
.stat{margin:5px 0}details{margin:12px 0}summary{font-weight:650;cursor:pointer}
fieldset{border:1px solid #d9e2ef;border-radius:8px;margin:0 0 20px;padding:12px;min-width:0}
legend{font-weight:650}fieldset label{display:inline-block;margin:0 12px 8px 3px}
.results{margin-top:12px}
.scroll{overflow-x:auto}footer{margin:36px 0;color:#52647f;font-size:.86rem}
@media(max-width:600px){main{padding:16px}th,td{padding:7px}}
"""



def render_html(report: dict) -> str:
    """Static, escaped report with CSS-only diagnostic and category filters."""
    esc = lambda v: html.escape(str(v), quote=True)
    from collections import Counter

    notes = report["notes"]
    analytics = report.get("analytics", {})
    backlinks = analytics.get("backlinks", {})
    outgoing = analytics.get("outgoing", {})
    orphans = set(analytics.get("orphan_notes", []))
    statuses = Counter(i["status"] for i in report["issues"])
    cat_counts = Counter(n.get("metadata", {}).get("category", "(uncategorized)") for n in notes)
    status_ids = {value: i for i, value in enumerate(sorted(statuses))}
    cat_ids = {value: i for i, value in enumerate(sorted(cat_counts))}
    # CSS selectors contain only generated integers, never note content.
    filters = "".join(
        f'#status-{i}:checked~.results tr[data-status]:not([data-status="{i}"]){{display:none}}\n'
        for i in status_ids.values()
    ) + "".join(
        f'#category-{i}:checked~.results article[data-category]:not([data-category="{i}"]){{display:none}}\n'
        for i in cat_ids.values()
    )
    out = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
        '<title>Markdown Toolkit · note audit</title>',
        '<style>' + STYLE + filters + '</style></head><body><main>',
        '<h1>Markdown note audit</h1><p class="subtitle">Offline index and link diagnostics · no source files modified</p>',
        '<section class="cards" aria-label="Summary">',
    ]
    for label, value in report["summary"].items():
        out.append(f'<div class="card"><strong>{esc(value)}</strong>{esc(label.title())}</div>')
    out.append('</section><h2>Collection statistics</h2>')
    for label, value in (
        ("Orphan notes (no valid links to/from other scanned notes)", len(orphans)),
        ("Notes without backlinks", len(analytics.get("notes_without_backlinks", []))),
        ("Duplicate title groups", len(analytics.get("duplicate_titles", []))),
        ("Distinct categories", len(cat_counts)),
        ("Distinct tags", len(analytics.get("tags", {}))),
    ):
        out.append(f'<p class="stat"><strong>{esc(label)}:</strong> {esc(value)}</p>')
    out.append('<details><summary>Category and tag counts</summary><ul>')
    for value, count in sorted(cat_counts.items()):
        out.append(f'<li>Category: {esc(value)} ({count})</li>')
    for value, paths in analytics.get("tags", {}).items():
        out.append(f'<li>Tag: #{esc(value)} ({len(paths)})</li>')
    out.append('</ul></details><details><summary>Orphans and duplicate titles</summary><ul>')
    for path in sorted(orphans):
        out.append(f'<li>Orphan: <code>{esc(path)}</code></li>')
    for group in analytics.get("duplicate_titles", []):
        out.append(f'<li>Duplicate title: {esc(group["title"])} — {esc(", ".join(group["paths"]))}</li>')
    out.extend(['</ul></details>', '<h2>Link diagnostics</h2>',
                '<p class="muted">External URLs are not fetched. Unsupported syntax is not necessarily broken.</p>'])
    if report["issues"]:
        out.append('<fieldset><legend>Filter by diagnostic status</legend>')
        out.append('<input type="radio" id="status-all" name="status-filter" checked><label for="status-all">All</label>')
        for value, i in status_ids.items():
            out.append(f'<input type="radio" id="status-{i}" name="status-filter"><label for="status-{i}">{esc(value)} ({statuses[value]})</label>')
        out.append('<div class="results scroll"><table><thead><tr><th>Note</th><th>Line</th><th>Target</th><th>Status</th><th>Detail</th></tr></thead><tbody>')
        for issue in report["issues"]:
            out.append(f'<tr data-status="{status_ids[issue["status"]]}"><td><code>{esc(issue["path"])}</code></td><td>{esc(issue["line"] or "—")}</td>'
                       f'<td><code>{esc(issue["target"])}</code></td><td class="status">{esc(issue["status"])}</td><td>{esc(issue["detail"])}</td></tr>')
        out.append('</tbody></table></div></fieldset>')
    else:
        out.append('<p>No issues found within the supported syntax.</p>')
    out.append('<h2>Note index &amp; outline</h2><fieldset><legend>Filter by category</legend>')
    out.append('<input type="radio" id="category-all" name="category-filter" checked><label for="category-all">All</label>')
    for value, i in cat_ids.items():
        out.append(f'<input type="radio" id="category-{i}" name="category-filter"><label for="category-{i}">{esc(value)} ({cat_counts[value]})</label>')
    out.append('<div class="results">')
    for note in notes:
        metadata = note.get("metadata", {})
        path = note["path"]
        cat = metadata.get("category", "(uncategorized)")
        out.append(f'<article data-category="{cat_ids[cat]}"><h3>{esc(note["title"])}</h3><code>{esc(path)}</code>')
        data = [f'Category: {esc(cat)}']
        for name in ("date", "created", "updated"):
            if name in metadata:
                data.append(f'{name.title()}: {esc(metadata[name])}')
        if tags := metadata.get("tags"):
            data.append('Tags: ' + ', '.join('#' + esc(tag) for tag in tags))
        out.append('<p class="muted">' + ' · '.join(data) + '</p>')
        out.append(f'<p class="muted">Backlinks: {len(backlinks.get(path, []))} · Outgoing notes: {len(outgoing.get(path, []))}'
                   + (' · Orphan' if path in orphans else '') + '</p>')
        if backlinks.get(path) or outgoing.get(path):
            out.append('<details><summary>Connected notes</summary><ul>')
            for peer in backlinks.get(path, []):
                out.append(f'<li>From: <code>{esc(peer)}</code></li>')
            for peer in outgoing.get(path, []):
                out.append(f'<li>To: <code>{esc(peer)}</code></li>')
            out.append('</ul></details>')
        out.append('<ol>')
        for h in note["headings"]:
            out.append(f'<li style="margin-left:{(int(h["level"])-1)*12}px">'
                       f'{esc(h["text"])} <small class="muted">· line {esc(h["line"])} · <code>#{esc(h["anchor"])}</code></small></li>')
        out.append('</ol></article>')
    out.append('</div></fieldset><footer>Markdown Toolkit · Report may contain private paths, headings, and link text; review before sharing.</footer></main></body></html>')
    return "\n".join(out)

def write_reports(report: dict, out_dir: Path, root: Path, *, force: bool = False) -> list[Path]:
    """Write only two fixed report filenames, never to source notes."""
    if out_dir.is_symlink():
        raise ValueError("output directory must not be a symlink")
    out_dir = out_dir.resolve()
    root = root.resolve()
    if out_dir.is_relative_to(root):
        raise ValueError("output directory must be outside the scanned notes")
    out_dir.mkdir(parents=True, exist_ok=True)
    files = [out_dir / "index.json", out_dir / "report.html"]
    for path in files:
        if path.is_symlink():
            raise ValueError(f"refusing to write a symbolic link: {path.name}")
        if path.exists() and not force:
            raise FileExistsError(f"report already exists: {path.name} (use --force to replace)")
        if path.exists() and not path.is_file():
            raise ValueError(f"output is not a regular file: {path.name}")
    payloads = [json.dumps(report, ensure_ascii=False, indent=2) + "\n", render_html(report)]
    # The exclusive default protects against accidentally replacing existing reports.
    for path, data in zip(files, payloads):
        if not force:
            with path.open("x", encoding="utf-8", newline="\n") as fh:
                fh.write(data)
            continue
        # Replace the directory entry instead of truncating an existing inode:
        # a report may be a hard link to another file.
        staged = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                             dir=out_dir, prefix=".md-notes-",
                                             delete=False) as fh:
                staged = Path(fh.name)
                fh.write(data)
            if path.is_symlink():
                raise ValueError(f"refusing to replace a symbolic link: {path.name}")
            os.replace(staged, path)
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)
    return files
