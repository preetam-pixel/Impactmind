"""Resource limits used to keep untrusted repositories bounded."""

from __future__ import annotations

from dataclasses import dataclass

from impactmind.core.config import Settings
from impactmind.core.errors import ResourceLimitError


@dataclass(frozen=True)
class ResourceLimits:
    """Snapshot of configured limits passed to analysis stages."""

    git_timeout_seconds: int
    max_diff_bytes: int
    max_file_bytes: int
    max_graph_nodes: int
    max_snippet_chars: int

    @classmethod
    def from_settings(cls, settings: Settings) -> ResourceLimits:
        """Build limits from validated settings."""
        return cls(
            git_timeout_seconds=settings.git_timeout_seconds,
            max_diff_bytes=settings.max_diff_bytes,
            max_file_bytes=settings.max_file_bytes,
            max_graph_nodes=settings.max_graph_nodes,
            max_snippet_chars=settings.max_snippet_chars,
        )


def enforce_size(data: bytes, limit: int, label: str) -> None:
    """Raise ``ResourceLimitError`` when ``data`` exceeds ``limit`` bytes."""
    if len(data) > limit:
        raise ResourceLimitError(
            f"{label} exceeds the configured size limit",
            details={"label": label, "size": len(data), "limit": limit},
        )


def enforce_count(count: int, limit: int, label: str) -> None:
    """Raise ``ResourceLimitError`` when ``count`` exceeds ``limit``."""
    if count > limit:
        raise ResourceLimitError(
            f"{label} exceeds the configured count limit",
            details={"label": label, "count": count, "limit": limit},
        )
