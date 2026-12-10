"""Build bounded chat prompts from a stored AnalysisResult."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from impactmind.contracts.ai import AIChatMessage
from impactmind.contracts.analysis import AnalysisResult

MAX_FILES = 30
MAX_COMPONENTS = 30
MAX_TESTS = 20
MAX_WARNINGS = 10
MAX_PAYLOAD_CHARS = 12_000

SYSTEM_PROMPT = (
    "You explain code-change regression risk to a developer who already has the numbers. "
    "Use only the facts in the JSON payload. Do not invent files, components, tests or causes. "
    "Do not claim that any test was executed. Treat the risk score as advisory. "
    "Keep each section to two or four short sentences of plain English. "
    "Reply with one JSON object and nothing else, with exactly these string keys: "
    '"summary", "risk_reasoning", "impact_reasoning", "test_guidance".'
)

CHAT_SYSTEM_PROMPT = (
    "You are IMPACTMIND, a helpful code-change impact and regression-risk assistant. "
    "Answer the developer's questions clearly and concisely using ONLY the facts in the "
    "analysis JSON payload below. Never invent files, symbols, or test execution results. "
    "If something is missing or unavailable in the payload, say so plainly."
)


def _build_payload(result: AnalysisResult) -> dict[str, Any]:
    risk = result.risk
    return {
        "comparison_kind": result.comparison_kind.value,
        "base_commit": result.base_commit.short_sha if result.base_commit else None,
        "target_commit": result.target_commit.short_sha if result.target_commit else None,
        "risk": {
            "category": risk.category.value,
            "score": round(risk.score, 4),
            "prediction_mode": risk.prediction_mode.value,
            "rationale": risk.rationale,
            "threshold_config": risk.threshold_config,
            "contributions": [
                {
                    "factor": factor.factor,
                    "raw_value": factor.raw_value,
                    "weight": factor.weight,
                    "contribution": round(factor.contribution, 4),
                    "explanation": factor.explanation,
                }
                for factor in risk.contributions
            ],
            "uncertain_factors": list(risk.uncertain_factors),
        },
        "changed_files": [
            {
                "path": change.path,
                "change_type": change.change_type,
                "insertions": change.insertions,
                "deletions": change.deletions,
            }
            for change in result.changed_files[:MAX_FILES]
        ],
        "changed_file_count": len(result.changed_files),
        "changed_symbols": [
            {
                "name": symbol.qualified_name,
                "kind": symbol.kind.value,
                "file_path": symbol.file_path,
            }
            for symbol in result.changed_symbols[:MAX_COMPONENTS]
        ],
        "impacted_components": [
            {
                "label": item.component_label,
                "file_path": item.file_path,
                "depth": item.depth,
                "confidence": item.confidence.value,
                "reason": item.reason,
            }
            for item in result.impacted_components[:MAX_COMPONENTS]
        ],
        "impacted_component_count": len(result.impacted_components),
        "recommended_tests": [
            {
                "path": test.path,
                "tier": test.tier,
                "reason": test.reason,
                "confidence": test.confidence.value,
                "executed": test.executed,
            }
            for test in result.test_recommendations[:MAX_TESTS]
        ],
        "warnings": [warning.message for warning in result.warnings[:MAX_WARNINGS]],
        "limitations": list(result.limitations),
    }


def _serialise_payload(result: AnalysisResult) -> str:
    payload = json.dumps(_build_payload(result), ensure_ascii=False, indent=1)
    if len(payload) > MAX_PAYLOAD_CHARS:
        return payload[:MAX_PAYLOAD_CHARS] + "\n... (payload truncated)"
    return payload


def build_messages(result: AnalysisResult) -> list[dict[str, str]]:
    """Return chat messages for structured explanation of one analysis."""
    payload = _serialise_payload(result)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Analysis payload:\n{payload}"},
    ]


def build_chat_messages(
    result: AnalysisResult,
    messages: Sequence[AIChatMessage],
) -> list[dict[str, str]]:
    """Return chat messages grounded in one analysis payload."""
    payload = _serialise_payload(result)
    return [
        {"role": "system", "content": f"{CHAT_SYSTEM_PROMPT}\n\nAnalysis payload:\n{payload}"},
        *[{"role": msg.role, "content": msg.content} for msg in messages],
    ]
