import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { apiClient } from '../api/client';
import {
  IconArrowRight,
  IconCompare,
  IconFile,
  IconGitCommit,
  IconPlus,
  IconRefresh,
  IconRepository,
  IconSearch,
  IconSwap,
  IconTrash,
} from '../components/icons';
import { useToast } from '../components/Toast';
import {
  Badge,
  Button,
  buttonStyles,
  Dot,
  EmptyState,
  ErrorNote,
  Field,
  fieldClass,
  formatDate,
  formatRelative,
  monoFieldClass,
  PageHeader,
  Panel,
  Skeleton,
  SlidingTabs,
} from '../components/ui';
import { useApiResource } from '../hooks/useApiResource';

type Mode = 'proposed_files' | 'working_tree' | 'commits';
type InspectorTab = 'files' | 'commits';

interface DraftFile {
  id: string;
  path: string;
  content: string;
}

function makeDraftId(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

function resolveUploadedPath(filename: string, repoFiles: string[]): string {
  const cleanName = filename.replace(/\\/g, '/').replace(/^\/+/, '');
  if (repoFiles.includes(cleanName)) return cleanName;
  const suffixMatches = repoFiles.filter((item) => item.endsWith(`/${cleanName}`));
  if (suffixMatches.length === 1) return suffixMatches[0];
  return cleanName;
}

export function ComparePage() {
  const navigate = useNavigate();
  const { notify } = useToast();
  const [searchParams] = useSearchParams();
  const repositories = useApiResource((signal) => apiClient.listRepositories(signal), []);
  const [repositoryId, setRepositoryId] = useState(searchParams.get('repository') ?? '');
  const [mode, setMode] = useState<Mode>('proposed_files');
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>('files');

  const [base, setBase] = useState('');
  const [target, setTarget] = useState('');

  const [draftFiles, setDraftFiles] = useState<DraftFile[]>([]);
  const [selectedRepoFile, setSelectedRepoFile] = useState('');
  const [fileFilter, setFileFilter] = useState('');
  const [loadingFilePath, setLoadingFilePath] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);

  const [pulling, setPulling] = useState(false);
  const [allowMl, setAllowMl] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const history = useApiResource(
    (signal) =>
      repositoryId ? apiClient.getRepositoryHistory(repositoryId, signal) : Promise.resolve([]),
    [repositoryId],
  );

  const repoFilesResource = useApiResource(
    (signal) =>
      repositoryId
        ? apiClient.listRepositoryFiles(repositoryId, signal).catch(() => [])
        : Promise.resolve([]),
    [repositoryId],
  );

  useEffect(() => {
    if (!repositoryId && repositories.data?.length) {
      setRepositoryId(repositories.data[0].repository_id);
    }
  }, [repositories.data, repositoryId]);

  useEffect(() => {
    const commits = history.data;
    if (!commits?.length) {
      setBase('');
      setTarget('');
      return;
    }
    setBase(commits[commits.length - 1].sha);
    setTarget(commits[0].sha);
  }, [history.data]);

  const selectedRepository = useMemo(
    () => repositories.data?.find((repository) => repository.repository_id === repositoryId) ?? null,
    [repositories.data, repositoryId],
  );

  const repoFiles = repoFilesResource.data ?? [];
  const repoFileSet = useMemo(() => new Set(repoFiles), [repoFiles]);

  const filteredRepoFiles = useMemo(() => {
    const query = fileFilter.trim().toLowerCase();
    if (!query) return repoFiles;
    return repoFiles.filter((filePath) => filePath.toLowerCase().includes(query));
  }, [repoFiles, fileFilter]);

  const commits = history.data ?? [];
  const sameCommit = mode === 'commits' && Boolean(base) && base === target;
  const missingRange = mode === 'commits' && !base && !target;
  const canSubmit = Boolean(repositoryId) && !submitting;

  function swap() {
    setBase(target);
    setTarget(base);
  }

  function handleModeChange(next: Mode) {
    setMode(next);
    setFormError(null);
    setInspectorTab(next === 'commits' ? 'commits' : 'files');
  }

  function upsertDraftFile(path: string, content: string) {
    const cleanPath = path.trim().replace(/\\/g, '/');
    setDraftFiles((prev) => {
      const existingIndex = cleanPath
        ? prev.findIndex((item) => item.path.trim() === cleanPath)
        : -1;
      if (existingIndex >= 0) {
        return prev.map((item, idx) => (idx === existingIndex ? { ...item, content } : item));
      }
      return [...prev, { id: makeDraftId(), path: cleanPath, content }];
    });
  }

  async function ingestUploadedFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    setFormError(null);
    const items = Array.from(fileList);
    for (const file of items) {
      try {
        const text = await file.text();
        const relative =
          (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name;
        const resolved = resolveUploadedPath(relative, repoFiles);
        upsertDraftFile(resolved, text);
      } catch {
        setFormError(`Could not read uploaded file "${file.name}".`);
      }
    }
    notify(
      items.length === 1
        ? `Loaded ${items[0].name} for pre-commit analysis.`
        : `Loaded ${items.length} files for pre-commit analysis.`,
      'info',
    );
  }

  function onFileInputChange(event: ChangeEvent<HTMLInputElement>) {
    void ingestUploadedFiles(event.target.files);
    event.target.value = '';
  }

  function onDropFiles(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragOver(false);
    void ingestUploadedFiles(event.dataTransfer.files);
  }

  async function loadExistingRepoFile(filePath: string) {
    if (!repositoryId || !filePath) return;
    setLoadingFilePath(filePath);
    setFormError(null);
    try {
      const loaded = await apiClient.readRepositoryFile(repositoryId, filePath);
      upsertDraftFile(loaded.path, loaded.content);
      setMode('proposed_files');
      notify(`Loaded ${loaded.path} so you can edit it before committing.`, 'info');
    } catch (error: unknown) {
      setFormError(error instanceof Error ? error.message : `Could not load ${filePath}`);
    } finally {
      setLoadingFilePath(null);
    }
  }

  function addBlankDraft() {
    setFormError(null);
    setDraftFiles((prev) => [...prev, { id: makeDraftId(), path: '', content: '' }]);
  }

  function updateDraft(id: string, patch: Partial<Pick<DraftFile, 'path' | 'content'>>) {
    setDraftFiles((prev) => prev.map((item) => (item.id === id ? { ...item, ...patch } : item)));
  }

  function removeDraft(id: string) {
    setDraftFiles((prev) => prev.filter((item) => item.id !== id));
  }

  async function pullSelectedRepository() {
    if (!repositoryId || pulling) return;
    setPulling(true);
    setFormError(null);
    try {
      const updated = await apiClient.pullRepository(repositoryId);
      notify(`Pulled latest commits for ${updated.display_name}.`, 'success');
      history.refresh();
      repoFilesResource.refresh();
    } catch (error: unknown) {
      setFormError(error instanceof Error ? error.message : 'Git pull failed');
    } finally {
      setPulling(false);
    }
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!repositoryId) {
      setFormError('Choose a registered repository first.');
      return;
    }

    if (mode === 'proposed_files') {
      const normalized = draftFiles.map((item) => ({
        path: item.path.trim().replace(/\\/g, '/').replace(/^\.\//, ''),
        content: item.content,
      }));
      if (normalized.length === 0) {
        setFormError(
          'Add at least one new or updated code file (upload, pick from the repo, or paste code).',
        );
        return;
      }
      if (normalized.some((item) => !item.path)) {
        setFormError('Every pre-commit file needs a relative repository path (e.g. src/app.py).');
        return;
      }
      const seenPaths = new Set<string>();
      for (const item of normalized) {
        if (seenPaths.has(item.path)) {
          setFormError(`Duplicate file path "${item.path}". Keep each path unique.`);
          return;
        }
        seenPaths.add(item.path);
      }

      setSubmitting(true);
      setFormError(null);
      try {
        const created = await apiClient.createAnalysis({
          repository_id: repositoryId,
          proposed_files: normalized,
          allow_ml: allowMl,
        });
        notify('Pre-commit analysis queued. Tracking its progress now.', 'info');
        navigate(`/analysis/${created.analysis_id}`);
      } catch (error: unknown) {
        setFormError(error instanceof Error ? error.message : 'Could not start analysis');
      } finally {
        setSubmitting(false);
      }
      return;
    }

    setSubmitting(true);
    setFormError(null);
    try {
      const created = await apiClient.createAnalysis({
        repository_id: repositoryId,
        base_ref: mode === 'commits' ? base || null : null,
        target_ref: mode === 'commits' ? target || null : null,
        allow_ml: allowMl,
      });
      notify('Analysis queued. Tracking its progress now.', 'info');
      navigate(`/analysis/${created.analysis_id}`);
    } catch (error: unknown) {
      setFormError(error instanceof Error ? error.message : 'Could not start analysis');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Workspace"
        title="New analysis"
        description="Pull a repository and supply new or updated code files to predict impact and regression risk before committing."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              size="md"
              onClick={pullSelectedRepository}
              disabled={!repositoryId || pulling}
            >
              <IconRefresh className={`h-3.5 w-3.5 ${pulling ? 'animate-spin' : ''}`} />
              {pulling ? 'Pulling…' : 'Pull latest'}
            </Button>
            <Button
              variant="secondary"
              size="md"
              onClick={() => {
                history.refresh();
                repoFilesResource.refresh();
              }}
              disabled={!repositoryId || history.loading || repoFilesResource.loading}
            >
              Refresh repo
            </Button>
          </div>
        }
      />

      <div className="grid gap-6 lg:grid-cols-[1.15fr_0.85fr]">
        <Panel
          title="Define what to analyze"
          subtitle="Analyze pre-commit files directly, local working-tree changes, or historical commits"
        >
          {repositories.loading ? (
            <div className="space-y-4" role="status" aria-label="Loading repositories">
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-1/2" />
            </div>
          ) : repositories.error ? (
            <ErrorNote message={repositories.error} onRetry={repositories.refresh} />
          ) : repositories.data?.length === 0 ? (
            <EmptyState
              icon={<IconRepository className="h-4 w-4" />}
              title="No repositories connected"
              description="Clone or register a Git repository before running a pre-commit analysis."
              action={
                <Link to="/repositories" className={buttonStyles('primary', 'sm')}>
                  Add repository
                </Link>
              }
            />
          ) : (
            <form onSubmit={onSubmit} className="space-y-5">
              <Field label="Repository" htmlFor="analysis-repository">
                <select
                  id="analysis-repository"
                  aria-label="Repository"
                  className={fieldClass}
                  value={repositoryId}
                  onChange={(event) => {
                    setRepositoryId(event.target.value);
                    setBase('');
                    setTarget('');
                    setDraftFiles([]);
                    setSelectedRepoFile('');
                    setFormError(null);
                  }}
                >
                  <option value="">Select a repository</option>
                  {repositories.data?.map((repository) => (
                    <option key={repository.repository_id} value={repository.repository_id}>
                      {repository.display_name}
                    </option>
                  ))}
                </select>
              </Field>

              <div>
                <p className="mb-1.5 text-xs font-medium text-ink">Comparison mode</p>
                <SlidingTabs
                  ariaLabel="Comparison mode"
                  value={mode}
                  onChange={handleModeChange}
                  options={[
                    { value: 'proposed_files', label: 'Pre-commit files' },
                    { value: 'working_tree', label: 'Working tree' },
                    { value: 'commits', label: 'Commit range' },
                  ]}
                />
              </div>

              {mode === 'proposed_files' ? (
                <div className="space-y-4">
                  <div
                    onDragOver={(event) => {
                      event.preventDefault();
                      setDragOver(true);
                    }}
                    onDragLeave={() => setDragOver(false)}
                    onDrop={onDropFiles}
                    className={`rounded-[12px] border border-dashed p-4 transition-all duration-200 ${
                      dragOver
                        ? 'scale-[1.01] border-accent bg-[#EEF3FE]/60'
                        : 'border-line-strong bg-raised'
                    }`}
                  >
                    <input
                      ref={fileInputRef}
                      type="file"
                      multiple
                      aria-label="Upload code files"
                      onChange={onFileInputChange}
                      className="sr-only"
                    />
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                      <div>
                        <p className="text-xs font-semibold text-ink">
                          Provide new or updated code files
                        </p>
                        <p className="mt-0.5 text-xs leading-relaxed text-muted">
                          Upload file(s), load an existing repo file to modify, or paste code below.
                          ImpactMind diffs them against the repo without committing.
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => fileInputRef.current?.click()}
                        >
                          <IconFile className="h-3.5 w-3.5" />
                          Upload file(s)
                        </Button>
                        <Button variant="ghost" size="sm" onClick={addBlankDraft}>
                          <IconPlus className="h-3.5 w-3.5" />
                          New file
                        </Button>
                      </div>
                    </div>

                    {repoFiles.length > 0 ? (
                      <div className="mt-3 flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-center">
                        <label htmlFor="load-existing-file" className="sr-only">
                          Load existing file to edit
                        </label>
                        <select
                          id="load-existing-file"
                          aria-label="Load existing file to edit"
                          className={`${monoFieldClass} flex-1`}
                          value={selectedRepoFile}
                          onChange={(event) => {
                            const nextPath = event.target.value;
                            setSelectedRepoFile(nextPath);
                            if (nextPath) void loadExistingRepoFile(nextPath);
                          }}
                        >
                          <option value="">
                            Pick an existing repo file to update ({repoFiles.length} available)…
                          </option>
                          {repoFiles.map((filePath) => (
                            <option key={filePath} value={filePath}>
                              {filePath}
                            </option>
                          ))}
                        </select>
                        {loadingFilePath ? (
                          <span className="text-xs text-muted">Loading {loadingFilePath}…</span>
                        ) : null}
                      </div>
                    ) : null}
                  </div>

                  <datalist id="repo-files-datalist">
                    {repoFiles.map((filePath) => (
                      <option key={filePath} value={filePath} />
                    ))}
                  </datalist>

                  {draftFiles.length === 0 ? (
                    <p className="flex items-start gap-2 rounded-[10px] border border-line bg-raised px-3 py-2.5 text-xs leading-relaxed text-muted">
                      <Dot tone="accent" />
                      No files staged yet. Upload a code file, click any file in the Repository files
                      panel, or click &ldquo;New file&rdquo; to paste code before committing.
                    </p>
                  ) : (
                    <div className="space-y-3">
                      {draftFiles.map((draft, index) => {
                        const clean = draft.path.trim().replace(/\\/g, '/').replace(/^\.\//, '');
                        const isExisting = clean.length > 0 && repoFileSet.has(clean);
                        const lineCount = draft.content ? draft.content.split(/\r?\n/).length : 0;
                        return (
                          <div
                            key={draft.id}
                            className="animate-rise rounded-[12px] border border-line bg-surface p-3.5 shadow-subtle transition-shadow duration-200 hover:shadow-card"
                          >
                            <div className="flex flex-wrap items-center gap-2">
                              <input
                                type="text"
                                list="repo-files-datalist"
                                aria-label={`File path ${index + 1}`}
                                placeholder="Relative path in repo (e.g. src/app.py)"
                                className={`${monoFieldClass} flex-1 min-w-[200px]`}
                                value={draft.path}
                                onChange={(event) =>
                                  updateDraft(draft.id, { path: event.target.value })
                                }
                              />
                              <Badge tone={isExisting ? 'accent' : 'mint'}>
                                {isExisting ? 'Updated file' : 'New file'}
                              </Badge>
                              <span className="font-mono text-[11px] text-muted tabular-nums">
                                {lineCount} lines
                              </span>
                              <button
                                type="button"
                                aria-label={`Remove file ${draft.path || index + 1}`}
                                onClick={() => removeDraft(draft.id)}
                                className="rounded-[8px] border border-line bg-raised p-1.5 text-muted transition-colors hover:border-risk-high/40 hover:text-risk-high"
                              >
                                <IconTrash className="h-3.5 w-3.5" />
                              </button>
                            </div>
                            <textarea
                              aria-label={`Code content ${index + 1}`}
                              rows={8}
                              spellCheck={false}
                              placeholder="# Paste or edit the new/updated code here before committing..."
                              className={`${monoFieldClass} mt-2.5 min-h-[140px] w-full resize-y leading-relaxed`}
                              value={draft.content}
                              onChange={(event) =>
                                updateDraft(draft.id, { content: event.target.value })
                              }
                            />
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              ) : mode === 'commits' ? (
                <div className="space-y-3">
                  <div className="grid gap-3">
                    <Field label="Base commit" htmlFor="base-commit">
                      <select
                        id="base-commit"
                        aria-label="Base commit"
                        className={monoFieldClass}
                        value={base}
                        onChange={(event) => setBase(event.target.value)}
                      >
                        <option value="">Working tree base</option>
                        {commits.map((commit) => (
                          <option key={commit.sha} value={commit.sha}>
                            {commit.short_sha} — {commit.message_summary}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Target commit" htmlFor="target-commit">
                      <select
                        id="target-commit"
                        aria-label="Target commit"
                        className={monoFieldClass}
                        value={target}
                        onChange={(event) => setTarget(event.target.value)}
                      >
                        <option value="">Working tree</option>
                        {commits.map((commit) => (
                          <option key={commit.sha} value={commit.sha}>
                            {commit.short_sha} — {commit.message_summary}
                          </option>
                        ))}
                      </select>
                    </Field>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="ghost" size="sm" onClick={swap} disabled={!base && !target}>
                      <IconSwap className="h-3.5 w-3.5" />
                      Swap sides
                    </Button>
                    <span className="text-xs text-muted">
                      The target side represents the change under review.
                    </span>
                  </div>
                  {commits.length < 2 ? (
                    <p className="flex items-start gap-2 rounded-[10px] border border-line bg-raised px-3 py-2 text-xs leading-relaxed text-muted">
                      <Dot tone="accent" />
                      This repository has {commits.length === 1 ? 'only 1 commit' : 'no commits yet'}
                      . Switch to &ldquo;Pre-commit files&rdquo; or &ldquo;Working tree&rdquo; to
                      analyze code before committing.
                    </p>
                  ) : sameCommit ? (
                    <p className="flex items-start gap-2 rounded-[10px] border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs leading-relaxed text-[#92400E]">
                      <Dot tone="warning" />
                      Base and target are the same commit. The diff will be empty.
                    </p>
                  ) : missingRange ? (
                    <p className="flex items-start gap-2 rounded-[10px] border border-line bg-raised px-3 py-2 text-xs leading-relaxed text-muted">
                      <Dot tone="accent" />
                      Leaving both sides empty compares the working tree, including uncommitted
                      changes.
                    </p>
                  ) : null}
                </div>
              ) : (
                <div className="rounded-[12px] border border-line bg-raised p-4">
                  <p className="text-xs font-semibold text-ink">Working tree analysis</p>
                  <p className="mt-1 text-xs leading-relaxed text-muted">
                    Compares all uncommitted edits and new untracked source files in the local
                    repository directory against HEAD. No commit selection is needed.
                  </p>
                </div>
              )}

              <div className="rounded-[12px] border border-line bg-raised p-3">
                <p className="text-xs font-medium text-muted">Analysis scope</p>
                <div className="mt-2 flex flex-wrap items-center gap-2 font-mono text-xs">
                  <span className="rounded-md border border-line bg-surface px-2 py-0.5 text-ink">
                    {mode === 'commits'
                      ? base
                        ? base.slice(0, 8)
                        : 'working tree'
                      : commits[0]?.short_sha ?? 'repository base'}
                  </span>
                  <IconArrowRight className="h-3.5 w-3.5 text-muted" />
                  <span className="rounded-md border border-line bg-surface px-2 py-0.5 text-ink">
                    {mode === 'proposed_files'
                      ? `${draftFiles.length} pre-commit file${draftFiles.length === 1 ? '' : 's'}`
                      : mode === 'working_tree'
                        ? 'working tree (+untracked)'
                        : target
                          ? target.slice(0, 8)
                          : 'working tree'}
                  </span>
                  {selectedRepository ? (
                    <span className="ml-auto font-sans text-xs text-muted">
                      {selectedRepository.display_name}
                    </span>
                  ) : null}
                </div>
              </div>

              <label className="flex items-center gap-2.5 text-xs text-ink">
                <input
                  type="checkbox"
                  checked={allowMl}
                  onChange={(event) => setAllowMl(event.target.checked)}
                  className="h-4 w-4 rounded border-line-strong accent-accent"
                />
                <span>Use trained ML risk model when available (falls back to heuristic otherwise)</span>
              </label>

              <Button type="submit" disabled={!canSubmit} className="w-full sm:w-auto">
                <IconCompare className="h-4 w-4" />
                {submitting ? 'Queuing analysis…' : 'Run analysis'}
              </Button>
              {formError ? (
                <div
                  role="alert"
                  className="rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs leading-relaxed text-risk-high"
                >
                  {formError}
                </div>
              ) : null}
            </form>
          )}
        </Panel>

        <Panel
          title={inspectorTab === 'files' ? 'Repository files' : 'Commit history'}
          subtitle={
            selectedRepository
              ? inspectorTab === 'files'
                ? `${selectedRepository.display_name} · click a file to edit pre-commit`
                : `${selectedRepository.display_name} · newest first`
              : 'Fetched from the selected repository'
          }
          actions={
            <SlidingTabs
              ariaLabel="Repository inspector"
              compact
              value={inspectorTab}
              onChange={setInspectorTab}
              options={[
                { value: 'files', label: `Files (${repoFiles.length})` },
                { value: 'commits', label: `Commits (${commits.length})` },
              ]}
            />
          }
          bodyClassName="p-0"
        >
          {!repositoryId ? (
            <div className="p-5">
              <EmptyState
                icon={<IconRepository className="h-4 w-4" />}
                title="Choose a repository"
                description="Repository files and commit history appear here once selected."
              />
            </div>
          ) : inspectorTab === 'files' ? (
            repoFilesResource.loading ? (
              <div className="space-y-2 p-4" role="status" aria-label="Loading repository files">
                <Skeleton className="h-9 w-full rounded-[10px]" />
                <Skeleton className="h-9 w-full rounded-[10px]" />
                <Skeleton className="h-9 w-full rounded-[10px]" />
              </div>
            ) : repoFiles.length === 0 ? (
              <div className="p-5">
                <EmptyState
                  icon={<IconFile className="h-4 w-4" />}
                  title="No source files found"
                  description="Upload a new code file or click New file to analyze code against this repository."
                />
              </div>
            ) : (
              <div>
                <div className="border-b border-line px-4 py-3">
                  <div className="relative">
                    <IconSearch className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
                    <input
                      type="search"
                      aria-label="Filter repository files"
                      placeholder="Filter files..."
                      value={fileFilter}
                      onChange={(event) => setFileFilter(event.target.value)}
                      className={`${fieldClass} pl-8`}
                    />
                  </div>
                </div>
                <ul className="max-h-[30rem] divide-y divide-line overflow-y-auto">
                  {filteredRepoFiles.map((filePath) => {
                    const staged = draftFiles.some((item) => item.path.trim() === filePath);
                    return (
                      <li key={filePath} className="flex items-center justify-between gap-3 px-4 py-2.5 hover:bg-raised">
                        <span className="min-w-0 truncate font-mono text-xs text-ink" title={filePath}>
                          {filePath}
                        </span>
                        <button
                          type="button"
                          onClick={() => void loadExistingRepoFile(filePath)}
                          disabled={loadingFilePath === filePath}
                          className="shrink-0 rounded-[8px] border border-line bg-surface px-2.5 py-1 text-[11px] font-medium text-ink transition-colors hover:border-accent hover:text-accent"
                        >
                          {loadingFilePath === filePath
                            ? 'Loading…'
                            : staged
                              ? 'Reload'
                              : 'Update file'}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )
          ) : history.loading ? (
            <div className="space-y-2 p-4" role="status" aria-label="Loading commit history">
              <Skeleton className="h-16 w-full rounded-[10px]" />
              <Skeleton className="h-16 w-full rounded-[10px]" />
              <Skeleton className="h-16 w-full rounded-[10px]" />
            </div>
          ) : history.error ? (
            <div className="p-4">
              <ErrorNote message={history.error} onRetry={history.refresh} />
            </div>
          ) : commits.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={<IconGitCommit className="h-4 w-4" />}
                title="No commits yet"
                description="This repository has no commits yet. Use Pre-commit files or Working tree to analyze files before the first commit."
              />
            </div>
          ) : (
            <ul className="max-h-[32rem] divide-y divide-line overflow-y-auto">
              {commits.map((commit) => {
                const isBase = mode === 'commits' && commit.sha === base;
                const isTarget = mode === 'commits' && commit.sha === target;
                return (
                  <li
                    key={commit.sha}
                    className={`group relative px-5 py-3.5 pl-8 transition-colors ${
                      isBase || isTarget ? 'bg-[#EEF3FE]/60' : 'hover:bg-raised'
                    }`}
                  >
                    <span
                      aria-hidden="true"
                      className={`absolute left-3.5 top-5 h-2.5 w-2.5 rounded-full border-2 ${
                        isTarget
                          ? 'border-accent bg-accent'
                          : isBase
                            ? 'border-ink bg-ink'
                            : 'border-line-strong bg-surface'
                      }`}
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-accent">
                        {commit.short_sha}
                      </span>
                      {isBase ? <Badge tone="neutral">base</Badge> : null}
                      {isTarget ? <Badge tone="accent">target</Badge> : null}
                      <span
                        className="ml-auto text-xs text-muted"
                        title={formatDate(commit.authored_at)}
                      >
                        {formatRelative(commit.authored_at)}
                      </span>
                    </div>
                    <p className="mt-1 text-[13px] leading-snug text-ink">
                      {commit.message_summary}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          handleModeChange('commits');
                          setBase(commit.sha);
                        }}
                        className="rounded-[8px] border border-line bg-surface px-2.5 py-1 text-[11px] font-medium text-ink transition-colors hover:border-accent hover:text-accent focus-visible:ring-2 focus-visible:ring-accent/40"
                      >
                        Set base
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          handleModeChange('commits');
                          setTarget(commit.sha);
                        }}
                        className="rounded-[8px] border border-line bg-surface px-2.5 py-1 text-[11px] font-medium text-ink transition-colors hover:border-accent hover:text-accent focus-visible:ring-2 focus-visible:ring-accent/40"
                      >
                        Set target
                      </button>
                      <span className="ml-auto font-mono text-[11px] text-muted">
                        {commit.parents.length} parent{commit.parents.length === 1 ? '' : 's'}
                      </span>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
