"""Download endpoints for reports generated from a stored AnalysisResult."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from impactmind.api.deps import AnalysisOrchestrator, get_db_session, get_orchestrator
from impactmind.contracts.analysis import AnalysisResult
from impactmind.contracts.api import ReportFormat
from impactmind.reports.builder import build_csv, build_json

router = APIRouter(prefix="/analyses", tags=["reports"])

_MEDIA_TYPES: dict[str, str] = {
    "json": "application/json",
    "csv": "text/csv; charset=utf-8",
}


def render_report_response(
    result: AnalysisResult,
    *,
    filename_stem: str,
    report_format: ReportFormat,
) -> Response:
    """Serialize an AnalysisResult into a JSON or CSV download response."""
    content = build_csv(result) if report_format == "csv" else build_json(result)
    return Response(
        content=content.encode("utf-8"),
        media_type=_MEDIA_TYPES[report_format],
        headers={
            "Content-Disposition": f'attachment; filename="{filename_stem}.{report_format}"'
        },
    )


@router.get("/{analysis_id}/report")
def download_report(
    analysis_id: UUID,
    session: Annotated[Session, Depends(get_db_session)],
    orchestrator: Annotated[AnalysisOrchestrator, Depends(get_orchestrator)],
    format: Annotated[ReportFormat, Query()] = "json",
) -> Response:
    """Render JSON (full fidelity) or CSV (flat tables)."""
    result = orchestrator.result(session, analysis_id)
    return render_report_response(
        result,
        filename_stem=f"analysis-{analysis_id}",
        report_format=format,
    )
