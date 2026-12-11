"""Health endpoint and API error mapping tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from impactmind.core.errors import PathNotAllowedError


def test_liveness_returns_ok(client: TestClient) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


def test_correlation_header_is_returned(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Correlation-ID": "client-id-42"})
    assert response.headers["X-Correlation-ID"] == "client-id-42"


def test_readiness_reports_database_ok(client: TestClient) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["environment"] == "test"


def test_health_routes_are_also_mounted_under_api_prefix(client: TestClient) -> None:
    """The frontend calls the prefixed paths; probes continue to use the root paths."""
    for path in ("/api/v1/health/live", "/api/v1/health/ready", "/api/v1/info"):
        response = client.get(path)
        assert response.status_code == 200, f"{path} returned {response.status_code}"


def test_info_endpoint_reports_schema_versions(client: TestClient) -> None:
    response = client.get("/info")
    assert response.status_code == 200
    body = response.json()
    assert body["analysis_schema_version"] == "analysis-1.0"
    assert body["feature_schema_version"] == "features-1.0"


def test_domain_error_maps_to_problem_response(client: TestClient) -> None:
    def raise_error() -> None:
        raise PathNotAllowedError("nope", details={"path": "/etc"})

    client.app.add_api_route("/_test/error", raise_error, methods=["GET"])  # type: ignore[attr-defined]
    response = client.get("/_test/error")
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == "PATH_NOT_ALLOWED"
    assert body["detail"] == "nope"
    assert body["correlation_id"]


def test_spa_static_serving_and_fallback(tmp_path, settings) -> None:
    from impactmind.api.main import create_app

    missing_dist = tmp_path / "missing-dist"
    app_without_dist = create_app(settings, frontend_dist_dir=missing_dist)
    with TestClient(app_without_dist) as no_dist_client:
        assert no_dist_client.get("/").status_code == 404
        assert no_dist_client.get("/health/live").status_code == 200

    dist_dir = tmp_path / "dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<html><body>IMPACTMIND SPA</body></html>", encoding="utf-8"
    )
    (dist_dir / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")

    app_with_dist = create_app(settings, frontend_dist_dir=dist_dir)
    with TestClient(app_with_dist) as spa_client:
        root_resp = spa_client.get("/")
        assert root_resp.status_code == 200
        assert "IMPACTMIND SPA" in root_resp.text

        route_resp = spa_client.get("/history")
        assert route_resp.status_code == 200
        assert "IMPACTMIND SPA" in route_resp.text

        asset_resp = spa_client.get("/assets/app.js")
        assert asset_resp.status_code == 200
        assert "console.log('ok');" in asset_resp.text

        # API/health routes remain untouched
        assert spa_client.get("/health/ready").status_code == 200
        assert spa_client.get("/api/v1/nonexistent").status_code == 404
