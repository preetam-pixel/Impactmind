# Configuration & Security

IMPACTMIND is configured through environment variables prefixed with `IMPACTMIND_` (and loaded from `.env` at the repository root when present) validated by `Settings` in [`src/impactmind/core/config.py`](../src/impactmind/core/config.py).

---

## 1. Environment Variables

### Core Server & Database

| Variable | Default | Description |
| --- | --- | --- |
| `IMPACTMIND_ENVIRONMENT` | `local` | One of `local`, `test`, `ci`, `staging`, `production` |
| `IMPACTMIND_DEBUG` | `false` | Enables debug behavior |
| `IMPACTMIND_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |
| `IMPACTMIND_LOG_JSON` | `true` | Emit structured JSON logs |
| `IMPACTMIND_API_PREFIX` | `/api/v1` | URL prefix for API routes (must start with `/`) |
| `IMPACTMIND_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed browser origins |
| `IMPACTMIND_DATABASE_URL` | `sqlite:///./data/impactmind.db` | SQLAlchemy SQLite connection URL (`sqlite` scheme required) |

### Repository Allowlist & Resource Limits

| Variable | Default | Description |
| --- | --- | --- |
| `IMPACTMIND_ALLOWED_REPO_ROOTS` | `""` (empty) | Semicolon- or comma-separated absolute parent directories under which repositories may be registered or cloned. **Empty denies all paths.** |
| `IMPACTMIND_GIT_TIMEOUT_SECONDS` | `30` | Timeout in seconds for local `git` commands (`clone` uses `max(git_timeout_seconds, 120)`) |
| `IMPACTMIND_MAX_DIFF_BYTES` | `52428800` (50 MiB) | Maximum unified diff / git output size |
| `IMPACTMIND_MAX_FILE_BYTES` | `2097152` (2 MiB) | Maximum source or proposed file size read during parsing/diffing |
| `IMPACTMIND_MAX_GRAPH_NODES` | `50000` | Maximum nodes/source files allowed in one dependency graph |
| `IMPACTMIND_MAX_SNIPPET_CHARS` | `2000` | Maximum snippet length retained in contracts |

### Risk Scoring & ML

| Variable | Default | Description |
| --- | --- | --- |
| `IMPACTMIND_RISK_WEIGHTS` | `{"change_size":0.30,"impact":0.45,"dependency_degree":0.25}` | JSON object of heuristic weights summing to `1.0` |
| `IMPACTMIND_RISK_THRESHOLDS` | `[0.34, 0.67]` | Two floats `0 <= low < high <= 1` (`"0.34,0.67"` or JSON list) |
| `IMPACTMIND_MODEL_DIR` | `models` | Directory storing `current.joblib` and `current.meta.json` |
| `IMPACTMIND_ML_ENABLED` | `true` | Enable ML scoring when a valid model artifact exists |

### Advisory AI (`IMPACTMIND_AI_*`, also accepts `IMPACTMIND_LLM_*` aliases)

| Variable | Default | Description |
| --- | --- | --- |
| `IMPACTMIND_AI_ENABLED` | `false` | Master switch for AI explanation & chat endpoints |
| `IMPACTMIND_AI_PROVIDER` | `openai_compatible` (`.env.example` sets `gemini`) | `gemini` or `openai_compatible` |
| `IMPACTMIND_AI_BASE_URL` | `https://api.openai.com/v1` (auto-switches to Google Generative Language `v1beta` if provider is `gemini` and base URL is untouched) | HTTP(S) provider base URL |
| `IMPACTMIND_AI_MODEL` | `""` | Provider model identifier (e.g., `gemini-3.5-flash-lite`) |
| `IMPACTMIND_AI_API_KEY` | `""` | Provider API key (`SecretStr`; optional only for localhost endpoints) |
| `IMPACTMIND_AI_TIMEOUT_SECONDS` | `45` | HTTP timeout in seconds for LLM requests |

### Frontend Build Variable (`web/.env`)

| Variable | Default | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | API base URL compiled into the Vite frontend bundle (use `/api/v1` for same-origin serving) |

---

## 2. Security Controls

Implemented in [`src/impactmind/core/security.py`](../src/impactmind/core/security.py) and [`src/impactmind/domain/repository/git.py`](../src/impactmind/domain/repository/git.py):

- **Strict Path Allowlisting (`validate_repository_path`)**
  - Rejects empty strings, NUL bytes, and paths longer than 4,096 characters before touching the filesystem.
  - Resolves symlinks (`Path.resolve(strict=must_exist)`) and requires both the requested path and the resolved `git rev-parse --show-toplevel` root to sit inside `IMPACTMIND_ALLOWED_REPO_ROOTS`.
  - Relative paths inside repositories (`validate_relative_repo_path`) reject NUL/control bytes, leading `/`, leading `-`, Windows drive prefixes, `.` / `..` traversal, and `.git` segments.
- **Git Reference Validation (`validate_ref_string`)**
  - Permits `[A-Za-z0-9._/\-@^{}~]+` up to 256 characters (`WORKING_TREE`/`WORKTREE` allowed only when explicitly enabled).
  - Rejects leading `-` (Git option injection), whitespace, `..`, `//`, `\`, `@{`, and `^{`.
- **Shell-Free Hardened Git Execution (`GitRunner`)**
  - Runs `subprocess.run(..., shell=False)` with an explicit argument list and `--end-of-options` / `--` separators.
  - Strips inherited `GIT_*`, `SSH_ASKPASS`, `SSH_AUTH_SOCK`, and `GIT_ASKPASS` variables and sets `GIT_TERMINAL_PROMPT=0`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_ATTR_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=<devnull>`, `GIT_LFS_SKIP_SMUDGE=1`, `LC_ALL=C`.
  - Disables hooks and external diff/filter drivers via inline config (`core.hooksPath=<devnull>`, `diff.external=""`, `filter.lfs.required=false`) and diff flags (`--no-ext-diff`, `--no-textconv`, `--no-color`, `--find-renames`).
- **Anonymous Public Clone Validation (`validate_git_clone_url`)**
  - Only allows `http://` or `https://` URLs with a valid host and repository path; rejects embedded credentials (`user:pass@`), query strings, fragments, whitespace, and leading `-`.
  - Clones into `<first_allowed_root>/_cloned/<slug>` using `core.hooksPath=<devnull>` and cleans up the directory if cloning or registration fails.
- **Bounded Resource Usage (`ResourceLimits`)**
  - Enforces timeouts, diff/output byte caps, per-file byte caps, binary-file (`\x00`) rejection, and graph node caps across every stage.
