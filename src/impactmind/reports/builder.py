"""JSON and CSV renderers over the same immutable AnalysisResult."""

from __future__ import annotations

import csv
import io

from impactmind.contracts.analysis import AnalysisResult


def build_json(result: AnalysisResult) -> str:
    """Return the full AnalysisResult as indented JSON."""
    return result.model_dump_json(indent=2)


def build_csv(result: AnalysisResult) -> str:
    """Return a flat, deterministic table projection of the result."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["section", "key", "value"])
    writer.writerow(["analysis", "analysis_id", str(result.analysis_id)])
    writer.writerow(["analysis", "repository_id", str(result.repository_id)])
    writer.writerow(["analysis", "schema_version", result.schema_version])
    writer.writerow(["analysis", "comparison_kind", result.comparison_kind.value])
    base_sha = result.base_commit.sha if result.base_commit else ""
    writer.writerow(["analysis", "base_commit", base_sha])
    writer.writerow(
        ["analysis", "target_commit", result.target_commit.sha if result.target_commit else ""]
    )
    writer.writerow(["analysis", "started_at", result.started_at.isoformat()])
    finished = result.finished_at.isoformat() if result.finished_at else ""
    writer.writerow(["analysis", "finished_at", finished])
    writer.writerow(["risk", "prediction_mode", result.prediction_mode.value])
    writer.writerow(["risk", "model_version", result.model_version or ""])
    writer.writerow(["risk", "score", f"{result.risk.score:.6f}"])
    writer.writerow(["risk", "category", result.risk.category.value])
    writer.writerow(["risk", "threshold_config", result.risk.threshold_config])
    writer.writerow(["risk", "rationale", result.risk.rationale])
    for factor in result.risk.contributions:
        writer.writerow(
            [
                "risk_factor",
                factor.factor,
                f"raw={factor.raw_value:g};normalised={factor.normalised_value:g};"
                f"weight={factor.weight:g};contribution={factor.contribution:g}",
            ]
        )
    for change in result.changed_files:
        writer.writerow(
            [
                "changed_file",
                change.path,
                f"type={change.change_type.value};insertions={change.insertions};"
                f"deletions={change.deletions};language={change.language or ''}",
            ]
        )
    for symbol in result.changed_symbols:
        writer.writerow(["changed_symbol", symbol.symbol_id, symbol.qualified_name])
    writer.writerow(
        ["dependency_evidence", "count", str(len(result.dependency_evidence))]
    )
    for evidence in result.dependency_evidence:
        writer.writerow(
            [
                "dependency_evidence",
                f"{evidence.source}->{evidence.target}",
                f"relation={evidence.relation.value};confidence={evidence.confidence.value};"
                f"provenance={evidence.provenance}",
            ]
        )
    writer.writerow(["impacted_component", "count", str(len(result.impacted_components))])
    for item in result.impacted_components:
        writer.writerow(
            [
                "impacted_component",
                item.component_id,
                f"label={item.component_label};file={item.file_path};depth={item.depth};"
                f"confidence={item.confidence.value};reason={item.reason}",
            ]
        )
    writer.writerow(["test_recommendation", "count", str(len(result.test_recommendations))])
    for recommendation in result.test_recommendations:
        writer.writerow(
            [
                "test_recommendation",
                recommendation.test_id,
                f"tier={recommendation.tier.value};path={recommendation.path};"
                f"executed={str(recommendation.executed).lower()};reason={recommendation.reason}",
            ]
        )
    for warning in result.warnings:
        writer.writerow(
            ["warning", warning.code, f"severity={warning.severity.value};{warning.message}"]
        )
    for limitation in result.limitations:
        writer.writerow(["limitation", "analysis", limitation])
    return output.getvalue()
