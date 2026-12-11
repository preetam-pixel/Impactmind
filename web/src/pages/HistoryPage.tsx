import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiClient } from '../api/client';
import { Dialog } from '../components/Dialog';
import {
  IconArrowRight,
  IconFilter,
  IconGitCommit,
  IconHistory,
  IconSearch,
  IconTrash,
} from '../components/icons';
import { useToast } from '../components/Toast';
import {
  Badge,
  Button,
  buttonStyles,
  EmptyState,
  ErrorNote,
  formatDate,
  formatRelative,
  PageHeader,
  Panel,
  RiskBadge,
  shortId,
  Skeleton,
  SlidingTabs,
  StatusBadge,
} from '../components/ui';
import { useApiResource } from '../hooks/useApiResource';
import type { AnalysisStatus, RiskCategory } from '../types/api';

type StatusFilter = 'all' | AnalysisStatus;
type RiskFilter = 'all' | RiskCategory;
type SortOrder = 'newest' | 'oldest';

const STATUS_FILTERS: { value: StatusFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'succeeded', label: 'Succeeded' },
  { value: 'running', label: 'Running' },
  { value: 'queued', label: 'Queued' },
  { value: 'failed', label: 'Failed' },
];

const RISK_FILTERS: RiskFilter[] = ['all', 'Low', 'Medium', 'High'];

export function HistoryPage() {
  const resource = useApiResource((signal) => apiClient.listAnalyses(signal), []);
  const { notify } = useToast();
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState<StatusFilter>('all');
  const [risk, setRisk] = useState<RiskFilter>('all');
  const [order, setOrder] = useState<SortOrder>('newest');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const analyses = resource.data ?? [];

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const rows = analyses.filter((item) => {
      const matchesQuery =
        !needle ||
        item.analysis_id.toLowerCase().includes(needle) ||
        item.repository_id.toLowerCase().includes(needle);
      const matchesStatus = status === 'all' || item.status === status;
      const matchesRisk = risk === 'all' || item.risk_category === risk;
      return matchesQuery && matchesStatus && matchesRisk;
    });
    return [...rows].sort((a, b) => {
      const delta = new Date(a.started_at).getTime() - new Date(b.started_at).getTime();
      return order === 'newest' ? -delta : delta;
    });
  }, [analyses, query, status, risk, order]);

  const filtersActive = query.trim() !== '' || status !== 'all' || risk !== 'all';

  function clearFilters() {
    setQuery('');
    setStatus('all');
    setRisk('all');
  }

  async function onConfirmDelete() {
    if (!confirmDeleteId) return;
    setDeleting(true);
    try {
      await apiClient.deleteAnalysis(confirmDeleteId);
      notify(`Deleted analysis ${shortId(confirmDeleteId)}.`);
      setConfirmDeleteId(null);
      resource.refresh();
    } catch (error: unknown) {
      notify(error instanceof Error ? error.message : 'Failed to delete analysis', 'error');
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Workspace"
        title="Analysis history"
        description="Every stored analysis run, newest first, with its risk outcome."
        actions={
          <Link to="/compare" className={buttonStyles('primary', 'md')}>
            New analysis
            <IconArrowRight className="h-4 w-4" />
          </Link>
        }
      />

      <Panel
        title={`${filtered.length === 1 ? '1 run' : `${filtered.length} runs`}`}
        subtitle={
          analyses.length === 0
            ? 'Stored runs from the analysis API'
            : `${analyses.length} total · ${filtersActive ? 'filtered' : 'no filters applied'}`
        }
        actions={
          filtersActive ? (
            <Button variant="ghost" size="sm" onClick={clearFilters}>
              Clear filters
            </Button>
          ) : null
        }
        bodyClassName="p-0"
      >
        <div className="flex flex-col gap-3 border-b border-line p-4 xl:flex-row xl:items-center">
          <div className="relative min-w-0 flex-1">
            <IconSearch className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search by analysis or repository id"
              aria-label="Search analyses"
              className="h-9 w-full rounded-[10px] border border-line bg-raised pl-9 pr-3 text-xs text-ink placeholder:text-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <SlidingTabs
              ariaLabel="Filter by status"
              compact
              value={status}
              onChange={setStatus}
              options={STATUS_FILTERS}
            />

            <label className="flex items-center gap-2 text-xs text-muted">
              <IconFilter className="h-3.5 w-3.5" />
              <span className="sr-only">Filter by risk</span>
              <select
                value={risk}
                onChange={(event) => setRisk(event.target.value as RiskFilter)}
                aria-label="Filter by risk"
                className="h-8 rounded-[10px] border border-line bg-surface px-2.5 text-xs text-ink focus:border-accent focus-visible:ring-2 focus-visible:ring-accent/40"
              >
                {RISK_FILTERS.map((value) => (
                  <option key={value} value={value}>
                    {value === 'all' ? 'All risks' : `${value} risk`}
                  </option>
                ))}
              </select>
            </label>

            <select
              value={order}
              onChange={(event) => setOrder(event.target.value as SortOrder)}
              aria-label="Sort analyses"
              className="h-8 rounded-[10px] border border-line bg-surface px-2.5 text-xs text-ink focus:border-accent focus-visible:ring-2 focus-visible:ring-accent/40"
            >
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
            </select>
          </div>
        </div>

        {resource.loading ? (
          <div className="space-y-0 divide-y divide-line" role="status" aria-label="Loading analyses">
            {[0, 1, 2, 3].map((key) => (
              <div key={key} className="px-5 py-4">
                <Skeleton className="h-10 w-full" />
              </div>
            ))}
          </div>
        ) : resource.error ? (
          <div className="p-4">
            <ErrorNote message={resource.error} onRetry={resource.refresh} />
          </div>
        ) : analyses.length === 0 ? (
          <div className="p-5">
            <EmptyState
              icon={<IconGitCommit className="h-4 w-4" />}
              title="No analyses yet"
              description="Run an analysis on a connected repository. Every result is stored here."
              action={
                <Link to="/compare" className={buttonStyles('primary', 'sm')}>
                  New analysis
                </Link>
              }
            />
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-5">
            <EmptyState
              icon={<IconHistory className="h-4 w-4" />}
              title="No runs match these filters"
              description="Adjust the search text, status or risk filter."
              action={
                <Button variant="secondary" size="sm" onClick={clearFilters}>
                  Clear filters
                </Button>
              }
            />
          </div>
        ) : (
          <>
            <ul className="divide-y divide-line lg:hidden">
              {filtered.map((item) => (
                <li key={item.analysis_id} className="px-4 py-3.5">
                  <div className="flex items-center justify-between gap-3">
                    <Link
                      to={`/analysis/${item.analysis_id}`}
                      className="font-mono text-xs font-medium text-accent"
                    >
                      {shortId(item.analysis_id)}
                    </Link>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={item.status} />
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setConfirmDeleteId(item.analysis_id)}
                        aria-label={`Delete analysis ${shortId(item.analysis_id)}`}
                        className="h-7 px-2 text-muted hover:bg-[#FEF2F2] hover:text-risk-high"
                      >
                        <IconTrash className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <RiskBadge category={item.risk_category} />
                    <span className="text-xs text-muted">
                      {item.changed_file_count} file{item.changed_file_count === 1 ? '' : 's'}
                    </span>
                    <span
                      className="ml-auto text-xs text-muted"
                      title={formatDate(item.started_at)}
                    >
                      {formatRelative(item.started_at)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
            <div className="hidden overflow-x-auto lg:block">
              <table className="w-full min-w-[720px] text-left text-sm">
                <thead>
                  <tr className="border-b border-line bg-raised text-xs font-medium text-muted">
                    <th className="px-5 py-2.5 font-medium">Analysis</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    <th className="px-3 py-2.5 font-medium">Risk</th>
                    <th className="px-3 py-2.5 font-medium">Changed files</th>
                    <th className="px-3 py-2.5 font-medium">Mode</th>
                    <th className="px-3 py-2.5 text-right font-medium">Started</th>
                    <th className="px-5 py-2.5 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {filtered.map((item) => (
                    <tr key={item.analysis_id} className="group transition-colors hover:bg-raised">
                      <td className="px-5 py-3.5">
                        <Link
                          to={`/analysis/${item.analysis_id}`}
                          className="flex items-center gap-2 font-mono text-xs font-medium text-accent transition-colors hover:text-accent-deep"
                        >
                          {shortId(item.analysis_id)}
                          <IconArrowRight className="h-3 w-3 opacity-0 transition group-hover:opacity-100" />
                        </Link>
                        <p className="mt-0.5 font-mono text-[11px] text-muted">
                          repo {item.repository_id.slice(0, 8)}
                        </p>
                      </td>
                      <td className="px-3 py-3.5">
                        <StatusBadge status={item.status} />
                      </td>
                      <td className="px-3 py-3.5">
                        <RiskBadge category={item.risk_category} />
                      </td>
                      <td className="px-3 py-3.5 text-xs font-medium tabular-nums text-ink">
                        {item.changed_file_count}
                      </td>
                      <td className="px-3 py-3.5">
                        {item.prediction_mode ? (
                          <Badge tone="lavender">{item.prediction_mode}</Badge>
                        ) : (
                          <span className="text-xs text-muted">—</span>
                        )}
                      </td>
                      <td
                        className="px-3 py-3.5 text-right text-xs text-muted"
                        title={formatDate(item.started_at)}
                      >
                        {formatRelative(item.started_at)}
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setConfirmDeleteId(item.analysis_id)}
                          aria-label={`Delete analysis ${shortId(item.analysis_id)}`}
                          className="h-7 px-2 text-muted hover:bg-[#FEF2F2] hover:text-risk-high"
                        >
                          <IconTrash className="h-3.5 w-3.5" />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Panel>

      <p className="text-xs leading-relaxed text-muted">
        Results are advisory. IMPACTMIND never blocks a merge and never runs repository code.
      </p>

      <Dialog
        open={confirmDeleteId !== null}
        onClose={() => {
          if (!deleting) setConfirmDeleteId(null);
        }}
        title="Delete analysis?"
        description={
          confirmDeleteId
            ? `Remove analysis ${shortId(confirmDeleteId)} and its stored AI notes from history.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 px-5 py-4">
          <Button
            variant="secondary"
            size="sm"
            disabled={deleting}
            onClick={() => setConfirmDeleteId(null)}
          >
            Cancel
          </Button>
          <Button variant="danger" size="sm" disabled={deleting} onClick={() => void onConfirmDelete()}>
            {deleting ? 'Deleting…' : 'Delete analysis'}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
