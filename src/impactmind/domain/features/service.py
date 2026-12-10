"""Feature engineering domain entry point used by orchestration."""

from __future__ import annotations

from datetime import UTC, datetime

from impactmind.contracts.features import FEATURE_NAMES, FeatureContext, FeatureSet
from impactmind.core.constants import FEATURE_SCHEMA_VERSION
from impactmind.core.errors import FeatureError
from impactmind.domain.features.extractors import EXTRACTORS


class FeatureService:
    """Extract the versioned, explicitly-available feature set for one analysis."""

    def extract(
        self, context: FeatureContext, *, extracted_at: datetime | None = None
    ) -> FeatureSet:
        """Build a FeatureSet, raising a typed error for an incomplete extractor registry."""
        missing = sorted(set(FEATURE_NAMES) - set(EXTRACTORS))
        if missing:
            raise FeatureError(
                "Feature extractor registry is incomplete", details={"missing": missing}
            )
        return FeatureSet(
            schema_version=FEATURE_SCHEMA_VERSION,
            values={name: EXTRACTORS[name](context) for name in FEATURE_NAMES},
            extracted_at=extracted_at if extracted_at is not None else datetime.now(UTC),
        )
