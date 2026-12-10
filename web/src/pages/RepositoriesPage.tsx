import { useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { apiClient } from '../api/client';
import { Dialog } from '../components/Dialog';
import {
  IconArrowRight,
  IconCopy,
  IconPlus,
  IconRefresh,
  IconRepository,
  IconSearch,
  IconTrash,
} from '../components/icons';
import { useToast } from '../components/Toast';
import {
  Badge,
  Button,
  buttonStyles,
  copyToClipboard,
  EmptyState,
  ErrorNote,
  Field,
  fieldClass,
  monoFieldClass,
  PageHeader,
  Panel,
  pluralise,
  Skeleton,
  SlidingTabs,
} from '../components/ui';
import { useApiResource } from '../hooks/useApiResource';

type ConnectMode = 'local' | 'url';

function initials(name: string): string {
  const parts = name.split(/[\s\-_/.]+/).filter(Boolean);
  return (parts.length > 1 ? `${parts[0][0]}${parts[1][0]}` : name.slice(0, 2)).toUpperCase();
}

export function RepositoriesPage() {
  const resource = useApiResource((signal) => apiClient.listRepositories(signal), []);
  const { notify } = useToast();
  const [query, setQuery] = useState('');
  const [mode, setMode] = useState<ConnectMode>('local');

  const [displayName, setDisplayName] = useState('');
  const [path, setPath] = useState('');
  const [gitUrl, setGitUrl] = useState('');
  const [cloneDepth, setCloneDepth] = useState('50');

  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [pullingId, setPullingId] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<{ id: string; name: string } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const repositories = resource.data ?? [];
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return repositories;
    return repositories.filter((repository) =>
      `${repository.display_name} ${repository.root_path}`.toLowerCase().includes(needle),
    );
  }, [repositories, query]);

  const nameError =
    mode === 'local' && touched && !displayName.trim() ? 'Enter a display name.' : null;
  const pathError =
    mode === 'local' && touched && !path.trim() ? 'Enter the repository path.' : null;
  const urlError =
    mode === 'url' && touched && !gitUrl.trim() ? 'Enter a public http(s) Git URL.' : null;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTouched(true);
    if (mode === 'local') {
      if (!displayName.trim() || !path.trim()) return;
    } else if (!gitUrl.trim()) {
      return;
    }

    setSubmitting(true);
    setFormError(null);
    try {
      if (mode === 'local') {
        const created = await apiClient.registerRepository({
          display_name: displayName.trim(),
          path: path.trim(),
        });
        setDisplayName('');
        setPath('');
        notify(`${created.display_name} is connected.`);
      } else {
        const parsedDepth = cloneDepth.trim() ? Number(cloneDepth.trim()) : null;
        const created = await apiClient.cloneRepository({
          url: gitUrl.trim(),
          display_name: displayName.trim() || null,
          depth: parsedDepth && Number.isFinite(parsedDepth) && parsedDepth > 0 ? parsedDepth : null,
        });
        setDisplayName('');
        setGitUrl('');
        notify(`Cloned and connected ${created.display_name}.`);
      }
      setTouched(false);
      resource.refresh();
    } catch (error: unknown) {
      setFormError(error instanceof Error ? error.message : 'Repository connection failed');
    } finally {
      setSubmitting(false);
    }
  }

  async function onPull(repositoryId: string, name: string) {
    setPullingId(repositoryId);
    try {
      await apiClient.pullRepository(repositoryId);
      resource.refresh();
      notify(`Pulled latest commits for ${name}.`);
    } catch (error: unknown) {
      notify(error instanceof Error ? error.message : 'Git pull failed', 'error');
    } finally {
      setPullingId(null);
    }
  }

  async function copyPath(value: string) {
    const ok = await copyToClipboard(value);
    notify(ok ? 'Repository path copied.' : 'Could not copy the path.', ok ? 'success' : 'error');
  }

  async function onConfirmDelete() {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      await apiClient.deleteRepository(confirmDelete.id);
      notify(`Removed ${confirmDelete.name}.`);
      setConfirmDelete(null);
      resource.refresh();
    } catch (error: unknown) {
      notify(error instanceof Error ? error.message : 'Failed to delete repository', 'error');
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Workspace"
        title="Repositories"
        description="Connect local Git working trees or clone public Git URLs without login."
        actions={
          <a href="#repository-form" className={buttonStyles('secondary', 'md')}>
            <IconPlus className="h-4 w-4" />
            Add repository
          </a>
        }
      />

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <Panel
          title="Registered repositories"
          subtitle={
            repositories.length > 0
              ? `${pluralise(repositories.length, 'repository', 'repositories')} available to analyse`
              : 'Read from the repository API'
          }
          bodyClassName="p-0"
          actions={
            repositories.length > 0 ? (
              <div className="relative">
                <IconSearch className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Filter repositories"
                  aria-label="Filter repositories"
                  className="h-8 w-44 rounded-[10px] border border-line bg-raised pl-8 pr-2.5 text-xs text-ink placeholder:text-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20 sm:w-56"
                />
              </div>
            ) : null
          }
        >
          {resource.loading ? (
            <div className="space-y-3 p-5" role="status" aria-label="Loading repositories">
              <Skeleton className="h-20 w-full rounded-[12px]" />
              <Skeleton className="h-20 w-full rounded-[12px]" />
            </div>
          ) : resource.error ? (
            <div className="p-5">
              <ErrorNote message={resource.error} onRetry={resource.refresh} />
            </div>
          ) : repositories.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={<IconRepository className="h-4 w-4" />}
                title="No repositories connected"
                description="Register a local path or clone a public Git URL to start analysing changes."
                action={
                  <a href="#repository-form" className={buttonStyles('primary', 'sm')}>
                    Connect a repository
                  </a>
                }
              />
            </div>
          ) : filtered.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={<IconSearch className="h-4 w-4" />}
                title="No matching repositories"
                description={`Nothing matches “${query}”.`}
                action={
                  <Button variant="secondary" size="sm" onClick={() => setQuery('')}>
                    Clear filter
                  </Button>
                }
              />
            </div>
          ) : (
            <ul className="divide-y divide-line">
              {filtered.map((repository) => (
                <li
                  key={repository.repository_id}
                  className="flex flex-col gap-4 px-5 py-4 transition-colors hover:bg-raised sm:flex-row sm:items-center"
                >
                  <div className="flex min-w-0 flex-1 items-start gap-3">
                    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-[12px] border border-[#C7D7FA] bg-[#EEF3FE] font-mono text-xs font-semibold text-accent">
                      {initials(repository.display_name)}
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="truncate text-sm font-semibold text-ink">
                          {repository.display_name}
                        </h3>
                        <Badge tone="accent">{repository.default_branch ?? 'no default branch'}</Badge>
                      </div>
                      <div className="mt-1 flex items-center gap-1.5">
                        <p className="truncate font-mono text-xs text-muted" title={repository.root_path}>
                          {repository.root_path}
                        </p>
                        <button
                          type="button"
                          onClick={() => copyPath(repository.root_path)}
                          aria-label={`Copy path for ${repository.display_name}`}
                          className="shrink-0 rounded p-1 text-muted transition-colors hover:bg-sidebar hover:text-ink focus-visible:ring-2 focus-visible:ring-accent/40"
                        >
                          <IconCopy className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <p className="mt-1 font-mono text-[11px] text-muted">
                        id {repository.repository_id.slice(0, 8)}
                      </p>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2 sm:pl-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={pullingId === repository.repository_id}
                      onClick={() => void onPull(repository.repository_id, repository.display_name)}
                      aria-label={`Pull latest for ${repository.display_name}`}
                    >
                      <IconRefresh className="h-3.5 w-3.5" />
                      {pullingId === repository.repository_id ? 'Pulling…' : 'Pull'}
                    </Button>
                    <Link
                      to={`/compare?repository=${repository.repository_id}`}
                      className={buttonStyles('secondary', 'sm')}
                    >
                      Compare commits
                      <IconArrowRight className="h-3.5 w-3.5" />
                    </Link>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() =>
                        setConfirmDelete({
                          id: repository.repository_id,
                          name: repository.display_name,
                        })
                      }
                      aria-label={`Delete repository ${repository.display_name}`}
                      className="text-muted hover:bg-[#FEF2F2] hover:text-risk-high"
                    >
                      <IconTrash className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <div className="lg:sticky lg:top-[72px] lg:self-start">
          <Panel
            title="Connect a repository"
            subtitle="Register a local Git path or clone any public Git URL without login."
          >
            <div className="mb-4">
              <SlidingTabs
                ariaLabel="Repository connection source"
                value={mode}
                onChange={(next) => {
                  setMode(next);
                  setTouched(false);
                  setFormError(null);
                }}
                options={[
                  { value: 'local', label: 'Local path' },
                  { value: 'url', label: 'Git URL (no login)' },
                ]}
              />
            </div>

            <form id="repository-form" onSubmit={onSubmit} className="space-y-4" noValidate>
              {mode === 'url' ? (
                <>
                  <Field
                    label="Public Git URL"
                    htmlFor="repo-url"
                    error={urlError}
                    hint="HTTPS URL of a public repo (e.g. https://github.com/encode/httpx.git)."
                  >
                    <input
                      id="repo-url"
                      className={monoFieldClass}
                      value={gitUrl}
                      onChange={(event) => setGitUrl(event.target.value)}
                      placeholder="https://github.com/owner/repo.git"
                      spellCheck={false}
                      autoComplete="off"
                    />
                  </Field>
                  <Field
                    label="Display name (optional)"
                    htmlFor="repo-name"
                    hint="Defaults to owner/repo from the URL."
                  >
                    <input
                      id="repo-name"
                      className={fieldClass}
                      value={displayName}
                      onChange={(event) => setDisplayName(event.target.value)}
                      placeholder="encode/httpx"
                      autoComplete="off"
                    />
                  </Field>
                  <Field
                    label="Commit depth (optional)"
                    htmlFor="repo-depth"
                    hint="Recent commits to fetch (leave blank for full history)."
                  >
                    <input
                      id="repo-depth"
                      type="number"
                      min={1}
                      max={5000}
                      className={monoFieldClass}
                      value={cloneDepth}
                      onChange={(event) => setCloneDepth(event.target.value)}
                    />
                  </Field>
                </>
              ) : (
                <>
                  <Field label="Display name" htmlFor="repo-name" error={nameError}>
                    <input
                      id="repo-name"
                      className={fieldClass}
                      value={displayName}
                      onChange={(event) => setDisplayName(event.target.value)}
                      placeholder="impactmind-core"
                      autoComplete="off"
                    />
                  </Field>
                  <Field
                    label="Repository path"
                    htmlFor="repo-path"
                    error={pathError}
                    hint="Absolute path to a local Git working tree."
                  >
                    <input
                      id="repo-path"
                      className={monoFieldClass}
                      value={path}
                      onChange={(event) => setPath(event.target.value)}
                      placeholder="D:/projects/example"
                      spellCheck={false}
                      autoComplete="off"
                    />
                  </Field>
                </>
              )}

              {formError ? (
                <div
                  role="alert"
                  className="rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs leading-relaxed text-risk-high"
                >
                  {formError}
                </div>
              ) : null}

              <Button type="submit" disabled={submitting} className="w-full">
                {submitting
                  ? mode === 'url'
                    ? 'Cloning…'
                    : 'Validating…'
                  : mode === 'url'
                    ? 'Clone & connect'
                    : 'Register repository'}
              </Button>
              <p className="text-xs leading-relaxed text-muted">
                {mode === 'url'
                  ? 'Clones anonymously into your allowed repository root with terminal prompts and hooks disabled.'
                  : 'Registration checks that the path is a Git working tree. Default branch and commit history are read locally.'}
              </p>
            </form>
          </Panel>
        </div>
      </div>

      <Dialog
        open={confirmDelete !== null}
        onClose={() => {
          if (!deleting) setConfirmDelete(null);
        }}
        title="Remove repository?"
        description={
          confirmDelete
            ? `This unregisters “${confirmDelete.name}” and deletes its stored analyses from IMPACTMIND. Local files on disk are not deleted.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 px-5 py-4">
          <Button variant="secondary" size="sm" disabled={deleting} onClick={() => setConfirmDelete(null)}>
            Cancel
          </Button>
          <Button variant="danger" size="sm" disabled={deleting} onClick={() => void onConfirmDelete()}>
            {deleting ? 'Removing…' : 'Remove repository'}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
