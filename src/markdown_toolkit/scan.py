"""A deliberately small, documented Markdown parser; no network or note writes."""

from dataclasses import dataclass, asdict
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit, unquote
import os
import re
import unicodedata

DEFAULT_EXCLUDES = {".git", ".obsidian", ".venv", "node_modules", "__pycache__", ".trash"}
ATX = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")
SETEXT = re.compile(r"^ {0,3}(={2,}|-{2,})\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# Angle brackets permit spaces; simple unbracketed destinations permit no spaces
# or parentheses. Escaped/nested parentheses and multiline syntax are not supported.
MD_LINK = re.compile(r"(?<!\\)!?\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s()]+))(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
WIKI_LINK = re.compile(r"(?<!\\)!?\[\[([^\]\n]+)\]\]")
INLINE_CODE = re.compile(r"(`+)(.*?)\1")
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


def parse_note(path: str, body: str, *, wikilinks: bool = True) -> Note:
    headings, links, used = [], [], set()
    fence_char, fence_len = "", 0
    pending = None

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

    for number, original in enumerate(body.splitlines(), 1):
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
        for m in MD_LINK.finditer(text):
            links.append(Link(m[1] or m[2], number, "markdown"))
        if wikilinks:
            for m in WIKI_LINK.finditer(text):
                links.append(Link(m[1].split("|", 1)[0].strip(), number, "wiki"))
    title = next((h.text for h in headings if h.level == 1), None)
    return Note(path, title or PurePosixPath(path).stem, headings, links)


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
        if current.is_symlink():
            return None, "symlink"
    return candidate, ""


def _anchor_ok(note: Note, anchor: str, *, wiki: bool) -> bool:
    if wiki and anchor.startswith("^"):
        return False  # Obsidian block references are marked unsupported earlier.
    anchor = unicodedata.normalize("NFC", unquote(anchor))
    return any(h.anchor == anchor or (wiki and h.text.casefold() == anchor.casefold())
               for h in note.headings)


def _target_issue(root: Path, note: Note, link: Link, notes: dict[str, Note]) -> Issue | None:
    def result(status: str, detail: str) -> Issue:
        return Issue(note.path, link.line, link.target, status, detail)

    if link.kind == "wiki":
        path, _, anchor = link.target.partition("#")
        if anchor.startswith("^"):
            return result("unsupported", "Obsidian block references are not checked")
        if not path:
            matches = [note]
        else:
            decoded = unquote(path).replace("\\", "/")
            if decoded.startswith("/") or ".." in PurePosixPath(decoded).parts:
                return result("unsupported", "Wikilinks must use a vault-relative name or path")
            name = decoded[:-3] if decoded.casefold().endswith(".md") else decoded
            # Root-relative exact path, else unique filename stem or path suffix.
            exact = [n for n in notes.values() if n.path.casefold().removesuffix(".md") == name.casefold()]
            matches = exact or [
                n for n in notes.values()
                if n.path.casefold().removesuffix(".md").endswith("/" + name.casefold())
            ]
            if not matches:
                return result("missing", "No scanned Markdown note matches this wikilink")
        if len(matches) > 1:
            return result("ambiguous", "Multiple notes: " + ", ".join(m.path for m in matches))
        if anchor and not _anchor_ok(matches[0], anchor, wiki=True):
            return result("missing_anchor", f"No heading matches in {matches[0].path}")
        return None

    try:
        parts = urlsplit(link.target)
    except ValueError:
        return result("unsupported", "Invalid URL syntax")
    if parts.scheme or parts.netloc:
        return None  # no HTTP probes, schemes or network activity
    if parts.path.startswith("/"):
        return result("unsupported", "Root-absolute links are not checked")
    decoded_path = unquote(parts.path)
    if "\x00" in decoded_path or "\\" in decoded_path:
        return result("unsupported", "NUL or backslash in link destination")
    target = root / note.path if not decoded_path else (root / note.path).parent / decoded_path
    # Validate each prefix on its original route before collapsing embedded '..'.
    # This prevents symlink/../x from being mistaken for a safe sibling.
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
            if cur.is_symlink():
                return result("symlink", "Local target traverses a symbolic link")
    checked, why = _below_root(root, cur)
    if checked is None:
        return result(why, "Local target cannot be checked safely")
    if not checked.exists():
        return result("missing", "Local target does not exist")
    if parts.fragment and checked.is_file() and checked.suffix.casefold() == ".md":
        rel = checked.relative_to(root).as_posix()
        target_note = notes.get(rel)
        if not target_note:
            return result("unsupported", "Target note was excluded or unreadable")
        if not _anchor_ok(target_note, parts.fragment, wiki=False):
            return result("missing_anchor", f"No heading matches in {rel}")
    elif parts.fragment:
        return result("unsupported", "Anchors are checked only in scanned Markdown notes")
    return None


def scan(root: Path, *, excludes: set[str] | None = None, wikilinks: bool = True) -> dict:
    """Scan a local directory without following symlinks or writing files."""
    if root.is_symlink():
        raise ValueError("scan root must not be a symlink")
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("scan root must be a directory")
    forbidden = DEFAULT_EXCLUDES | (excludes or set())
    notes: dict[str, Note] = {}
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
        dirs[:] = sorted(d for d in dirs if d not in forbidden and not (directory / d).is_symlink())
        for filename in sorted(files):
            path = directory / filename
            if filename in forbidden or path.suffix.casefold() != ".md" or path.is_symlink():
                continue
            rel = path.relative_to(root).as_posix()
            # Skip non-regular files (named pipes, devices, etc.).
            if not path.is_file():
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
    for note in notes.values():
        for link in note.links:
            try:
                issue = _target_issue(root, note, link, notes)
            except OSError:
                # A single malformed, overlong, or inaccessible filesystem
                # destination must not end an otherwise valid vault audit.
                issue = Issue(note.path, link.line, link.target, "unreadable",
                              "Local target could not be inspected")
            if issue:
                issues.append(issue)
    return {
        "schema_version": 1,
        "notes": [asdict(n) for n in sorted(notes.values(), key=lambda n: n.path)],
        "issues": [asdict(i) for i in sorted(issues, key=lambda i: (i.path, i.line, i.target, i.status))],
        "summary": {
            "notes": len(notes), "headings": sum(len(n.headings) for n in notes.values()),
            "links": sum(len(n.links) for n in notes.values()), "issues": len(issues),
        },
    }
