# API Reference

By default, API routes are mounted under `IMPACTMIND_API_PREFIX` (`/api/v1`). Health and info endpoints are mounted at **both** the root (`/health/live`, `/health/ready`, `/info`) and under `/api/v1`.

Interactive OpenAPI / Swagger documentation is served by FastAPI at `/docs` and ReDoc at `/redoc`.

---

## Health & Metadata

| Method | Path | Response Model | Description |
| --- | --- | --- | --- |
| `GET` | `/health/live` (and `/api/v1/health/live`) | `HealthProbeResponse` | Liveness check returning `status: "ok"` and `version`. |
| `GET` | `/health/ready` (and `/api/v1/health/ready`) | `HealthResponse` | Executes `SELECT 1` against SQLite; returns `status: "ok"` or `"degraded"`, `database`, `environment`, and `checked_at`. |
| `GET` | `/info` (and `/api/v1/info`) | `InfoResponse` | Returns `name`, `version`, `analysis_schema_version` (`analysis-1.0`), `feature_schema_version` (`features-1.0`), and `ai_configured`. |

---

## Repositories (`/api/v1/repositories`)

| Method | Path | Status | Request / Query | Response |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/repositories` | `201` | `RegisterRepositoryRequest` | `RepositoryResponse` |
| `POST` | `/api/v1/repositories/clone` | `201` | `CloneRepositoryRequest` | `RepositoryResponse` |
| `POST` | `/api/v1/repositories/{repository_id}/pull` | `200` | — | `RepositoryResponse` |
| `GET` | `/api/v1/repositories` | `200` | — | `list[RepositoryResponse]` |
| `GET` | `/api/v1/repositories/{repository_id}/history` | `200` | — | `list[CommitRef]` |
| `GET` | `/api/v1/repositories/{repository_id}/files` | `200` | — | `list[str]` |
| `GET` | `/api/v1/repositories/{repository_id}/file` | `200` | `?path=<relative_path>` | `RepositoryFileResponse` |
| `DELETE` | `/api/v1/repositories/{repository_id}` | `204` | — | Empty body |

### Request Schemas

- **`RegisterRepositoryRequest`**
  - `display_name`: `string` (`1..200` chars)
  - `path`: `string` (`1..4096` chars) — must resolve to a Git working tree inside `IMPACTMIND_ALLOWED_REPO_ROOTS`.
- **`CloneRepositoryRequest`**
  - `url`: `string` (`1..2048` chars) — public `http://` or `https://` Git URL without credentials, query, or fragment. Cloned into `<first_allowed_root>/_cloned/<slug>`.
  - `display_name`: `string | null` (optional, max 200 chars)
  - `depth`: `int | null` (default `50`, range `1..5000`, or `null` for full clone)

---

## Analyses (`/api/v1/analyses`)

| Method | Path | Status | Request / Query | Response |
| --- | --- | --- | --- | --- |
| `POST` | `/api/v1/analyses` | `202` | `CreateAnalysisRequest` | `AnalysisCreatedResponse` |
| `GET` | `/api/v1/analyses` | `200` | `?limit=100` (`1..500`) | `list[AnalysisSummary]` |
| `GET` | `/api/v1/analyses/{analysis_id}` | `200` | — | `AnalysisStatusResponse` |
| `GET` | `/api/v1/analyses/{analysis_id}/result` | `200` | — | `AnalysisResult` |
| `DELETE` | `/api/v1/analyses/{analysis_id}` | `204` | — | Empty body |

### `CreateAnalysisRequest`

```json
{
  "repository_id": "00000000-0000-0000-0000-000000000000",
  "base_ref": "HEAD~1",
  "target_ref": "HEAD",
  "proposed_files": [],
  "allow_ml": true
}
```

Mode selection rules:
- If `proposed_files` is non-empty (`[{ "path": "...", "content": "..." }]`), runs a **`proposed_files`** pre-commit analysis against the repository on disk.
- Else if both `base_ref` and `target_ref` are provided, runs a **`commits`** comparison.
- Else runs a **`working_tree`** comparison (tracked diffs relative to `HEAD` plus untracked non-ignored files).

Poll `GET /api/v1/analyses/{analysis_id}` until `status` is `"succeeded"` or `"failed"`, then fetch the full result from `GET /api/v1/analyses/{analysis_id}/result` (returns `409 Conflict` if not finished).

---

## Reports (`/api/v1/analyses/{analysis_id}/report`)

| Method | Path | Query | Response |
| --- | --- | --- | --- |
| `GET` | `/api/v1/analyses/{analysis_id}/report` | `?format=json` or `?format=csv` (default `json`) | File download (`analysis-{analysis_id}.json` or `.csv`) |

- **`json`:** Full indented `AnalysisResult` document (`application/json`).
- **`csv`:** Deterministic 3-column flat table (`section,key,value`) covering analysis metadata, risk score & factors, changed files, changed symbols, dependency evidence, impacted components, test recommendations, warnings, and limitations (`text/csv; charset=utf-8`).

---

## Advisory AI Explanations & Chat (`/api/v1/analyses/{analysis_id}/...`)

| Method | Path | Status | Request | Response |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/analyses/{analysis_id}/explanation` | `200` | — | `AIExplanation \| null` |
| `POST` | `/api/v1/analyses/{analysis_id}/explanation` | `200` | — | `AIExplanation` |
| `GET` | `/api/v1/analyses/{analysis_id}/chat` | `200` | — | `AIChatHistory` |
| `POST` | `/api/v1/analyses/{analysis_id}/chat` | `200` | `AIChatRequest` | `AIChatResponse` |
| `DELETE` | `/api/v1/analyses/{analysis_id}/chat` | `204` | — | Empty body |

- **`AIChatRequest`**: `{ "messages": [{ "role": "user" | "assistant", "content": "..." }] }` (`1..20` messages, each `1..4000` chars).
- Both explanations and chat histories are persisted per analysis in `analysis_ai_states`.

---

## ML Risk Model (`/api/v1/ml`)

| Method | Path | Status | Request | Response |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/ml/status` | `200` | — | `MLModelStatusResponse` |
| `POST` | `/api/v1/ml/train` | `200` | `MLTrainRequest` | `MLModelMetadata` |

### `MLTrainRequest`

```json
{
  "repository_id": null,
  "repository_ids": ["00000000-0000-0000-0000-000000000000"],
  "max_commits": 150,
  "lookahead_commits": 5,
  "algorithm": "auto"
}
```

- Provide at least one `repository_id` or `repository_ids` list (deduplicated in request order).
- `max_commits`: `20..500` (default `150`).
- `lookahead_commits`: `1..20` (default `5`).
- `algorithm`: `"auto" | "logistic" | "random_forest"` (default `"auto"`).

---

## Error Responses (RFC 9457 `ProblemDetail`)

All domain, validation, and infrastructure errors return a JSON `ProblemDetail` payload with a `correlation_id` matching the `X-Correlation-ID` response header:

```json
{
  "type": "about:blank",
  "title": "Path Not Allowed",
  "status": 403,
  "detail": "Repository path is outside the configured allowlist",
  "correlation_id": "...",
  "code": "PATH_NOT_ALLOWED",
  "details": {}
}
```

| Code | HTTP Status | Condition |
| --- | --- | --- |
| `PATH_NOT_ALLOWED` | `403` | Repository path is missing, malformed, escapes root, or not in `IMPACTMIND_ALLOWED_REPO_ROOTS` |
| `INVALID_REFERENCE` | `400` | Unsafe Git ref, invalid clone URL, invalid relative path, or duplicate/binary proposed file |
| `SECURITY_ERROR` | `400` | General path/reference security failure |
| `REPOSITORY_ERROR` | `400` | Repository validation error |
| `REPOSITORY_NOT_FOUND` / `ANALYSIS_NOT_FOUND` | `404` | Unknown repository or analysis UUID |
| `ANALYSIS_NOT_READY` | `409` | Requested result/report/AI endpoint before analysis finished (`succeeded`) |
| `RESOURCE_LIMIT_EXCEEDED` | `413` | Diff, file, git output, or graph node count exceeded configured limits |
| `INVALID_REPOSITORY` / `DIFF_ERROR` / `PARSING_ERROR` | `422` | Not a Git worktree, diff parse failure, or source parse error |
| `INSUFFICIENT_TRAINING_DATA` | `422` | Fewer than 16 commit transitions, `<3` positive or `<3` negative labels, or single-class training split |
| `VALIDATION_ERROR` | `422` | FastAPI / Pydantic request schema validation error |
| `GIT_COMMAND_FAILED` | `502` | `git` command failed, timed out, or clone required authentication |
| `AI_PROVIDER_ERROR` | `502` | Configured AI endpoint timed out, was unreachable, or returned non-200 / malformed JSON |
| `AI_NOT_CONFIGURED` | `503` | AI explanation/chat called while `IMPACTMIND_AI_ENABLED=false` or missing model/key |
| `MODEL_ARTIFACT_INVALID` | `503` | Stored `models/current.joblib` or `current.meta.json` could not be loaded/validated |
| `DATABASE_ERROR` | `503` | SQLite database failure |
| `CONFIGURATION_ERROR` / `GRAPH_ERROR` / `FEATURE_ERROR` / `RISK_ERROR` / `REPORT_ERROR` / `INTERNAL_ERROR` | `500` | Internal configuration or pipeline error |
