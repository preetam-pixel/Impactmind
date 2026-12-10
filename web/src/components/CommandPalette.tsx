import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiClient } from '../api/client';
import type { AnalysisSummary, RepositoryResponse } from '../types/api';
import { Dialog } from './Dialog';
import {
  IconArrowRight,
  IconCompare,
  IconGitCommit,
  IconGrid,
  IconHistory,
  IconRepository,
  IconSearch,
} from './icons';
import { Skeleton, formatRelative, shortId } from './ui';

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon: ReactNode;
  to: string;
  searchText: string;
}

const pages: PaletteItem[] = [
  {
    id: 'page-overview',
    group: 'Pages',
    label: 'Overview',
    hint: 'Workspace dashboard',
    icon: <IconGrid className="h-4 w-4" />,
    to: '/',
    searchText: 'overview dashboard home workspace',
  },
  {
    id: 'page-repositories',
    group: 'Pages',
    label: 'Repositories',
    hint: 'Register and inspect local repositories',
    icon: <IconRepository className="h-4 w-4" />,
    to: '/repositories',
    searchText: 'repositories register add clone pull local folders',
  },
  {
    id: 'page-compare',
    group: 'Pages',
    label: 'New analysis',
    hint: 'Compare two commits',
    icon: <IconCompare className="h-4 w-4" />,
    to: '/compare',
    searchText: 'new analysis compare commits run diff',
  },
  {
    id: 'page-history',
    group: 'Pages',
    label: 'Analysis history',
    hint: 'Every stored run',
    icon: <IconHistory className="h-4 w-4" />,
    to: '/history',
    searchText: 'history runs analyses results',
  },
];

/** Global command palette: searches real repositories and stored analyses. */
export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [repositories, setRepositories] = useState<RepositoryResponse[]>([]);
  const [analyses, setAnalyses] = useState<AnalysisSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setActive(0);
    setError(null);
    setLoading(true);
    const controller = new AbortController();
    Promise.all([
      apiClient.listRepositories(controller.signal),
      apiClient.listAnalyses(controller.signal),
    ])
      .then(([repoList, analysisList]) => {
        if (controller.signal.aborted) return;
        setRepositories(repoList ?? []);
        setAnalyses(analysisList ?? []);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(reason instanceof Error ? reason.message : 'Could not load workspace data');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    const focusTimer = setTimeout(() => inputRef.current?.focus(), 20);
    return () => {
      controller.abort();
      clearTimeout(focusTimer);
    };
  }, [open]);

  const items = useMemo<PaletteItem[]>(() => {
    const repoItems = repositories.map<PaletteItem>((repository) => ({
      id: `repo-${repository.repository_id}`,
      group: 'Repositories',
      label: repository.display_name,
      hint: repository.root_path,
      icon: <IconRepository className="h-4 w-4" />,
      to: `/compare?repository=${repository.repository_id}`,
      searchText: `${repository.display_name} ${repository.root_path}`.toLowerCase(),
    }));
    const analysisItems = analyses.slice(0, 8).map<PaletteItem>((analysis) => ({
      id: `analysis-${analysis.analysis_id}`,
      group: 'Recent analyses',
      label: shortId(analysis.analysis_id),
      hint: `${analysis.status} · ${formatRelative(analysis.started_at)}`,
      icon: <IconGitCommit className="h-4 w-4" />,
      to: `/analysis/${analysis.analysis_id}`,
      searchText: `${analysis.analysis_id} ${analysis.status} ${analysis.risk_category ?? ''}`.toLowerCase(),
    }));
    return [...pages, ...repoItems, ...analysisItems];
  }, [repositories, analyses]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items;
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(needle) ||
        item.searchText.includes(needle) ||
        (item.hint?.toLowerCase().includes(needle) ?? false),
    );
  }, [items, query]);

  useEffect(() => {
    setActive(0);
  }, [query]);

  useEffect(() => {
    const node = listRef.current?.querySelector<HTMLElement>(`[data-index="${active}"]`);
    node?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  const go = useCallback(
    (item: PaletteItem | undefined) => {
      if (!item) return;
      onClose();
      navigate(item.to);
    },
    [navigate, onClose],
  );

  function onKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((index) => Math.min(index + 1, filtered.length - 1));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((index) => Math.max(index - 1, 0));
    } else if (event.key === 'Enter') {
      event.preventDefault();
      go(filtered[active]);
    } else if (event.key === 'Home') {
      setActive(0);
    } else if (event.key === 'End') {
      setActive(filtered.length - 1);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Search workspace"
      description="Jump to a page, repository or stored analysis."
      className="max-w-xl"
      align="top"
    >
      <div className="border-b border-line px-3 py-3">
        <div className="flex items-center gap-2.5 rounded-[10px] border border-line bg-canvas px-3">
          <IconSearch className="h-4 w-4 shrink-0 text-muted" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={onKeyDown}
            placeholder="Search pages, repositories, analyses…"
            aria-label="Search workspace"
            role="combobox"
            aria-expanded="true"
            aria-controls="command-list"
            aria-autocomplete="list"
            className="h-10 w-full bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none"
          />
        </div>
      </div>

      <div
        ref={listRef}
        id="command-list"
        role="listbox"
        aria-label="Search results"
        className="max-h-[52vh] overflow-y-auto p-2"
      >
        {loading ? (
          <div className="space-y-2 p-2" role="status" aria-label="Loading search results">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-3/4" />
          </div>
        ) : filtered.length === 0 ? (
          <p className="px-3 py-8 text-center text-sm text-muted">No matches found.</p>
        ) : (
          filtered.map((item, index) => {
            const showGroup = index === 0 || filtered[index - 1].group !== item.group;
            return (
              <div key={item.id}>
                {showGroup ? (
                  <p className="px-3 pb-1 pt-3 text-xs font-medium text-muted">{item.group}</p>
                ) : null}
                <button
                  type="button"
                  data-index={index}
                  role="option"
                  aria-selected={index === active}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => go(item)}
                  className={`flex w-full items-center gap-3 rounded-[10px] px-3 py-2 text-left transition-colors ${
                    index === active ? 'bg-sidebar text-ink' : 'text-ink/85 hover:bg-raised'
                  }`}
                >
                  <span
                    className={`grid h-7 w-7 shrink-0 place-items-center rounded-lg border ${
                      index === active
                        ? 'border-accent/40 bg-[#EEF3FE] text-accent'
                        : 'border-line bg-raised text-muted'
                    }`}
                  >
                    {item.icon}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] font-medium">{item.label}</span>
                    {item.hint ? (
                      <span className="block truncate font-mono text-[11px] text-muted">
                        {item.hint}
                      </span>
                    ) : null}
                  </span>
                  {index === active ? (
                    <IconArrowRight className="h-3.5 w-3.5 shrink-0 text-accent" />
                  ) : null}
                </button>
              </div>
            );
          })
        )}
        {error ? (
          <p role="alert" className="px-3 py-2 text-xs text-risk-high">
            {error}
          </p>
        ) : null}
      </div>

      <div className="flex items-center justify-between border-t border-line bg-raised px-4 py-2 text-[11px] text-muted">
        <span>Search uses live API data</span>
        <span className="flex items-center gap-2">
          <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 text-[10px]">↑↓</kbd>
          navigate
          <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 text-[10px]">↵</kbd>
          open
        </span>
      </div>
    </Dialog>
  );
}
