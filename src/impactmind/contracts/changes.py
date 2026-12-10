"""Code-change detection contracts."""

from __future__ import annotations

from typing import Literal

from impactmind.contracts.common import ChangeType, FrozenModel


class ChangedLine(FrozenModel):
    """One line in a diff hunk."""

    old_line: int | None = None
    new_line: int | None = None
    kind: Literal["added", "deleted", "context"]
    content: str


class FileChange(FrozenModel):
    """Normalised change record for a single file."""

    path: str
    old_path: str | None = None
    change_type: ChangeType
    insertions: int = 0
    deletions: int = 0
    language: str | None = None
    unsupported_language: bool = False
    binary: bool = False
    hunks: tuple[ChangedLine, ...] = ()


class DiffPayload(FrozenModel):
    """Raw, bounded unified diff produced by the Git layer.

    Kept as a typed hand-off so the changes domain never needs to import the
    repository domain (layered dependency rule in docs/01-architecture.md).
    """

    text: str
    source: Literal["commits", "working_tree", "proposed_files"]
    byte_size: int
    base_commit: str | None = None
    target_commit: str | None = None
