"""Test-recommendation contracts."""

from __future__ import annotations

from pydantic import model_validator

from impactmind.contracts.common import Confidence, EvidenceRef, FrozenModel, RecommendationTier


class DiscoveredTest(FrozenModel):
    """A test file found by convention, with code references extracted from it.

    Paths are repository-relative with POSIX separators. ``imports`` and ``symbols``
    are only references actually observed in the file; a test whose content cannot be
    parsed keeps its filename evidence and reports no textual references.
    """

    path: str
    module_name: str
    framework: str
    imports: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    test_names: tuple[str, ...] = ()


class TestRecommendation(FrozenModel):
    """A recommended test with evidence and execution state."""

    test_id: str
    path: str
    tier: RecommendationTier
    reason: str
    evidence: tuple[EvidenceRef, ...] = ()
    confidence: Confidence
    executed: bool = False
    execution_result: str | None = None

    @model_validator(mode="after")
    def _validate_execution_state(self) -> TestRecommendation:
        """An execution claim requires a real result; suggestions can never claim one."""
        if self.executed and not self.execution_result:
            raise ValueError("executed=True requires a real execution_result")
        if not self.executed and self.execution_result is not None:
            raise ValueError("execution_result requires executed=True from a controlled run")
        return self
