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
.scroll{overflow-x:auto}footer{margin:36px 0;color:#52647f;font-size:.86rem}
@media(max-width:600px){main{padding:16px}th,td{padding:7px}}
"""


def render_html(report: dict) -> str:
    esc = lambda v: html.escape(str(v), quote=True)
    out = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
        '<title>Markdown Toolkit · note audit</title>',
        '<style>' + STYLE + '</style></head><body><main>',
        '<h1>Markdown note audit</h1><p class="subtitle">Offline index and link diagnostics · no source files modified</p>',
        '<section class="cards" aria-label="Summary">',
    ]
    for label, value in report["summary"].items():
        out.append(f'<div class="card"><strong>{esc(value)}</strong>{esc(label.title())}</div>')
    out.extend(['</section><h2>Link diagnostics</h2>',
                '<p class="muted">External URLs are not fetched. Unsupported syntax is not necessarily broken.</p>'])
    if report["issues"]:
        out.append('<div class="scroll"><table><thead><tr><th>Note</th><th>Line</th><th>Target</th><th>Status</th><th>Detail</th></tr></thead><tbody>')
        for i in report["issues"]:
            out.append(f'<tr><td><code>{esc(i["path"])}</code></td><td>{esc(i["line"] or "—")}</td>'
                       f'<td><code>{esc(i["target"])}</code></td><td class="status">{esc(i["status"])}</td><td>{esc(i["detail"])}</td></tr>')
        out.append('</tbody></table></div>')
    else:
        out.append('<p>No issues found within the supported syntax.</p>')
    out.append('<h2>Note index &amp; outline</h2>')
    for n in report["notes"]:
        out.append(f'<article><h3>{esc(n["title"])}</h3><code>{esc(n["path"])}</code><ol>')
        for h in n["headings"]:
            out.append(f'<li style="margin-left:{(int(h["level"])-1)*12}px">'
                       f'{esc(h["text"])} <small class="muted">· line {esc(h["line"])} · <code>#{esc(h["anchor"])}</code></small></li>')
        out.append('</ol></article>')
    out.append('<footer>Markdown Toolkit · Report may contain private paths, headings, and link text; review before sharing.</footer></main></body></html>')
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
