# IMPACTMIND Web Dashboard

React 18 + TypeScript + Vite + Tailwind CSS frontend for IMPACTMIND.

---

## Routes & Pages

| Route | Component | Purpose |
| --- | --- | --- |
| `/` | `OverviewPage` | Workspace health/metadata summary, risk band breakdown, recent runs, quick public repository clone, and ML risk model training/status panel |
| `/repositories` | `RepositoriesPage` | Register local allowlisted Git repositories or clone public HTTP(S) URLs, fast-forward pull updates, search, and unregister repositories |
| `/compare` | `ComparePage` | Launch an analysis in `proposed_files` (pre-commit edit/upload), `working_tree`, or `commits` mode with live repository file & commit history inspectors |
| `/history` | `HistoryPage` | Search, filter by status (`succeeded`, `running`, `queued`, `failed`) or risk category (`Low`, `Medium`, `High`), sort, and delete stored runs |
| `/analysis/:analysisId` | `AnalysisResultPage` | Live 750 ms stage progress polling (`diff` → `parse` → `graph` → `features` → `risk` → `tests`), followed by the full `AnalysisResultView` |

---

## Key Components

- **`AppShell` & `CommandPalette` (`src/components/AppShell.tsx`, `CommandPalette.tsx`):** Persistent navigation sidebar, API connectivity & ML status indicators, and `Ctrl/Cmd+K` quick-jump palette across pages, repositories, and recent analyses.
- **`AnalysisResultView` (`src/components/AnalysisResultView.tsx`):** Animated risk gauge, heuristic vs ML factor contributions, changed files & symbols, limitations/warnings, recommended test tiers, and one-click JSON/CSV report download.
- **`DependencyGraphPanel` (`src/components/DependencyGraphPanel.tsx`):** Interactive SVG dependency graph supporting `impact` vs `all` scope, `physics` vs `layered` layout, pan/zoom, and node inspection (capped at 48 rendered nodes for readability).
- **`AiExplanationPanel` (`src/components/AiExplanationPanel.tsx`):** Loads persisted AI explanations and chat history, generates structured explanations, and provides quick-prompt follow-up Q&A grounded in the analysis.

---

## Environment Configuration

Copy `web/.env.example` to `web/.env`:

```dotenv
VITE_API_BASE_URL=http://localhost:8000/api/v1
```

For single-origin production builds served directly by FastAPI (`web/dist`), set `VITE_API_BASE_URL=/api/v1` before running `npm run build`.

---

## Scripts

```powershell
cd web
npm install
npm run dev -- --host 127.0.0.1   # Start Vite dev server on port 5173
npm test                           # Run Vitest + Testing Library suite
npm run build                      # TypeScript check (tsc --noEmit) + Vite production build
```
