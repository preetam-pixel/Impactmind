# Architecture

IMPACTMIND is structured as a **layered monolith** in Python (`src/impactmind`) paired with a single-page React frontend (`web`). Layer boundaries are enforced automatically by [`tests/architecture/test_import_policy.py`](../tests/architecture/test_import_policy.py).

---

## 1. Layered Dependency Rules

Every internal import under `impactmind.*` is validated via AST inspection in the architecture test suite:

| Package | Permitted `impactmind.*` Imports | Responsibility |
| --- | --- | --- |
| `impactmind.core` | `impactmind.core` | Settings, constants, typed errors, resource limits, logging, path/ref/URL security |
| `impactmind.contracts` | `impactmind.contracts`, `impactmind.core.constants` | Immutable Pydantic v2 schemas (`FrozenModel`) and `AnalysisResult` |
| `impactmind.domain.<subpkg>` | `impactmind.core`, `impactmind.contracts`, `impactmind.domain.<subpkg>` | Isolated domain capabilities (`repository`, `changes`, `parsing`, `graph`, `features`, `risk`, `tests`) |
| `impactmind.infra` | `impactmind.infra`, `impactmind.core`, `impactmind.contracts` | SQLite ORM persistence (`infra.db`) and advisory LLM client/prompts (`infra.ai`) |
| `impactmind.ml` | `impactmind.ml`, `impactmind.core`, `impactmind.contracts`, `impactmind.infra` | Scikit-learn model training, evaluation, persistence, and scoring |
| `impactmind.reports` | `impactmind.contracts`, `impactmind.core` | Deterministic JSON and CSV rendering from `AnalysisResult` |
| `impactmind.domain.orchestration` | `impactmind.contracts`, `impactmind.core`, `impactmind.domain`, `impactmind.infra`, `impactmind.ml` | Coordinates domain stages, persistence, and ML inference (`AnalysisOrchestrator`, `MLOrchestrator`) |
| `impactmind.api` | `impactmind.api`, `impactmind.contracts`, `impactmind.core`, `impactmind.domain.orchestration`, `impactmind.infra`, `impactmind.reports`, `impactmind` | FastAPI app factory, middleware, exception handlers, and HTTP routes |

```text
                       ┌────────────────────┐
                       │   impactmind.api   │
                       └─────────┬──────────┘
                                 │
          ┌──────────────────────┼──────────────────────┐
          ▼                      ▼                      ▼
┌───────────────────┐  ┌──────────────────┐  ┌────────────────────┐
│ domain.orchestr.  │  │ impactmind.infra │  │ impactmind.reports │
└─────────┬─────────┘  └────────┬─────────┘  └─────────┬──────────┘
          │                     │                      │
   ┌──────┴──────┬──────────────┼──────────┐           │
   ▼             ▼              ▼          │           │
┌──────────┐  ┌──────┐          │          │           │
│ domain.* │  │  ml  │──────────┘          │           │
└────┬─────┘  └──┬───┘                     │           │
     │           │                         │           │
     └───────────┴──────────────┬──────────┴───────────┘
                                ▼
                     ┌──────────────────────┐
                     │ impactmind.contracts │
                     └──────────┬───────────┘
                                ▼
                     ┌──────────────────────┐
                     │   impactmind.core    │
                     └──────────────────────┘
```

Key architectural invariants:
- **Domain isolation:** Sibling domain packages (`changes`, `parsing`, `graph`, `features`, `risk`, `tests`, `repository`) never import one another. They communicate solely through `contracts` assembled by `domain.orchestration`.
- **No direct domain imports in `api`:** HTTP routes depend only on `AnalysisOrchestrator`, `MLOrchestrator`, `AIExplanationService`, `reports`, and `infra.db` helpers.
- **No code execution:** Parsing uses Python's `ast` module; Git calls run with `shell=False`, disabled hooks, and disabled external diff/textconv drivers; test discovery never executes tests.

---

## 2. Six-Stage Analysis Pipeline

When `POST /api/v1/analyses` is accepted (`202 Accepted`), `AnalysisOrchestrator.execute` transitions the run from `queued` to `running` and executes six timed stages (`stage_timings_ms`):

1. **`diff` (`RepositoryService` + `ChangeService`)**
   - Resolves one of three comparison modes:
     - `proposed_files`: Synthesizes a unified diff against current working-tree files on disk for pre-commit inspection.
     - `commits`: Runs `git diff` between validated `base_ref` and `target_ref`.
     - `working_tree`: Diffs tracked working-tree changes against `HEAD` plus untracked non-ignored files.
   - Parses the bounded `DiffPayload` into typed `FileChange` records and line hunks.
2. **`parse` (`ParsingService` + `PythonAdapter`)**
   - Collects supported `.py` files (skipping `IGNORED_DIRECTORIES`, dot-directories, binary files, and files exceeding `max_file_bytes`, capped at `max_graph_nodes`).
   - Applies any `proposed_files` in-memory overrides before parsing.
   - Maps diff hunk line numbers onto symbol line spans (`CLASS`, `FUNCTION`, `METHOD`) and falls back to module/file level when no granular symbol spans match.
3. **`graph` (`GraphService` + `GraphBuilder`)**
   - Constructs a directed graph (`DiGraph` backed by NetworkX) with `file`, `module`, `class`, `function`, and `method` nodes and `defines`, `imports`, `calls`, `inherits`, and `references` edges.
   - Propagates transitive impact (`compute_impact`) from changed symbols/files to downstream dependents, recording shortest-path edge evidence and minimum path confidence.
   - Computes per-node `GraphMetrics` (`dependency_count`, `dependency_depth`, `downstream_dependents`, `cycle_member`).
4. **`features` (`FeatureService`)**
   - Computes mean cyclomatic complexity across changed functions/methods and classes (`python_cyclomatic_complexity`).
   - Reads up to 250 prior commits (`read_commit_file_log`) for `change_frequency` and `code_ownership`.
   - Produces a versioned `FeatureSet` (`features-1.0`) containing 16 `FeatureValue` entries, each marked with `available: bool` and `reason_if_missing` when unavailable.
5. **`risk` (`RiskService` + `MLPredictor`)**
   - Always computes the transparent `heuristic_risk` (`HeuristicRiskEngine`).
   - When `IMPACTMIND_ML_ENABLED=true` and `models/current.joblib` + `models/current.meta.json` are present, computes `ml_risk`.
   - If `allow_ml=true` and ML succeeds, `risk` and `prediction_mode` use the ML result; otherwise `risk` uses the heuristic result (with a `ML_FALLBACK` warning if loading/scoring a present artifact failed).
6. **`tests` (`TestRecommendationService`)**
   - Discovers repository test files (`discover_tests`) and maps them to changed files, changed symbols, and impacted components (`map_tests_to_changes`) using imports, symbol references, filename matching, and up to 2-hop graph distance.
   - Emits `direct`, `potential`, and `suggested_missing` recommendations with `executed=False`.

Upon completion, the full `AnalysisResult` (`analysis-1.0`) is serialized into SQLite and the run status becomes `succeeded` (or `failed` with `error_detail` on error).

---

## 3. SQLite Persistence Schema

Tables are initialized on FastAPI startup via `init_database` (`SQLAlchemy 2.0`, SQLite with `PRAGMA foreign_keys=ON`):

| Table | ORM Class | Purpose |
| --- | --- | --- |
| `repositories` | `RepositoryRecord` | Registered local or cloned Git repositories (`id`, `display_name`, `root_path`, `default_branch`, `created_at`) |
| `analysis_runs` | `AnalysisRunRecord` | Execution status, comparison kind, commits, timings, serialized `result_json`, warnings, limitations, and errors (`ON DELETE CASCADE` from `repositories`) |
| `analysis_ai_states` | `AnalysisAIRecord` | Cached `explanation_json`, `chat_messages_json`, `chat_model`, and `updated_at` (`ON DELETE CASCADE` from `analysis_runs`) |

On startup (`lifespan` in `impactmind/api/main.py`), `reconcile_interrupted_analyses` marks any leftover `queued` or `running` rows from a crashed/restarted process as `failed`.

---

## 4. Middleware & Single-Origin SPA Serving

The FastAPI application (`create_app` in `src/impactmind/api/main.py`) installs:
- **CORS Middleware:** Allows `GET`, `POST`, `DELETE`, and `OPTIONS` from `IMPACTMIND_CORS_ORIGINS`.
- **Correlation ID Middleware:** Reads `X-Correlation-ID` (or generates a UUIDv4), binds it to structured logs, and echoes `X-Correlation-ID` on every HTTP response.
- **SPA Fallback Middleware:** For `GET`/`HEAD` requests returning 404 outside reserved prefixes (`/api`, `/health`, `/info`, `/docs`, `/redoc`, `/openapi.json`, `/_test`), serves matching static assets from `web/dist` or falls back to `web/dist/index.html` when built.
- **RFC 9457 Exception Handlers:** Converts `ImpactMindError`, `RequestValidationError`, `SQLAlchemyError`, and unhandled exceptions into uniform `ProblemDetail` JSON payloads.
