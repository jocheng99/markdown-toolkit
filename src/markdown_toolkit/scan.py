"""A deliberately small, documented Markdown parser; no network or note writes."""

from collections import defaultdict
from dataclasses import dataclass, asdict, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import urlsplit, unquote
import os
import re
import stat
import unicodedata

from .metadata import frontmatter

DEFAULT_EXCLUDES = {".git", ".obsidian", ".venv", "node_modules", "__pycache__", ".trash"}
ATX = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")
SETEXT = re.compile(r"^ {0,3}(={2,}|-{2,})\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# Angle brackets permit spaces; simple unbracketed destinations permit no spaces
# or parentheses. Escaped/nested parentheses and multiline syntax are not supported.
MD_LINK = re.compile(r"(?<!\\)!?\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s()]+))(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
WIKI_LINK = re.compile(r"(?<!\\)!?\[\[([^\]\n]+)\]\]")
INLINE_CODE = re.compile(r"(`+)(.*?)\1")
REF_DEF = re.compile(r"^ {0,3}\[([^\]\n]+)\]:[ \t]*(?:<([^>\n]+)>|([^\s()]+))(?:[ \t]+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?[ \t]*$")
REF_LINK = re.compile(r"(?<![\\\[])!?\[([^\]\n]+)\](?:\[([^\]\n]*)\])?(?![\](])")
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff", ".avif", ".ico"}
MAX_NOTE_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    line: int
    anchor: str


@dataclass(frozen=True)
class Link:
    target: str
    line: int
    kind: str


@dataclass
class Note:
    path: str
    title: str
    headings: list[Heading]
    links: list[Link]
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Issue:
    path: str
    line: int
    target: str
    status: str
    detail: str


def slug(text: str) -> str:
    """Simplified GitHub-style slug, Unicode-aware; not a full renderer."""
    text = unicodedata.normalize("NFC", text).casefold()
    text = "".join(c for c in text if c.isalnum() or c in "_- " or c.isspace()
                   or unicodedata.category(c).startswith("M"))
    return re.sub(r"\s", "-", text.strip())


def _reference_label(text: str) -> str:
    return unicodedata.normalize("NFC", " ".join(text.split())).casefold()


def parse_note(path: str, body: str, *, wikilinks: bool = True) -> Note:
    headings, links, used = [], [], set()
    fence_char, fence_len = "", 0
    pending = None
    references: dict[str, str] = {}
    parsed_lines: list[tuple[int, str]] = []
    lines = body.splitlines()
    start, metadata = frontmatter(lines)

    def add_heading(level: int, label: str, line: int) -> None:
        label = re.sub(r"[ \t]+#+[ \t]*$", "", label).strip()
        if not label:
            return
        base, n = slug(label), 0
        anchor = base
        while anchor in used:
            n += 1
            anchor = f"{base}-{n}"
        used.add(anchor)
        headings.append(Heading(level, label, line, anchor))

    for number, original in enumerate(lines[start:], start + 1):
        match = FENCE.match(original)
        if fence_char:
            if match and match[1][0] == fence_char and len(match[1]) >= fence_len and not match[2].strip():
                fence_char, fence_len = "", 0
            pending = None
            continue
        if match:
            fence_char, fence_len = match[1][0], len(match[1])
            pending = None
            continue
        if original.startswith(("    ", "\t")):
            pending = None
            continue
        definition = REF_DEF.match(original)
        if definition:
            references.setdefault(_reference_label(definition[1]), definition[2] or definition[3])
            pending = None
            continue
        # Skip inline code (single-line), leaving line numbers untouched.
        text = INLINE_CODE.sub(lambda m: " " * len(m[0]), original)
        atx = ATX.match(original)
        underline = SETEXT.match(original)
        if atx:
            add_heading(len(atx[1]), atx[2], number)
            pending = None
        elif underline and pending:
            prev, line = pending
            add_heading(1 if underline[1].startswith("=") else 2, prev, line)
            pending = None
        elif text.strip() and not text.lstrip().startswith(("#", ">", "-", "*", "+")):
            pending = (original.strip(), number)
        else:
            pending = None
        parsed_lines.append((number, text))

    for number, text in parsed_lines:
        found: list[tuple[int, Link]] = []

        def take(match, target: str, kind: str) -> str:
            found.append((match.start(), Link(target, number, kind)))
            return " " * len(match[0])

        # Mask spans to avoid interpreting link text or destinations twice.
        text = MD_LINK.sub(lambda m: take(m, m[1] or m[2], "markdown"), text)
        if wikilinks:
            text = WIKI_LINK.sub(lambda m: take(m, m[1].split("|", 1)[0].strip(), "wiki"), text)
        else:
            text = WIKI_LINK.sub(lambda m: " " * len(m[0]), text)
        for m in REF_LINK.finditer(text):
            label = _reference_label(m[2] or m[1])
            if label in references:
                found.append((m.start(), Link(references[label], number, "reference")))
            elif m[2] is not None:
                found.append((m.start(), Link(m[2] or m[1], number, "reference_missing")))
        links.extend(link for _, link in sorted(found, key=lambda item: item[0]))
    title = metadata.get("title") or next((h.text for h in headings if h.level == 1), None)
    return Note(path, title or PurePosixPath(path).stem, headings, links, metadata)


def _is_link(path: Path) -> bool:
    """Exclude symlinks and Windows reparse-point files/directories."""
    if path.is_symlink():
        return True
    if os.name == "nt":
        try:
            return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        except FileNotFoundError:
            return False
    return False


def _below_root(root: Path, candidate: Path) -> tuple[Path | None, str]:
    """Do not traverse symlinks, even symlinks pointing back into the root."""
    candidate = Path(os.path.abspath(candidate))
    try:
        rel = candidate.relative_to(root)
    except ValueError:
        return None, "outside_root"
    current = root
    for part in rel.parts:
        current = current / part
        if _is_link(current):
            return None, "symlink"
    return candidate, ""


def _anchor_ok(note: Note, anchor: str, *, wiki: bool) -> bool:
    if wiki and anchor.startswith("^"):
        return False  # Obsidian block references are marked unsupported earlier.
    anchor = unicodedata.normalize("NFC", unquote(anchor))
    return any(h.anchor == anchor or (wiki and h.text.casefold() == anchor.casefold())
               for h in note.headings)


def _key(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


class _PathIndex:
    """Build exact and suffix indexes once rather than scanning all notes per link."""

    def __init__(self, paths, *, notes: bool):
        self.exact = defaultdict(list)
        self.suffixes = defaultdict(list)
        for path in sorted(paths):
            name = _key(path)
            if notes:
                name = name.removesuffix(".md")
            self.exact[name].append(path)
            components = name.split("/")
            for offset in range(1, len(components)):
                self.suffixes["/".join(components[offset:])].append(path)

    def find(self, name: str) -> list[str]:
        name = _key(name)
        return self.exact.get(name) or self.suffixes.get(name, [])


def _resolve_target(root: Path, note: Note, link: Link, notes: dict[str, Note],
                    note_index: _PathIndex, attachment_index: _PathIndex
                    ) -> tuple[Issue | None, str | None]:
    def result(status: str, detail: str) -> tuple[Issue, None]:
        return Issue(note.path, link.line, link.target, status, detail), None

    if link.kind == "reference_missing":
        return result("missing_reference", "No matching reference definition")
    if link.kind == "wiki":
        path, _, anchor = link.target.partition("#")
        if anchor.startswith("^"):
            return result("unsupported", "Obsidian block references are not checked")
        if not path:
            matches = [note.path]
        else:
            decoded = unquote(path).replace("\\", "/")
            if ("\x00" in decoded or decoded.startswith("/") or PureWindowsPath(decoded).drive
                    or ".." in PurePosixPath(decoded).parts):
                return result("unsupported", "Wikilinks must use a vault-relative name or path")
            name = PurePosixPath(decoded).as_posix()
            if PurePosixPath(name).suffix.casefold() in IMAGE_SUFFIXES:
                candidates = attachment_index.find(name)
                if not candidates:
                    return result("missing", "No indexed image attachment matches this wikilink")
                if len(candidates) > 1:
                    return result("ambiguous", "Multiple image attachments: " + ", ".join(candidates))
                if anchor:
                    return result("unsupported", "Image attachment fragments are not checked")
                return None, None
            matches = note_index.find(_key(name).removesuffix(".md"))
            if not matches:
                return result("missing", "No scanned Markdown note matches this wikilink")
        if len(matches) > 1:
            return result("ambiguous", "Multiple notes: " + ", ".join(matches))
        if anchor and not _anchor_ok(notes[matches[0]], anchor, wiki=True):
            return result("missing_anchor", f"No heading matches in {matches[0]}")
        return None, matches[0]

    try:
        parts = urlsplit(link.target)
    except ValueError:
        return result("unsupported", "Invalid URL syntax")
    if parts.scheme or parts.netloc:
        return None, None  # no network activity
    decoded_path = unquote(parts.path)
    if decoded_path.startswith("/"):
        return result("unsupported", "Root-absolute links are not checked")
    if "\x00" in decoded_path or "\\" in decoded_path or PureWindowsPath(decoded_path).drive:
        return result("unsupported", "Invalid local link destination")
    target = root / note.path if not decoded_path else (root / note.path).parent / decoded_path
    cur = root if target.is_absolute() else Path.cwd()
    try:
        raw_parts = target.relative_to(root).parts
    except ValueError:
        return result("outside_root", "Local target leaves scan root")
    for part in raw_parts:
        if part == "..":
            cur = cur.parent
            if not cur.is_relative_to(root):
                return result("outside_root", "Local target leaves scan root")
        else:
            cur = cur / part
            if _is_link(cur):
                return result("symlink", "Local target traverses a symbolic link")
    checked, why = _below_root(root, cur)
    if checked is None:
        return result(why, "Local target cannot be checked safely")
    if not checked.exists():
        return result("missing", "Local target does not exist")
    target_note = None
    if checked.is_file() and checked.suffix.casefold() == ".md":
        rel = checked.relative_to(root).as_posix()
        target_note = notes.get(rel)
        if target_note is None and os.name == "nt":
            candidates = note_index.exact.get(_key(rel).removesuffix(".md"), [])
            if len(candidates) == 1:
                target_note = notes[candidates[0]]
        if parts.fragment:
            if not target_note:
                return result("unsupported", "Target note was excluded or unreadable")
            if not _anchor_ok(target_note, parts.fragment, wiki=False):
                return result("missing_anchor", f"No heading matches in {target_note.path}")
    elif parts.fragment:
        return result("unsupported", "Anchors are checked only in scanned Markdown notes")
    return None, target_note.path if target_note else None


def _analytics(notes: dict[str, Note], outgoing: dict[str, set[str]]) -> dict:
    """Unique inter-note edges: excludes self, remote and invalid links."""
    incoming: dict[str, set[str]] = {p: set() for p in notes}
    titles, categories, tags = defaultdict(list), defaultdict(list), defaultdict(list)
    for path, note in sorted(notes.items()):
        for target in outgoing[path]:
            incoming[target].add(path)
        titles[_key(note.title)].append(path)
        categories[note.metadata.get("category", "(uncategorized)")].append(path)
        for tag in note.metadata.get("tags", []):
            tags[tag].append(path)
    return {
        "backlinks": {p: sorted(incoming[p]) for p in sorted(notes)},
        "outgoing": {p: sorted(outgoing[p]) for p in sorted(notes)},
        "orphan_notes": [p for p in sorted(notes) if not incoming[p] and not outgoing[p]],
        "notes_without_backlinks": [p for p in sorted(notes) if not incoming[p]],
        "duplicate_titles": [{"title": notes[paths[0]].title, "paths": paths}
                             for _, paths in sorted(titles.items()) if len(paths) > 1],
        "categories": {k: sorted(v) for k, v in sorted(categories.items())},
        "tags": {k: sorted(v) for k, v in sorted(tags.items())},
    }


def scan(root: Path, *, excludes: set[str] | None = None, wikilinks: bool = True) -> dict:
    """Scan a local directory without following symlinks or writing files."""
    if _is_link(root):
        raise ValueError("scan root must not be a symlink")
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("scan root must be a directory")
    forbidden = DEFAULT_EXCLUDES | (excludes or set())
    notes: dict[str, Note] = {}
    attachments: list[str] = []
    issues: list[Issue] = []

    def onerror(exc: OSError) -> None:
        candidate = Path(exc.filename or root)
        try:
            rel = candidate.relative_to(root).as_posix()
        except ValueError:
            rel = "."
        issues.append(Issue(rel, 0, "", "unreadable", "Directory could not be scanned"))

    for directory, dirs, files in os.walk(root, followlinks=False, onerror=onerror):
        directory = Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in forbidden and not _is_link(directory / d))
        for filename in sorted(files):
            path = directory / filename
            suffix = path.suffix.casefold()
            if filename in forbidden or suffix not in {".md", *IMAGE_SUFFIXES} or _is_link(path):
                continue
            rel = path.relative_to(root).as_posix()
            # Skip non-regular files (named pipes, devices, etc.).
            if not path.is_file():
                continue
            if suffix in IMAGE_SUFFIXES:
                attachments.append(rel)
                continue
            try:
                with path.open("rb") as fh:
                    blob = fh.read(MAX_NOTE_BYTES + 1)
                if len(blob) > MAX_NOTE_BYTES:
                    issues.append(Issue(rel, 0, "", "unsupported", "Note exceeds 4 MiB"))
                    continue
                notes[rel] = parse_note(rel, blob.decode("utf-8-sig"), wikilinks=wikilinks)
            except (OSError, UnicodeError):
                issues.append(Issue(rel, 0, "", "unreadable", "Expected readable UTF-8 text"))
    note_index = _PathIndex(notes, notes=True)
    attachment_index = _PathIndex(attachments, notes=False)
    outgoing: dict[str, set[str]] = {p: set() for p in notes}
    for note in notes.values():
        for link in note.links:
            try:
                issue, target = _resolve_target(root, note, link, notes, note_index, attachment_index)
            except OSError:
                # A single malformed, overlong, or inaccessible filesystem
                # destination must not end an otherwise valid vault audit.
                issue, target = Issue(note.path, link.line, link.target, "unreadable",
                                      "Local target could not be inspected"), None
            if issue:
                issues.append(issue)
            if target is not None and target != note.path:
                outgoing[note.path].add(target)
    return {
        "schema_version": 2,
        "notes": [asdict(n) for n in sorted(notes.values(), key=lambda n: n.path)],
        "issues": [asdict(i) for i in sorted(issues, key=lambda i: (i.path, i.line, i.target, i.status))],
        "summary": {
            "notes": len(notes), "headings": sum(len(n.headings) for n in notes.values()),
            "links": sum(len(n.links) for n in notes.values()), "issues": len(issues),
        },
        "analytics": _analytics(notes, outgoing),
    }
