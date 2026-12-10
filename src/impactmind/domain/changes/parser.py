"""Parse unified Git diffs into normalised ``FileChange`` records.

The parser is pure: it consumes a ``DiffPayload`` contract and never touches Git,
the filesystem or another domain. Quoted paths, rename headers, binary markers and
``\\ No newline`` annotations are handled explicitly.
"""

from __future__ import annotations

import re
from pathlib import Path

from impactmind.contracts.changes import ChangedLine, DiffPayload, FileChange
from impactmind.contracts.common import ChangeType
from impactmind.core.constants import (
    IGNORED_DIRECTORIES,
    IMPLEMENTED_LANGUAGES,
    LANGUAGE_BY_EXTENSION,
)
from impactmind.core.limits import ResourceLimits, enforce_size

_HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_SIMPLE_ESCAPES: dict[str, int] = {
    "a": 7,
    "b": 8,
    "t": 9,
    "n": 10,
    "v": 11,
    "f": 12,
    "r": 13,
    '"': 34,
    "\\": 92,
}


def _unquote_git_path(value: str) -> str:
    """Decode a Git C-style quoted path, including octal byte escapes."""
    if len(value) < 2 or not value.startswith('"') or not value.endswith('"'):
        return value

    inner = value[1:-1]
    raw = bytearray()
    index = 0
    while index < len(inner):
        char = inner[index]
        if char == "\\" and index + 1 < len(inner):
            following = inner[index + 1]
            if following in "01234567":
                end = index + 1
                octal = ""
                while end < len(inner) and end < index + 4 and inner[end] in "01234567":
                    octal += inner[end]
                    end += 1
                raw.append(int(octal, 8))
                index = end
                continue
            if following in _SIMPLE_ESCAPES:
                raw.append(_SIMPLE_ESCAPES[following])
            else:
                raw.extend(following.encode("utf-8"))
            index += 2
            continue
        raw.extend(char.encode("utf-8"))
        index += 1
    return raw.decode("utf-8", errors="replace")


def _tokenize_quoted(text: str) -> list[str]:
    """Split a Git header line on spaces, respecting double-quoted paths."""
    tokens: list[str] = []
    current: list[str] = []
    in_quote = False
    escaped = False
    for char in text:
        if escaped:
            current.append(char)
            escaped = False
            continue
        if char == "\\" and in_quote:
            current.append(char)
            escaped = True
            continue
        if char == '"':
            in_quote = not in_quote
            current.append(char)
            continue
        if char.isspace() and not in_quote:
            if current:
                tokens.append("".join(current))
                current = []
            continue
        current.append(char)
    if current:
        tokens.append("".join(current))
    return tokens


def _strip_ab_prefix(token: str) -> str:
    """Remove Git's ``a/`` / ``b/`` prefix and decode quoting."""
    value = _unquote_git_path(token)
    if value == "/dev/null":
        return value
    if len(value) > 2 and value[1] == "/" and value[0] in {"a", "b"}:
        return value[2:]
    return value


def _split_sections(text: str) -> list[list[str]]:
    """Group diff lines by ``diff --git`` file section."""
    sections: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            if current is not None:
                sections.append(current)
            current = [line]
        elif current is not None:
            current.append(line)
    if current is not None:
        sections.append(current)
    return sections


def _detect_language(path: str) -> tuple[str | None, bool]:
    """Return (language, unsupported_language) for a changed file path."""
    language = LANGUAGE_BY_EXTENSION.get(Path(path).suffix.lower())
    unsupported = language is None or language not in IMPLEMENTED_LANGUAGES
    return language, unsupported


def _path_parts(path: str) -> tuple[str, ...]:
    """Return normalised path segments for a POSIX-style Git path."""
    return tuple(part for part in path.replace("\\", "/").split("/") if part not in {"", "."})


def _is_ignored(path: str) -> bool:
    """True when any path segment is a generated/dependency directory."""
    return any(part in IGNORED_DIRECTORIES for part in _path_parts(path))


def _parse_hunks(lines: list[str], start: int) -> tuple[tuple[ChangedLine, ...], int, int]:
    """Parse hunk lines from ``start``; return (lines, insertions, deletions)."""
    hunks: list[ChangedLine] = []
    insertions = 0
    deletions = 0
    old_line = 0
    new_line = 0
    in_hunk = False

    for index in range(start, len(lines)):
        line = lines[index]
        if line.startswith("diff --git "):
            break
        header = _HUNK_HEADER.match(line)
        if header:
            old_line = int(header.group(1))
            new_line = int(header.group(3))
            in_hunk = True
            continue
        if not in_hunk:
            if line.startswith("Binary files ") or line.startswith("GIT binary patch"):
                break
            continue

        if line.startswith("\\ No newline at end of file"):
            continue
        marker = line[:1]
        if marker == " ":
            hunks.append(
                ChangedLine(
                    old_line=old_line or None,
                    new_line=new_line or None,
                    kind="context",
                    content=line[1:],
                )
            )
            old_line += 1
            new_line += 1
        elif marker == "+":
            hunks.append(
                ChangedLine(
                    old_line=None,
                    new_line=new_line or None,
                    kind="added",
                    content=line[1:],
                )
            )
            insertions += 1
            new_line += 1
        elif marker == "-":
            hunks.append(
                ChangedLine(
                    old_line=old_line or None,
                    new_line=None,
                    kind="deleted",
                    content=line[1:],
                )
            )
            deletions += 1
            old_line += 1
        else:
            # A non-hunk line ends the hunk block (e.g. a malformed section).
            break

    return tuple(hunks), insertions, deletions


def _parse_section(section: list[str]) -> FileChange | None:
    """Convert one ``diff --git`` section into a ``FileChange``."""
    tokens = _tokenize_quoted(section[0][len("diff --git ") :])
    if len(tokens) != 2:
        return None
    header_old = _strip_ab_prefix(tokens[0])
    header_new = _strip_ab_prefix(tokens[1])

    change_type = ChangeType.MODIFIED
    old_path: str | None = None
    new_path: str | None = None
    hunk_start = 0

    for index, line in enumerate(section[1:], start=1):
        if line.startswith("new file mode "):
            change_type = ChangeType.ADDED
        elif line.startswith("deleted file mode "):
            change_type = ChangeType.DELETED
        elif line.startswith("rename from "):
            change_type = ChangeType.RENAMED
            old_path = _unquote_git_path(line[len("rename from ") :])
        elif line.startswith("rename to "):
            new_path = _unquote_git_path(line[len("rename to ") :])
        elif line.startswith("@@"):
            hunk_start = index
            break
        elif line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            break

    if change_type is ChangeType.ADDED:
        new_path = new_path or header_new
        old_path = None
    elif change_type is ChangeType.DELETED:
        old_path = old_path or header_old
        new_path = None
    elif change_type is ChangeType.RENAMED:
        old_path = old_path or header_old
        new_path = new_path or header_new
    else:
        new_path = header_new
        old_path = None

    path = new_path if new_path is not None else old_path
    if path is None or path == "/dev/null" or _is_ignored(path):
        return None

    binary = any(
        line.startswith("Binary files ") or line.startswith("GIT binary patch")
        for line in section
    )
    language, unsupported = (None, True) if binary else _detect_language(path)
    hunks, insertions, deletions = ((), 0, 0) if binary else _parse_hunks(section, hunk_start)

    return FileChange(
        path=path,
        old_path=old_path,
        change_type=change_type,
        insertions=insertions,
        deletions=deletions,
        language=language,
        unsupported_language=unsupported,
        binary=binary,
        hunks=hunks,
    )


class DiffParser:
    """Bounded, deterministic parser for unified diffs."""

    def __init__(self, limits: ResourceLimits) -> None:
        self._limits = limits

    def parse(self, payload: DiffPayload) -> tuple[FileChange, ...]:
        """Parse a diff payload into ordered, normalised file changes."""
        enforce_size(
            payload.text.encode("utf-8", errors="replace"),
            self._limits.max_diff_bytes,
            "diff",
        )
        changes: list[FileChange] = []
        for section in _split_sections(payload.text):
            change = _parse_section(section)
            if change is not None:
                changes.append(change)
        return tuple(changes)
