"""Change-detection domain entry point."""

from __future__ import annotations

from impactmind.contracts.changes import DiffPayload, FileChange
from impactmind.core.config import Settings
from impactmind.core.limits import ResourceLimits
from impactmind.domain.changes.parser import DiffParser


class ChangeService:
    """Normalise a bounded diff payload into typed file changes."""

    def __init__(self, settings: Settings) -> None:
        self._parser = DiffParser(ResourceLimits.from_settings(settings))

    def from_diff(self, payload: DiffPayload) -> tuple[FileChange, ...]:
        """Parse a Git-produced diff payload."""
        return self._parser.parse(payload)
