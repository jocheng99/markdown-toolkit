"""Bounded, non-evaluating subset of YAML frontmatter for common note metadata."""

from datetime import date, datetime
import json
import re

MAX_FRONTMATTER_LINES = 200
MAX_FRONTMATTER_CHARS = 16384


def _scalar(value: str) -> str | None:
    value = value.strip()
    if not value or len(value) > 1024:
        return None
    if value.startswith('"'):
        try:
            decoded = json.loads(value)
        except (ValueError, TypeError):
            return None
        if isinstance(decoded, str) and decoded.strip() and not any(
                0xD800 <= ord(c) <= 0xDFFF for c in decoded):
            return decoded.strip()
        return None
    if value.startswith("'"):
        if not re.fullmatch(r"'(?:[^']|'')*'", value):
            return None
        return value[1:-1].replace("''", "'").strip() or None
    if value[0] in "!&*{}[]|>":
        return None
    value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
    return value or None


def _flow_tags(value: str) -> list[str]:
    """A flat list of scalars, allowing commas inside quoted values."""
    if not (value.startswith("[") and value.endswith("]")):
        return []
    body = value[1:-1]
    parts, start, quote, escaped = [], 0, "", False
    for i, char in enumerate(body):
        if escaped:
            escaped = False
        elif quote == '"' and char == "\\":
            escaped = True
        elif quote:
            if char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char == ",":
            parts.append(body[start:i])
            start = i + 1
    if quote or escaped:
        return []
    parts.append(body[start:])
    return [tag for part in parts if (tag := _scalar(part))]


def frontmatter(lines: list[str]) -> tuple[int, dict]:
    """Read a leading, closed block within 200 lines and 16 Ki characters.

    Unrecognized/nested constructs are ignored, not parsed as general YAML.
    Return the number of skipped lines and metadata; never evaluate code.
    """
    if not lines or lines[0].strip() != "---":
        return 0, {}
    total = 0
    end = None
    for i, line in enumerate(lines[1:MAX_FRONTMATTER_LINES + 1], 1):
        total += len(line) + 1
        if total > MAX_FRONTMATTER_CHARS:
            break
        if line.strip() in ("---", "..."):
            end = i
            break
    if end is None:
        return 0, {}
    metadata: dict = {}
    tags: list[str] = []
    tag_block = False
    for line in lines[1:end]:
        item = re.fullmatch(r"[ \t]*-\s+(.+)", line)
        if item and tag_block:
            value = _scalar(item[1])
            if value:
                tags.append(value)
            continue
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        tag_block = False
        match = re.fullmatch(r"([A-Za-z][A-Za-z_-]*):[ \t]*(.*)", line)
        if not match:
            continue
        name, value = match[1].lower(), match[2].strip()
        if name == "tags":
            tag_block = not value
            if value.startswith("["):
                tags.extend(_flow_tags(value))
            elif value:
                if tag := _scalar(value):
                    tags.append(tag)
        elif name in ("title", "category", "date", "created", "updated") and name not in metadata:
            parsed = _scalar(value)
            if not parsed:
                continue
            if name in ("date", "created", "updated"):
                try:
                    if not re.match(r"^\d{4}-\d{2}-\d{2}(?:$|[T ])", parsed):
                        continue
                    if len(parsed) == 10:
                        date.fromisoformat(parsed)
                    else:
                        datetime.fromisoformat(parsed.replace("Z", "+00:00"))
                except ValueError:
                    continue
            metadata[name] = parsed
    if tags:
        tags = [tag.lstrip("#").strip() for tag in tags]
        metadata["tags"] = list(dict.fromkeys(tag for tag in tags if tag))[:128]
    return end + 1, metadata
