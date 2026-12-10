# Feature Extraction, Risk Scoring, ML, Test Mapping & AI

IMPACTMIND prioritizes **honesty and explainability**: unavailable measurements are explicitly flagged rather than silently zeroed, heuristic and ML scores are stored side by side, test recommendations never claim execution, and optional LLM output is strictly advisory.

---

## 1. Feature Extraction (`features-1.0`)

`FeatureService` runs 16 deterministic extractors (`src/impactmind/domain/features/extractors.py`). Each returns a `FeatureValue` with `value: float | None`, `available: bool`, `source: str`, and `reason_if_missing: str | None`.

| Feature | Source | Computation & Availability |
| --- | --- | --- |
| `changed_files` | `changes` | Count of changed files in the diff |
| `insertions` | `changes` | Total inserted lines across changed files |
| `deletions` | `changes` | Total deleted lines across changed files |
| `change_lines` | `changes` | `insertions + deletions` |
| `changed_functions` | `symbols` | Count of matched changed `function` and `method` symbols |
| `changed_classes` | `symbols` | Count of matched changed `class` symbols |
| `modified_files` | `changes` | Count of files with `change_type == "modified"` |
| `dependency_count` | `graph` | Sum of upstream dependencies across changed graph nodes (`available=False` if no graph metrics) |
| `dependency_depth` | `graph` | Maximum upstream dependency depth across changed nodes (`available=False` if no graph metrics) |
| `downstream_dependents` | `graph` | Impacted component count (or sum of downstream dependents) |
| `function_complexity` | `complexity` | Mean Python AST cyclomatic complexity of changed functions/methods (`available=False` if none or syntax error) |
| `class_complexity` | `complexity` | Mean method cyclomatic complexity across changed classes (`available=False` if none) |
| `change_frequency` | `history` | Number of prior commits (from up to 250 commits) touching any changed file (`available=False` if no prior history) |
| `code_ownership` | `ownership` | Share (`0..1`) of prior commits touching changed files authored by the top contributor (`available=False` if no prior history) |
| `historical_defects` | `history` | Optional external defect count (`available=False` by default) |
| `test_coverage` | `coverage` | Optional external coverage metric (`available=False` by default) |

All unavailable features are surfaced in `AnalysisResult.limitations` and `RiskExplanation.uncertain_or_unavailable`.

---

## 2. Heuristic Risk Engine

`HeuristicRiskEngine` (`src/impactmind/domain/risk/heuristic.py`) always runs on every analysis and populates `AnalysisResult.heuristic_risk` (and `AnalysisResult.risk` when in heuristic mode).

Each factor maps one feature onto `[0, 1]` using a saturation cap:

$$\text{normalised}(v, \text{cap}) = \min\left(1.0, \max\left(0.0, \frac{v}{\text{cap}}\right)\right)$$

| Factor | Feature | Default Weight | Saturation Cap |
| --- | --- | --- | --- |
| `change_size` | `change_lines` | `0.30` | `200.0` |
| `impact` | `downstream_dependents` | `0.45` | `20.0` |
| `dependency_degree` | `dependency_count` | `0.25` | `15.0` |

Weights are configurable via `IMPACTMIND_RISK_WEIGHTS` (must sum to `1.0`). The final score is the weighted sum clamped to `1.0`, classified against `IMPACTMIND_RISK_THRESHOLDS` (default `[0.34, 0.67]`):
- `score < 0.34` → `Low`
- `0.34 <= score < 0.67` → `Medium`
- `score >= 0.67` → `High`

---

## 3. Lightweight ML Risk Pipeline

`MLOrchestrator` (`src/impactmind/domain/orchestration/ml.py`) and `ml/pipeline.py` train and serve a binary regression-risk classifier using scikit-learn.

### Git-History Mining & Labeling
1. Walks up to `max_commits` (`20..500`, default `150`) consecutive commit transitions across one or more registered repositories in chronological order.
2. Computes the 14 `ML_FEATURE_NAMES` (`changed_files`, `insertions`, `deletions`, `change_lines`, `changed_functions`, `changed_classes`, `modified_files`, `dependency_count`, `dependency_depth`, `downstream_dependents`, `function_complexity`, `class_complexity`, `change_frequency`, `code_ownership`).
3. Labels commit $i$ as risky (`1`) using an SZZ-style lookahead window of `lookahead_commits` (`1..20`, default `5`): if any future commit in that window has a message matching `\b(fix|fixes|fixed|bug|hotfix|patch|revert|reverted|error|crash|broken|regression|issue)\b` and overlaps at least one file path changed in commit $i$.

### Training, Validation & Persistence
- **Minimum data gates:** Requires at least `16` labeled transitions, at least `3` positive and `3` negative labels, and both classes represented in the chronological training prefix.
- **Chronological hold-out evaluation:** Splits chronologically (`75%` train, `25%` test, bounded so train $\ge 10$ and test $\ge 4$) and records `accuracy`, `precision`, `recall`, `f1`, `roc_auc`, `positive_rate`, `train_samples`, and `test_samples`.
- **Candidate models:**
  - `logistic`: `StandardScaler` + `LogisticRegression(max_iter=1000, class_weight="balanced")`
  - `random_forest`: `RandomForestClassifier(n_estimators=80, max_depth=8, class_weight="balanced")`
- **Auto-selection (`algorithm="auto"`):** Uses up to 3-fold `StratifiedKFold` cross-validation scored by `f1` on the training split, then refits the winning model on 100% of samples.
- **Artifacts:** Saves `current.joblib` and `current.meta.json` under `IMPACTMIND_MODEL_DIR` (default `models/`).

### Inference & Fallback
- When `IMPACTMIND_ML_ENABLED=true`, `allow_ml=true`, and valid artifacts exist, `MLPredictor.predict` computes the positive-class probability (`0..1`), classifies it with `IMPACTMIND_RISK_THRESHOLDS`, and extracts the top 5 contributing features (`FactorContribution`).
- `AnalysisResult` preserves both `heuristic_risk` and `ml_risk` whenever ML runs. If the ML artifact is missing, disabled, or invalid, IMPACTMIND automatically falls back to `heuristic` mode (emitting an `ML_FALLBACK` warning if an existing artifact failed to load).

---

## 4. Test Recommendation Engine

`TestRecommendationService` (`src/impactmind/domain/tests/`) discovers tests via filename patterns (Python `test_*.py` / `*_test.py`, JS/TS `*.test.*` / `*.spec.*`, Java `*Test.java`, C# `*Test(s).cs`, Go `test_*.go`, PHP `*_test.php`, or generic `*test*`/`*spec*`). Python test files are parsed with `ast`; other languages use conservative regexes.

Recommendations are grouped into three tiers:
1. **`direct`** — Test imports a changed file/symbol, references a changed symbol token ($\ge 4$ chars), or matches the changed module name.
2. **`potential`** — Test references an impacted downstream component or is within $\le 2$ undirected hops on the dependency graph.
3. **`suggested_missing`** — Emitted for any changed file not covered by `direct` or `potential` tests, suggesting a target path such as `tests/test_<parent>_<stem>.py`.

`executed` is always `false` and `execution_result` is always `null`—IMPACTMIND never executes tests.

---

## 5. Advisory AI Explanations & Grounded Chat

`AIExplanationService` (`src/impactmind/infra/ai/service.py`) supports two providers via `IMPACTMIND_AI_PROVIDER`:
- **`gemini`** — Calls `{base_url}/models/{model}:generateContent` with `x-goog-api-key`.
- **`openai_compatible`** — Calls `{base_url}/chat/completions` with `Authorization: Bearer {api_key}` (optional when the base URL is `localhost`, `127.0.0.1`, or `::1`).

Prompt construction (`src/impactmind/infra/ai/prompt.py`) serializes a bounded JSON summary of the stored `AnalysisResult` (up to 30 changed files, 30 changed symbols/impacted components, 20 recommended tests, 10 warnings, capped at `12,000` characters) and instructs the model not to invent files, symbols, or test runs.
- **Structured explanation (`POST /api/v1/analyses/{id}/explanation`):** Requests a 4-key JSON reply (`summary`, `risk_reasoning`, `impact_reasoning`, `test_guidance`) with plain-text fallback.
- **Grounded chat (`POST /api/v1/analyses/{id}/chat`):** Answers up to 20 multi-turn messages grounded in the same analysis payload and persists history in SQLite.
