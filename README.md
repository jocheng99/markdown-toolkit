# Markdown Toolkit

[![Tests](https://github.com/jocheng99/markdown-toolkit/actions/workflows/tests.yml/badge.svg)](https://github.com/jocheng99/markdown-toolkit/actions/workflows/tests.yml)

A lightweight offline utility for Markdown note collections. Scan local notes,
extract titles and heading outlines, check supported local links and note relationships, and generate
a standalone HTML report plus a structured JSON index. No runtime dependencies,
network calls, analytics, or write access to the source notes are needed.

## Quick start

Python 3.10+ is required. Clone this repository (or download and extract its
source ZIP), open a terminal in the repository root, and install the local
package. A virtual environment is recommended; installing may require the
build dependency `setuptools>=77`, but scanning itself needs no network access
or additional runtime packages.

**macOS / Linux:**

```bash
git clone https://github.com/jocheng99/markdown-toolkit.git
cd markdown-toolkit
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/md-notes examples/notes
.venv/bin/md-notes examples/notes --out output
```

**Windows (PowerShell):**

```powershell
git clone https://github.com/jocheng99/markdown-toolkit.git
cd markdown-toolkit
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\md-notes.exe examples/notes
.\.venv\Scripts\md-notes.exe examples/notes --out output
```

Run `md-notes` directly if the environment is activated; otherwise use the
executable path shown above.

The scan without `--out` prints results without writing any files. When `--out output`
is supplied, it creates `output/index.json` and `output/report.html`. Open the HTML file locally
in a browser. The fictional example is expected to show 3 notes, 9 headings,
8 links, and 2 intentional diagnostics (one missing file and one missing
anchor). Therefore the example exits with status 1 when `--strict` is used.
The report also shows categories, tags, backlinks, isolated notes, and duplicate-title
  groups. In the HTML report, radio-button filters work offline without JavaScript.
A pre-generated report is available in [examples/sample_report/report.html](examples/sample_report/report.html).

```bash
md-notes path/to/notes --exclude drafts --exclude attachments --strict
md-notes path/to/notes --out output --force
md-notes path/to/notes --no-wikilinks
```

Use an output directory outside the scanned notes root. Existing report files
are not overwritten unless `--force` is supplied. The default mode is read-only.

## Supported checks & limitations

- Recursively scans regular UTF-8 `.md` files (up to 4 MiB each); excludes
  `.git`, `.obsidian`, `.venv`, `node_modules`, `__pycache__`, and
  `.trash`, plus user-specified basenames. Symbolic links are not traversed.
- Extracts ATX headings and simple Setext headings. Unicode-aware heading anchors
  follow a simplified GitHub-style slug rule with deterministic duplicate suffixes.
- Checks ordinary inline Markdown links and images with simple single-line
  destinations, including angle-bracketed paths containing spaces and
  percent-encoded filenames/anchors. Checks Markdown heading fragments, including
  internal links, but does not claim exact GitHub renderer parity. Supports simple
  full, collapsed and defined shortcut reference-style links/images with same-note,
  single-line definitions (case-insensitive labels; first definition wins).
  An undefined explicit reference is a diagnostic; unmatched ordinary bracket
  text without a reference definition is left alone.
- Optionally checks simple Obsidian `[[note]]`, `[[folder/note#Heading|Alias]]`
  wikilinks with filename/path matching; reports ambiguous names when relevant.
  Recognizes common image attachment extensions (PNG, JPG/JPEG, GIF, WebP, SVG,
  BMP, TIFF, AVIF, ICO) in wiki links including Obsidian embeds such as
  ![[assets/chart.png|300]]. Exact vault-relative paths take priority, otherwise
  a unique suffix matches; duplicates are reported. Only filenames are checked;
  image bytes are never opened. Attachment fragments and block references
  are not resolved. Excluded directories and symlinks are not indexed.
- Ignores standard fenced and indented code blocks and simple inline code spans.
  This is not a full Markdown engine: HTML links, nested or escaped parentheses,
  multiline constructs, custom HTML IDs, table semantics and full
  CommonMark/Obsidian rendering are outside the current scope.
  External schemes, such as HTTPS, are not checked online.
- Reads a leading closed YAML-like frontmatter block (up to 200 lines and
  16,384 characters) for title, category, tags and ISO dates (date/created/updated).
  Simple plain and quoted strings, flat comma-separated bracketed tag lists,
  and simple block tag lists are supported; not arbitrary YAML, nested structures,
  anchor/alias/typed objects, or multiline scalars. The block is skipped during
  heading/link extraction; line numbers remain source lines.
- Builds exact and suffix indexes once for wiki note/attachment lookup. The
  graph counts unique valid links between scanned notes (not self-links, remote
  links, attachment links, ambiguous links or links with invalid anchors).
  An orphan has no incoming or outgoing valid inter-note link; a note without
  backlinks can still have outgoing links. Duplicate titles are compared
  case-insensitively with NFC normalization. Categories are frontmatter
  categories, with an uncategorized bucket; tags come from frontmatter.
- Reports missing paths and anchors, ambiguity, unsupported links, unreadable
  notes and unsafe paths. A warning is not always a broken link: unsupported
  syntax, excluded notes, and renderer-specific anchor conventions need review.

The HTML report escapes all source strings and never renders imported HTML or
runs scripts. It consists of static markup and inline CSS with a restrictive
content security policy. Native radio controls filter diagnostics by status and
notes by category; expandable summaries list category/tag counts, orphan notes,
duplicate titles and connected notes. Scan trusted local directories only; concurrent
filesystem modification is out of scope. Reports may include sensitive note
titles, relative paths, headings and link destinations, so review before sharing.

**JSON index v2:** the existing summary, notes, links and issues are preserved;
each note now has an additive metadata object and the report includes analytics
(backlinks, outgoing, orphan_notes, notes_without_backlinks, duplicate_titles,
categories and tags). Consumers that enforce schema_version must accept 2.
Existing CLI exit and output overwrite rules are unchanged.

Exit codes: `0` scan complete; `1` diagnostics found with `--strict`; `2`
input or output error.

## Project layout

- `src/markdown_toolkit/` — scanner, link diagnostics, report rendering and CLI.
- `tests/` — unit tests and example consistency checks.
- `examples/notes/` — fictional Markdown input; `examples/sample_report/` —
  corresponding generated JSON and HTML.
- `pyproject.toml` — Python packaging and console entry point.

## Tests and contributing

From the repository root, install the package first and run the tests using the
same Python environment:

```bash
python -m pip install .
python -m unittest discover -s tests -v
```

For issues, include the Python version, OS, command and a small **fictional or
sanitized** Markdown example; never attach private notes or reports. Keep changes
dependency-free at runtime, preserve source-note safety, and include a regression
test if fixing a bug. See [CHANGELOG.md](CHANGELOG.md) for version history.

## 中文简介

这是一个无需联网、无需第三方运行依赖的 Markdown 笔记整理小工具。
默认只读扫描目录，不修改笔记。支持 Markdown 标题/目录提取、常见相对链接验证、
Obsidian 双链及常用图片附件检查，以及 JSON 索引和独立 HTML 报告。v0.2.0 新增简单 YAML 元数据、参考式链接、反向链接、孤立笔记、重复标题、分类标签统计与离线筛选。

- 使用 Python 3.10+；完整克隆与虚拟环境安装命令见上方，Windows PowerShell 无需激活环境即可运行。
- 已进入项目目录后可安装：`python -m pip install .`。
- 只读扫描：`md-notes examples/notes`。
- 输出报告：`md-notes examples/notes --out output`，目标目录须在笔记根目录之外。
- 已有报告默认不覆盖；`--force` 仅用于主动替换报告，不会修改源笔记。
- 支持 UTF-8 中文文件名、百分号编码链接、基础标题锚点与重复标题后缀。
- 自动跳过符号链接及常见工具目录；`--exclude drafts` 可追加排除目录。
- 网络链接不联网验证；复杂 Markdown 语法、完整 YAML 语法、Obsidian 块引用等尚不支持。
  锚点算法是简化版本，不能完全替代笔记软件实际渲染结果。
- HTML 不执行笔记内的脚本和 HTML，但报告仍可能包含私人标题与链接，分享前请检查。

示例仅使用虚构笔记。MIT 开源许可证。
