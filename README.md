# IMPACTMIND

Explainable code-change impact analysis, dependency graph exploration, and dual Heuristic + ML regression-risk assessment for local Python Git repositories.

> **Static analysis only:** IMPACTMIND never executes repository code, Git hooks, external diff drivers, or tests. Every impact path, risk contribution, and test recommendation is derived statically and backed by explicit evidence.

---

## Key Capabilities

- **Repository Management & Safe Git Inspection**
  - Register local Git repositories under an allowlisted root (`IMPACTMIND_ALLOWED_REPO_ROOTS`), or clone public `http://` / `https://` repositories without credentials (`POST /api/v1/repositories/clone`) and fast-forward pull updates (`POST /api/v1/repositories/{id}/pull`).
  - Browse commit history and supported source files directly from the API and web UI.
- **Three Comparison Modes**
  - **Commit-to-commit (`commits`):** Compare any two Git refs (`base_ref` and `target_ref`).
  - **Working tree (`working_tree`):** Inspect staged, unstaged, and untracked changes against `HEAD`.
  - **Pre-commit proposed files (`proposed_files`):** Edit or upload candidate files in the browser before committing and preview their exact diff, blast radius, and risk score.
- **AST Dependency & Transitive Impact Graph**
  - Parses Python modules with the standard-library `ast` module (`python-ast-1.0`) to extract modules, classes, functions, methods, imports, calls, and inheritance.
  - Builds a directed graph (`DiGraph` / NetworkX) with confidence levels (`confirmed`, `inferred`, `unknown`) and propagates transitive impact with shortest-path edge evidence.
- **Dual Explainable Risk Scoring (Heuristic + Git-History ML)**
  - **Heuristic Risk Engine:** Transparent weighted sum of normalised `change_lines`, `downstream_dependents`, and `dependency_count` with configurable weights and `[0.34, 0.67]` category bands (`Low`, `Medium`, `High`).
  - **Optional ML Classifier:** Mines chronological commit history across one or more registered repositories using SZZ-style lookahead fix-commit labeling, trains a `LogisticRegression` or `RandomForestClassifier` (auto-selected via stratified cross-validation on F1), and persists `models/current.joblib` + `models/current.meta.json`. Falls back cleanly to heuristic mode when disabled, unavailable, or `allow_ml=false`.
- **Evidence-Backed Test Recommendations**
  - Discovers repository test files (`pytest`/`unittest`, JS/TS, Java, C#, Go, PHP naming conventions) and ranks recommendations into `direct`, `potential`, and `suggested_missing` tiers without executing tests.
- **Interactive Web Dashboard & Reports**
  - React + TypeScript + Tailwind UI with Overview, Repositories, New Analysis (Compare), History, Analysis Result (interactive physics/layered dependency graph, risk gauge, factor breakdown, test list), and `Ctrl/Cmd+K` Command Palette.
  - Export full-fidelity JSON or flat-table CSV reports (`GET /api/v1/analyses/{id}/report?format=json|csv`).
- **Optional Advisory AI Explanations & Grounded Chat**
  - Supports **Google Gemini** (`gemini`) and **OpenAI-compatible / local** (`openai_compatible`) endpoints to generate a structured 4-section explanation and persist multi-turn grounded Q&A about a stored analysis. Strictly advisory—never modifies the risk score.

---

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.11–3.12 (`>=3.11,<3.13`), FastAPI, Uvicorn, Pydantic v2, pydantic-settings, SQLAlchemy 2.0 (SQLite), NetworkX, GitPython / shell-free `git` subprocesses, scikit-learn, NumPy, joblib, httpx |
| **Frontend** | React 18, TypeScript 5, Vite 5, React Router 6, Tailwind CSS 3 |
| **Quality & Testing** | pytest, pytest-cov, pytest-asyncio, Ruff, mypy (strict + `pydantic.mypy`), Vitest, Testing Library |

---

## Quick Start

### 1. Backend setup (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Edit `.env` and set `IMPACTMIND_ALLOWED_REPO_ROOTS` to the parent directory containing the local Git repositories you want IMPACTMIND to inspect (empty denies all paths by default):

```dotenv
IMPACTMIND_ALLOWED_REPO_ROOTS=D:\PROJECTS
```

Start the API server:

```powershell
.\.venv\Scripts\python.exe -m uvicorn impactmind.api.main:app --reload --host 127.0.0.1 --port 8000
```

On macOS / Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python` and `Copy-Item` with `cp`.

### 2. Frontend setup (development server)

```powershell
cd web
Copy-Item .env.example .env
npm install
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. Interactive API docs are available at `http://127.0.0.1:8000/docs`.

### Single-origin production serving

When `web/dist` has been built (`npm run build` inside `web/`), FastAPI automatically serves the compiled SPA and static assets for non-API routes—no separate frontend server is required in production. See [`web/README.md`](web/README.md) for details.

---

## Optional: Training the ML Risk Model

IMPACTMIND works out of the box in heuristic mode. To train a repository-specific ML classifier from Git history:

1. Register one or more local or cloned repositories via the UI (`/repositories`) or `POST /api/v1/repositories`.
2. From the **Overview** page (`/`), select one or more repositories in the **ML Risk Model** panel and click **Train model**, or call `POST /api/v1/ml/train`:

```json
{
  "repository_ids": ["<uuid>"],
  "max_commits": 150,
  "lookahead_commits": 5,
  "algorithm": "auto"
}
```

Trained artifacts are saved to `IMPACTMIND_MODEL_DIR` (default `models/current.joblib` and `models/current.meta.json`). Set `IMPACTMIND_ML_ENABLED=false` to force heuristic-only scoring globally, or pass `"allow_ml": false` per analysis request.

---

## Optional: Advisory AI Explanations & Grounded Chat

AI features are **disabled by default**. To enable them, set the following keys in `.env`:

### Option A — Google Gemini (default in `.env.example`)

```dotenv
IMPACTMIND_AI_ENABLED=true
IMPACTMIND_AI_PROVIDER=gemini
IMPACTMIND_AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
IMPACTMIND_AI_MODEL=gemini-3.5-flash-lite
IMPACTMIND_AI_API_KEY=<your-google-ai-studio-key>
```

### Option B — OpenAI-compatible or local LLM server

```dotenv
IMPACTMIND_AI_ENABLED=true
IMPACTMIND_AI_PROVIDER=openai_compatible
IMPACTMIND_AI_BASE_URL=http://127.0.0.1:11434/v1
IMPACTMIND_AI_MODEL=<model-id>
# Optional when base URL is localhost / 127.0.0.1 / ::1
IMPACTMIND_AI_API_KEY=<your-key>
```

Once enabled, the analysis result screen exposes **Generate AI explanation** (`POST /api/v1/analyses/{id}/explanation`) and a persisted follow-up Q&A panel (`POST /api/v1/analyses/{id}/chat`). Only a bounded summary (up to 12,000 characters) of the stored `AnalysisResult` is sent to the provider.

---

## Project Structure

```text
IMPACTMIND/
├── .env.example                 # Backend & Vite example environment variables
├── pyproject.toml               # Python package metadata, Ruff, mypy, and pytest config
├── data/                        # Default SQLite database directory (impactmind.db)
├── models/                      # Persisted ML risk artifact (current.joblib & current.meta.json)
├── docs/                        # Detailed architecture, API, ML/AI, and security docs
├── src/impactmind/
│   ├── api/                     # FastAPI app factory, CORS/SPA/correlation middleware, REST routes
│   ├── contracts/               # Frozen Pydantic v2 schemas & AnalysisResult integration backbone
│   ├── core/                    # Settings, constants, RFC 9457 errors, limits, logging, security
│   ├── domain/
│   │   ├── changes/             # Unified diff parser
│   │   ├── parsing/             # Language parser registry & Python AST adapter
│   │   ├── graph/               # DiGraph, edge builder, transitive impact & metrics
│   │   ├── features/            # 16 availability-tracked feature extractors & complexity
│   │   ├── risk/                # Weighted heuristic risk engine & RiskService
│   │   ├── tests/               # Static test discovery & evidence-backed test mapper
│   │   ├── repository/          # Allowlisted GitRunner, clone/pull, diffs & commit logs
│   │   └── orchestration/       # AnalysisOrchestrator (6-stage pipeline) & MLOrchestrator
│   ├── infra/
│   │   ├── ai/                  # Gemini & OpenAI-compatible clients, bounded prompts, AI service
│   │   └── db/                  # SQLAlchemy 2.0 SQLite engine, ORM models, repository store
│   ├── ml/                      # Chronological trainer, evaluator & inference wrapper
│   └── reports/                 # JSON & CSV report builders over AnalysisResult
├── tests/                       # Unit, integration, API, contract, security & architecture tests
└── web/                         # React + TypeScript + Vite + Tailwind frontend
```

---

## Verification

Run the full backend and frontend checks after making changes:

```powershell
# Backend tests, lint, and strict type checking
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m mypy src/impactmind

# Frontend tests and production typecheck/build
cd web
npm test
npm run build
```

---

## Documentation Index

- **[`docs/01-architecture.md`](docs/01-architecture.md)** — Layered monolith dependency rules, 6-stage analysis pipeline, SQLite schema, and middleware.
- **[`docs/02-api-reference.md`](docs/02-api-reference.md)** — Complete `/api/v1` REST endpoints, request/response contracts, and RFC 9457 error codes.
- **[`docs/03-risk-ml-and-ai.md`](docs/03-risk-ml-and-ai.md)** — Feature set (`features-1.0`), heuristic scoring math, ML training/evaluation, test mapping, and AI grounding.
- **[`docs/04-configuration-and-security.md`](docs/04-configuration-and-security.md)** — All `IMPACTMIND_*` settings, path allowlist, shell-free Git hardening, and resource limits.
- **[`web/README.md`](web/README.md)** — Frontend pages, interactive components, API client, and Vite configuration.
