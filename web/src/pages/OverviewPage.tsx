import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { apiClient } from '../api/client';
import {
  IconArrowRight,
  IconCheckCircle,
  IconCompare,
  IconFile,
  IconGitCommit,
  IconLayers,
  IconPlus,
  IconRepository,
  IconShield,
  IconSparkle,
} from '../components/icons';
import { useToast } from '../components/Toast';
import {
  AnimatedNumber,
  Badge,
  Button,
  buttonStyles,
  DetailList,
  Dot,
  EmptyState,
  ErrorNote,
  fieldClass,
  formatRelative,
  Metric,
  monoFieldClass,
  PageHeader,
  Panel,
  RiskBadge,
  shortId,
  Skeleton,
  SlidingTabs,
  StatusBadge,
} from '../components/ui';
import { useApiResource } from '../hooks/useApiResource';
import type { MLModelMetadata, MLTrainingProgress, RiskCategory } from '../types/api';

const PRESET_TRAINING_LINKS: { label: string; url: string }[] = [
  { label: 'pallets/click', url: 'https://github.com/pallets/click.git' },
  { label: 'encode/httpx', url: 'https://github.com/encode/httpx.git' },
  { label: 'psf/requests', url: 'https://github.com/psf/requests.git' },
  { label: 'pallets/flask', url: 'https://github.com/pallets/flask.git' },
];

function parseTrainingUrls(raw: string): string[] {
  const seen = new Set<string>();
  for (const part of raw.split(/[\n,]+/)) {
    const trimmed = part.trim();
    if (trimmed) seen.add(trimmed);
  }
  return Array.from(seen);
}

const RISK_ORDER: RiskCategory[] = ['Low', 'Medium', 'High'];

const riskBar: Record<RiskCategory, string> = {
  Low: 'bg-risk-low',
  Medium: 'bg-risk-medium',
  High: 'bg-risk-high',
};

function OverviewSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Loading overview">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((key) => (
          <Skeleton key={key} className="h-[108px] w-full rounded-[16px]" />
        ))}
      </div>
      <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
        <Skeleton className="h-64 w-full rounded-[16px]" />
        <Skeleton className="h-64 w-full rounded-[16px]" />
      </div>
      <Skeleton className="h-72 w-full rounded-[16px]" />
    </div>
  );
}

export function OverviewPage() {
  const { notify } = useToast();
  const navigate = useNavigate();
  const resource = useApiResource(async (signal) => {
    const [health, info, repositories, analyses, ml] = await Promise.all([
      apiClient.getHealth(signal),
      apiClient.getInfo(signal),
      apiClient.listRepositories(signal),
      apiClient.listAnalyses(signal),
      apiClient.getMlStatus(signal).catch(() => ({ available: false, model: null })),
    ]);
    return { health, info, repositories, analyses, ml };
  }, []);

  const data = resource.data;
  const analyses = useMemo(() => data?.analyses ?? [], [data]);
  const repositories = useMemo(() => data?.repositories ?? [], [data]);
  const [trainedModel, setTrainedModel] = useState<MLModelMetadata | null>(null);
  const [trainSourceMode, setTrainSourceMode] = useState<'links' | 'repos'>('links');
  const [trainingUrlsText, setTrainingUrlsText] = useState('');
  const [maxTrainCommits, setMaxTrainCommits] = useState(120);
  const [selectedTrainRepoIds, setSelectedTrainRepoIds] = useState<string[]>([]);
  const [algorithm, setAlgorithm] = useState<'auto' | 'logistic' | 'random_forest'>('auto');
  const [training, setTraining] = useState(false);
  const [trainProgress, setTrainProgress] = useState<MLTrainingProgress | null>(null);
  const trainingRef = useRef(false);
  const [trainError, setTrainError] = useState<string | null>(null);
  const [guideOpen, setGuideOpen] = useState<boolean | null>(null);
  const [quickUrl, setQuickUrl] = useState('');
  const [quickCloning, setQuickCloning] = useState(false);
  const [quickCloneError, setQuickCloneError] = useState<string | null>(null);

  const parsedTrainingUrls = useMemo(() => parseTrainingUrls(trainingUrlsText), [trainingUrlsText]);

  useEffect(() => {
    setTrainedModel(data?.ml.model ?? null);
  }, [data?.ml.model]);

  useEffect(() => {
    if (selectedTrainRepoIds.length === 0 && repositories.length > 0) {
      setSelectedTrainRepoIds([repositories[0].repository_id]);
    }
  }, [repositories, selectedTrainRepoIds.length]);

  useEffect(() => {
    if (!training) return;
    let active = true;
    const poll = async () => {
      try {
        const snapshot = await apiClient.getMlProgress();
        if (active && trainingRef.current && snapshot && snapshot.stage !== 'idle') {
          setTrainProgress((prev) =>
            prev && snapshot.progress_percent < prev.progress_percent && snapshot.stage !== 'failed'
              ? prev
              : snapshot,
          );
        }
      } catch {
        // Keep the local indeterminate/last state if a poll fails transiently.
      }
    };
    void poll();
    const timer = setInterval(() => void poll(), 350);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [training]);

  function togglePresetLink(url: string) {
    const existing = parseTrainingUrls(trainingUrlsText);
    const next = existing.includes(url)
      ? existing.filter((item) => item !== url)
      : [...existing, url];
    setTrainingUrlsText(next.join('\n'));
    setTrainError(null);
  }

  function toggleTrainRepo(repositoryId: string) {
    setSelectedTrainRepoIds((prev) =>
      prev.includes(repositoryId)
        ? prev.filter((id) => id !== repositoryId)
        : [...prev, repositoryId],
    );
  }

  async function onTrainModel(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (trainSourceMode === 'links') {
      if (parsedTrainingUrls.length === 0) {
        setTrainError('Paste one or more public Git URLs (one per line) to train from links.');
        return;
      }
      trainingRef.current = true;
      setTraining(true);
      setTrainError(null);
      setTrainProgress({
        active: true,
        stage: 'cloning',
        progress_percent: 4,
        message: `Cloning ${parsedTrainingUrls.length} repository link(s) into temporary sandbox…`,
        current_source: null,
        completed_sources: 0,
        total_sources: parsedTrainingUrls.length,
        current_commit: 0,
        total_commits: 0,
        updated_at: new Date().toISOString(),
      });
      try {
        const model = await apiClient.trainMlModel({
          repository_urls: parsedTrainingUrls,
          max_commits: maxTrainCommits,
          algorithm,
        });
        trainingRef.current = false;
        setTrainedModel(model);
        setTrainProgress({
          active: false,
          stage: 'succeeded',
          progress_percent: 100,
          message: `Trained ${model.algorithm} model (v${model.model_version})`,
          current_source: model.repository_name,
          completed_sources: parsedTrainingUrls.length,
          total_sources: parsedTrainingUrls.length,
          current_commit: model.commit_count_scanned,
          total_commits: model.commit_count_scanned,
          updated_at: new Date().toISOString(),
        });
        notify(`Trained ${model.algorithm} ML model (${model.model_version}) from temporary links.`);
      } catch (error: unknown) {
        trainingRef.current = false;
        setTrainError(error instanceof Error ? error.message : 'ML training failed');
        setTrainProgress(null);
      } finally {
        trainingRef.current = false;
        setTraining(false);
      }
      return;
    }

    if (selectedTrainRepoIds.length === 0) return;
    trainingRef.current = true;
    setTraining(true);
    setTrainError(null);
    setTrainProgress({
      active: true,
      stage: 'mining',
      progress_percent: 6,
      message: `Mining commit history across ${selectedTrainRepoIds.length} repository(ies)…`,
      current_source: null,
      completed_sources: 0,
      total_sources: selectedTrainRepoIds.length,
      current_commit: 0,
      total_commits: 0,
      updated_at: new Date().toISOString(),
    });
    try {
      const payload =
        selectedTrainRepoIds.length === 1
          ? { repository_id: selectedTrainRepoIds[0], algorithm }
          : { repository_ids: selectedTrainRepoIds, algorithm };
      const model = await apiClient.trainMlModel(payload);
      trainingRef.current = false;
      setTrainedModel(model);
      setTrainProgress({
        active: false,
        stage: 'succeeded',
        progress_percent: 100,
        message: `Trained ${model.algorithm} model (v${model.model_version})`,
        current_source: model.repository_name,
        completed_sources: selectedTrainRepoIds.length,
        total_sources: selectedTrainRepoIds.length,
        current_commit: model.commit_count_scanned,
        total_commits: model.commit_count_scanned,
        updated_at: new Date().toISOString(),
      });
      notify(`Trained ${model.algorithm} ML model (${model.model_version}).`);
    } catch (error: unknown) {
      trainingRef.current = false;
      setTrainError(error instanceof Error ? error.message : 'ML training failed');
      setTrainProgress(null);
    } finally {
      trainingRef.current = false;
      setTraining(false);
    }
  }

  const succeeded = analyses.filter((item) => item.status === 'succeeded').length;
  const finished = analyses.filter(
    (item) => item.status === 'succeeded' || item.status === 'failed' || item.status === 'cancelled',
  ).length;
  const successRate = finished > 0 ? Math.round((succeeded / finished) * 100) : null;

  const riskCounts = useMemo(
    () =>
      RISK_ORDER.reduce<Record<RiskCategory, number>>(
        (counts, category) => {
          counts[category] = analyses.filter((item) => item.risk_category === category).length;
          return counts;
        },
        { Low: 0, Medium: 0, High: 0 },
      ),
    [analyses],
  );
  const riskTotal = RISK_ORDER.reduce((total, category) => total + riskCounts[category], 0);

  const repositoryNames = useMemo(
    () => new Map(repositories.map((repository) => [repository.repository_id, repository.display_name])),
    [repositories],
  );

  const recent = analyses.slice(0, 6);
  const showQuickStart = guideOpen ?? (repositories.length === 0 || analyses.length === 0);

  async function onQuickClone(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const url = quickUrl.trim();
    if (!url) {
      setQuickCloneError('Enter a public http(s) Git URL to clone.');
      return;
    }
    setQuickCloning(true);
    setQuickCloneError(null);
    try {
      const cloned = await apiClient.cloneRepository({ url, display_name: null, depth: 50 });
      notify(`Cloned ${cloned.display_name}. Ready to analyze pre-commit files.`);
      setQuickUrl('');
      navigate(`/compare?repository=${cloned.repository_id}`);
    } catch (error: unknown) {
      setQuickCloneError(error instanceof Error ? error.message : 'Git clone failed');
    } finally {
      setQuickCloning(false);
    }
  }

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Workspace"
        title="Overview"
        description="The live state of your registered repositories, analyses and regression risk."
        actions={
          <>
            {repositories.length > 0 && analyses.length > 0 ? (
              <Button
                variant="ghost"
                size="md"
                onClick={() => setGuideOpen(!showQuickStart)}
              >
                <IconSparkle className="h-4 w-4 text-accent" />
                {showQuickStart ? 'Hide guide' : 'Quick start'}
              </Button>
            ) : null}
            <Link to="/repositories" className={buttonStyles('secondary', 'md')}>
              <IconPlus className="h-4 w-4" />
              Add repository
            </Link>
            <Link to="/compare" className={buttonStyles('primary', 'md')}>
              <IconCompare className="h-4 w-4" />
              New analysis
            </Link>
          </>
        }
      />

      {resource.error ? <ErrorNote message={resource.error} onRetry={resource.refresh} /> : null}

      {resource.loading ? (
        <OverviewSkeleton />
      ) : data ? (
        <>
          {showQuickStart ? (
            <Panel
              eyebrow="Workflow"
              title="Pre-commit impact workflow"
              subtitle="Pull any repository, supply new or updated code files, and preview blast radius before committing"
              actions={
                repositories.length > 0 || analyses.length > 0 ? (
                  <Button variant="ghost" size="sm" onClick={() => setGuideOpen(false)}>
                    Dismiss
                  </Button>
                ) : null
              }
            >
              <div className="grid gap-6 lg:grid-cols-[1.25fr_0.95fr] lg:items-center">
                <div className="space-y-4">
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="rounded-[12px] border border-line bg-raised p-3.5 transition-shadow hover:shadow-card">
                      <div className="flex items-center gap-2 text-xs font-semibold text-ink">
                        <span className="grid h-6 w-6 place-items-center rounded-[8px] bg-[#EEF3FE] text-accent">
                          <IconRepository className="h-3.5 w-3.5" />
                        </span>
                        1. Pull or clone repo
                      </div>
                      <p className="mt-1.5 text-xs leading-relaxed text-muted">
                        Connect a local repo or clone a public URL anonymously.
                      </p>
                    </div>
                    <div className="rounded-[12px] border border-line bg-raised p-3.5 transition-shadow hover:shadow-card">
                      <div className="flex items-center gap-2 text-xs font-semibold text-ink">
                        <span className="grid h-6 w-6 place-items-center rounded-[8px] bg-[#F4F1FE] text-[#6B4FD9]">
                          <IconFile className="h-3.5 w-3.5" />
                        </span>
                        2. Give pre-commit file
                      </div>
                      <p className="mt-1.5 text-xs leading-relaxed text-muted">
                        Upload or edit files directly — no commits needed yet.
                      </p>
                    </div>
                    <div className="rounded-[12px] border border-line bg-raised p-3.5 transition-shadow hover:shadow-card">
                      <div className="flex items-center gap-2 text-xs font-semibold text-ink">
                        <span className="grid h-6 w-6 place-items-center rounded-[8px] bg-[#ECFDF5] text-[#15803D]">
                          <IconLayers className="h-3.5 w-3.5" />
                        </span>
                        3. Inspect impact
                      </div>
                      <p className="mt-1.5 text-xs leading-relaxed text-muted">
                        Explore dependency physics, ML risk score, tests, and AI reasoning.
                      </p>
                    </div>
                  </div>

                  <form
                    onSubmit={onQuickClone}
                    className="flex flex-col gap-2 sm:flex-row sm:items-center"
                  >
                    <input
                      type="url"
                      aria-label="Quick clone public Git URL"
                      placeholder="https://github.com/owner/repo.git"
                      value={quickUrl}
                      onChange={(event) => {
                        setQuickUrl(event.target.value);
                        setQuickCloneError(null);
                      }}
                      className={`${fieldClass} !font-mono !text-xs flex-1`}
                    />
                    <Button type="submit" disabled={quickCloning} className="shrink-0">
                      <IconPlus className="h-3.5 w-3.5" />
                      {quickCloning ? 'Cloning…' : 'Clone & analyze'}
                    </Button>
                    <Link to="/compare" className={buttonStyles('secondary', 'md', 'shrink-0')}>
                      Go to pre-commit
                      <IconArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </form>
                  {quickCloneError ? (
                    <p role="alert" className="text-xs text-risk-high">
                      {quickCloneError}
                    </p>
                  ) : null}
                </div>

                <div className="rounded-[12px] border border-line bg-canvas p-3">
                  <svg
                    viewBox="0 0 380 120"
                    className="h-auto w-full"
                    role="img"
                    aria-label="Pre-commit analysis flow preview"
                  >
                    <path
                      id="intro-flow-1"
                      d="M 102 60 C 122 60, 126 60, 146 60"
                      fill="none"
                      stroke="#8EB8F5"
                      strokeWidth="2"
                      strokeDasharray="5 4"
                      className="animate-flow-dash"
                    />
                    <path
                      id="intro-flow-2"
                      d="M 244 60 C 264 60, 268 60, 288 60"
                      fill="none"
                      stroke="#B6A6F5"
                      strokeWidth="2"
                      strokeDasharray="5 4"
                      className="animate-flow-dash"
                    />
                    <circle r="3.2" fill="#557DEB">
                      <animateMotion dur="1.7s" repeatCount="indefinite" path="M 102 60 C 122 60, 126 60, 146 60" />
                    </circle>
                    <circle r="3.2" fill="#6B4FD9">
                      <animateMotion dur="1.7s" begin="0.45s" repeatCount="indefinite" path="M 244 60 C 264 60, 268 60, 288 60" />
                    </circle>

                    <rect x="8" y="34" width="94" height="52" rx="11" fill="#FFF7ED" stroke="#F5B99D" strokeWidth="1.5" />
                    <text x="55" y="56" textAnchor="middle" fill="#9A3412" fontSize="11" fontWeight="600">
                      New / Updated
                    </text>
                    <text x="55" y="72" textAnchor="middle" fill="#81869A" fontSize="9.5" fontFamily="JetBrains Mono, monospace">
                      pre-commit file
                    </text>

                    <rect x="146" y="30" width="98" height="60" rx="11" fill="#EEF3FE" stroke="#8EB8F5" strokeWidth="1.5" />
                    <text x="195" y="55" textAnchor="middle" fill="#1E40AF" fontSize="11" fontWeight="600">
                      AST + Graph
                    </text>
                    <text x="195" y="71" textAnchor="middle" fill="#81869A" fontSize="9.5" fontFamily="JetBrains Mono, monospace">
                      blast radius
                    </text>

                    <rect x="288" y="34" width="84" height="52" rx="11" fill="#ECFDF5" stroke="#91D9BD" strokeWidth="1.5" />
                    <text x="330" y="56" textAnchor="middle" fill="#15803D" fontSize="11" fontWeight="600">
                      Risk + AI
                    </text>
                    <text x="330" y="72" textAnchor="middle" fill="#81869A" fontSize="9.5" fontFamily="JetBrains Mono, monospace">
                      ML + tests
                    </text>
                  </svg>
                </div>
              </div>
            </Panel>
          ) : null}

          <div className="stagger-children grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Metric
              label="Repositories"
              tone="blue"
              value={<AnimatedNumber value={repositories.length} />}
              hint={repositories.length === 0 ? 'Connect a local Git working tree' : 'Connected to the analysis API'}
              icon={<IconRepository className="h-4 w-4" />}
            />
            <Metric
              label="Analyses"
              tone="lavender"
              value={<AnimatedNumber value={analyses.length} />}
              hint={analyses.length === 0 ? 'No runs stored yet' : `${finished} completed`}
              icon={<IconGitCommit className="h-4 w-4" />}
            />
            <Metric
              label="Success rate"
              tone="mint"
              value={successRate === null ? '—' : <AnimatedNumber value={successRate} suffix="%" />}
              hint={finished === 0 ? 'Awaiting the first run' : `${succeeded} of ${finished} completed runs`}
              icon={<IconCheckCircle className="h-4 w-4" />}
            />
            <Metric
              label="High risk"
              tone="peach"
              value={<AnimatedNumber value={riskCounts.High} />}
              hint={
                riskTotal === 0
                  ? 'No scored analyses yet'
                  : `${Math.round((riskCounts.High / riskTotal) * 100)}% of scored runs`
              }
              icon={<IconShield className="h-4 w-4" />}
            />
          </div>

          <div className="grid gap-6 xl:grid-cols-[1.35fr_1fr]">
            <Panel
              title="Risk distribution"
              subtitle="Stored analyses grouped by heuristic category"
            >
              {riskTotal === 0 ? (
                <EmptyState
                  icon={<IconShield className="h-4 w-4" />}
                  title="No scored analyses"
                  description="Run an analysis to see how changes distribute across risk categories."
                  action={
                    <Link to="/compare" className={buttonStyles('secondary', 'sm')}>
                      Start an analysis
                      <IconArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  }
                />
              ) : (
                <div className="space-y-5">
                  <div className="flex h-3 w-full overflow-hidden rounded-full bg-sidebar">
                    {RISK_ORDER.map((category) =>
                      riskCounts[category] > 0 ? (
                        <div
                          key={category}
                          className={`${riskBar[category]} origin-left animate-bar-grow transition-all duration-300`}
                          style={{ width: `${(riskCounts[category] / riskTotal) * 100}%` }}
                          title={`${category}: ${riskCounts[category]}`}
                        />
                      ) : null,
                    )}
                  </div>
                  <ul className="space-y-3">
                    {RISK_ORDER.map((category) => (
                      <li key={category} className="flex items-center justify-between gap-3 text-sm">
                        <RiskBadge category={category} />
                        <span className="flex items-center gap-3 text-xs text-muted">
                          <span className="font-medium tabular-nums text-ink">
                            {riskCounts[category]} · {Math.round((riskCounts[category] / riskTotal) * 100)}%
                          </span>
                          <span className="h-2 w-20 overflow-hidden rounded-full bg-sidebar">
                            <span
                              className={`block h-full origin-left animate-bar-grow rounded-full transition-all duration-300 ${riskBar[category]}`}
                              style={{ width: `${(riskCounts[category] / riskTotal) * 100}%` }}
                            />
                          </span>
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="border-t border-line pt-3 text-xs leading-relaxed text-muted">
                    Categories come from the deterministic heuristic engine. They are advisory and do
                    not block a merge.
                  </p>
                </div>
              )}
            </Panel>

            <Panel title="System" subtitle="Runtime values reported by the API">
              <DetailList
                items={[
                  [
                    'API',
                    <Badge key="api" tone={data.health.status === 'ok' ? 'success' : 'warning'}>
                      <Dot tone={data.health.status === 'ok' ? 'success' : 'warning'} />
                      {data.health.status}
                    </Badge>,
                  ],
                  [
                    'Database',
                    <Badge key="db" tone={data.health.database === 'ok' ? 'success' : 'danger'}>
                      <Dot tone={data.health.database === 'ok' ? 'success' : 'danger'} />
                      {data.health.database}
                    </Badge>,
                  ],
                  ['Environment', data.health.environment],
                  ['Version', <span key="version" className="font-mono text-xs">{data.info.version}</span>],
                  [
                    'Analysis schema',
                    <span key="as" className="font-mono text-xs">
                      {data.info.analysis_schema_version}
                    </span>,
                  ],
                  [
                    'Feature schema',
                    <span key="fs" className="font-mono text-xs">
                      {data.info.feature_schema_version}
                    </span>,
                  ],
                  [
                    'Risk engine',
                    <span key="risk">
                      {trainedModel
                        ? `ML (${trainedModel.algorithm} · ${trainedModel.model_version}) + Heuristic fallback`
                        : 'Heuristic · deterministic'}
                    </span>,
                  ],
                ]}
              />
            </Panel>
          </div>

          <Panel
            title="ML risk model"
            subtitle="Train directly from public Git links in a transient sandbox without adding repositories to your project"
            actions={
              <Badge tone={trainedModel ? 'lavender' : 'neutral'}>
                {trainedModel ? `${trainedModel.algorithm} · v${trainedModel.model_version}` : 'Not trained'}
              </Badge>
            }
          >
            <div className="grid gap-6 lg:grid-cols-[1.1fr_1.1fr]">
              <div>
                {trainedModel ? (
                  <div className="space-y-3">
                    <div className="grid gap-3 sm:grid-cols-4">
                      <div className="rounded-[12px] border border-line bg-raised p-3">
                        <p className="text-xs font-medium text-muted">F1</p>
                        <p className="mt-1 text-lg font-semibold text-ink tabular-nums">
                          {trainedModel.metrics.f1.toFixed(2)}
                        </p>
                      </div>
                      <div className="rounded-[12px] border border-line bg-raised p-3">
                        <p className="text-xs font-medium text-muted">ROC-AUC</p>
                        <p className="mt-1 text-lg font-semibold text-ink tabular-nums">
                          {trainedModel.metrics.roc_auc !== null
                            ? trainedModel.metrics.roc_auc.toFixed(2)
                            : '—'}
                        </p>
                      </div>
                      <div className="rounded-[12px] border border-line bg-raised p-3">
                        <p className="text-xs font-medium text-muted">Accuracy</p>
                        <p className="mt-1 text-lg font-semibold text-ink tabular-nums">
                          {(trainedModel.metrics.accuracy * 100).toFixed(0)}%
                        </p>
                      </div>
                      <div className="rounded-[12px] border border-line bg-raised p-3">
                        <p className="text-xs font-medium text-muted">Samples</p>
                        <p className="mt-1 text-lg font-semibold text-ink tabular-nums">
                          {trainedModel.metrics.train_samples + trainedModel.metrics.test_samples}
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                      {trainedModel.repository_urls?.length ? (
                        <Badge tone="mint">Trained via Git links</Badge>
                      ) : null}
                      <span>
                        Trained on{' '}
                        <span className="font-medium text-ink">
                          {trainedModel.repository_names?.length
                            ? trainedModel.repository_names.join(', ')
                            : trainedModel.repository_name}
                        </span>{' '}
                        ({trainedModel.commit_count_scanned} commits scanned ·{' '}
                        {trainedModel.label_strategy}) {formatRelative(trainedModel.trained_at)}.
                      </span>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs leading-relaxed text-muted">
                    No trained ML artifact found yet. Analyses currently use the deterministic
                    heuristic scorer. Paste public Git links on the right to mine historical
                    commits transiently and train a classifier without cluttering your workspace.
                  </p>
                )}
              </div>

              <form onSubmit={onTrainModel} className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <SlidingTabs
                    ariaLabel="ML training source"
                    compact
                    value={trainSourceMode}
                    onChange={(next) => {
                      setTrainSourceMode(next);
                      setTrainError(null);
                    }}
                    options={[
                      { value: 'links', label: 'Git links (temporary)' },
                      { value: 'repos', label: 'Project repos' },
                    ]}
                  />
                  {trainSourceMode === 'links' ? (
                    <Badge tone="accent">
                      {parsedTrainingUrls.length}{' '}
                      {parsedTrainingUrls.length === 1 ? 'link' : 'links'}
                    </Badge>
                  ) : null}
                </div>

                {trainSourceMode === 'links' ? (
                  <div className="space-y-2.5 rounded-[12px] border border-line bg-raised p-3">
                    <textarea
                      aria-label="Training Git repository URLs"
                      rows={3}
                      disabled={training}
                      spellCheck={false}
                      placeholder={
                        'https://github.com/pallets/click.git\nhttps://github.com/encode/httpx.git'
                      }
                      value={trainingUrlsText}
                      onChange={(event) => {
                        setTrainingUrlsText(event.target.value);
                        setTrainError(null);
                      }}
                      className={`${monoFieldClass} min-h-[78px] resize-y`}
                    />
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] font-medium text-muted">Quick add:</span>
                      {PRESET_TRAINING_LINKS.map((preset) => {
                        const active = parsedTrainingUrls.includes(preset.url);
                        return (
                          <button
                            key={preset.url}
                            type="button"
                            disabled={training}
                            onClick={() => togglePresetLink(preset.url)}
                            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                              active
                                ? 'border-accent bg-[#EEF3FE] text-accent'
                                : 'border-line bg-surface text-muted hover:border-line-strong hover:text-ink'
                            }`}
                          >
                            {active ? '✓ ' : '+ '}
                            {preset.label}
                          </button>
                        );
                      })}
                    </div>
                    <p className="text-[11px] leading-relaxed text-muted">
                      Repos are cloned to a temporary folder for commit mining, then deleted. None
                      are added to your Repositories list.
                    </p>
                  </div>
                ) : (
                  <div className="rounded-[12px] border border-line bg-raised p-3">
                    <div className="flex items-center justify-between text-xs text-muted">
                      <span>Project repositories ({selectedTrainRepoIds.length} selected)</span>
                      {repositories.length > 1 ? (
                        <button
                          type="button"
                          disabled={training}
                          onClick={() =>
                            setSelectedTrainRepoIds(
                              selectedTrainRepoIds.length === repositories.length
                                ? [repositories[0].repository_id]
                                : repositories.map((repo) => repo.repository_id),
                            )
                          }
                          className="font-medium text-accent transition-colors hover:text-accent-deep disabled:opacity-50"
                        >
                          {selectedTrainRepoIds.length === repositories.length
                            ? 'First only'
                            : 'Select all'}
                        </button>
                      ) : null}
                    </div>
                    <div
                      role="group"
                      aria-label="Training repositories"
                      className="mt-2 max-h-28 space-y-1 overflow-y-auto"
                    >
                      {repositories.length === 0 ? (
                        <p className="py-1 text-xs text-muted">No repositories connected</p>
                      ) : (
                        repositories.map((repo) => (
                          <label
                            key={repo.repository_id}
                            className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1 text-xs text-ink transition-colors hover:bg-surface"
                          >
                            <input
                              type="checkbox"
                              checked={selectedTrainRepoIds.includes(repo.repository_id)}
                              onChange={() => toggleTrainRepo(repo.repository_id)}
                              disabled={training}
                              className="h-3.5 w-3.5 rounded border-line-strong accent-accent"
                            />
                            <span className="truncate">{repo.display_name}</span>
                          </label>
                        ))
                      )}
                    </div>
                  </div>
                )}

                <div className="grid gap-2.5 sm:grid-cols-2">
                  {trainSourceMode === 'links' ? (
                    <select
                      aria-label="Max commits per link"
                      value={maxTrainCommits}
                      onChange={(event) => setMaxTrainCommits(Number(event.target.value))}
                      disabled={training}
                      className={fieldClass}
                    >
                      <option value={60}>60 commits / link (fast)</option>
                      <option value={120}>120 commits / link</option>
                      <option value={200}>200 commits / link</option>
                      <option value={300}>300 commits / link</option>
                    </select>
                  ) : null}
                  <select
                    aria-label="ML algorithm"
                    value={algorithm}
                    onChange={(event) =>
                      setAlgorithm(event.target.value as 'auto' | 'logistic' | 'random_forest')
                    }
                    disabled={training}
                    className={`${fieldClass} ${trainSourceMode === 'repos' ? 'sm:col-span-2' : ''}`}
                  >
                    <option value="auto">Auto (best CV)</option>
                    <option value="logistic">Logistic</option>
                    <option value="random_forest">Random Forest</option>
                  </select>
                </div>

                {training || trainProgress ? (
                  <div
                    role="status"
                    aria-label="ML training progress"
                    className="animate-rise rounded-[12px] border border-line bg-raised p-3.5"
                  >
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="flex items-center gap-2 font-medium text-ink">
                        <Dot
                          tone={trainProgress?.stage === 'succeeded' ? 'success' : 'accent'}
                          pulse={training}
                        />
                        <span className="capitalize">
                          {trainProgress?.stage === 'cloning'
                            ? 'Cloning links'
                            : trainProgress?.stage === 'mining'
                              ? 'Mining commits'
                              : trainProgress?.stage === 'evaluating'
                                ? 'Fitting model'
                                : trainProgress?.stage === 'succeeded'
                                  ? 'Training complete'
                                  : 'Training'}
                        </span>
                      </span>
                      <span className="font-mono font-semibold text-accent tabular-nums">
                        {trainProgress?.progress_percent ?? 0}%
                      </span>
                    </div>

                    <div
                      role="progressbar"
                      aria-label="ML model training progress"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={trainProgress?.progress_percent ?? 0}
                      className="mt-2.5 h-2.5 w-full overflow-hidden rounded-full bg-sidebar"
                    >
                      <div
                        className={`h-full rounded-full transition-[width] duration-300 ease-out ${
                          trainProgress?.stage === 'succeeded'
                            ? 'bg-risk-low'
                            : 'bg-gradient-to-r from-[#557DEB] via-[#8EB8F5] to-[#B6A6F5]'
                        }`}
                        style={{
                          width: `${Math.max(4, trainProgress?.progress_percent ?? 0)}%`,
                        }}
                      />
                    </div>

                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
                      <span className="min-w-0 truncate">
                        {trainProgress?.message ?? 'Preparing training pipeline…'}
                      </span>
                      {trainProgress && trainProgress.total_sources > 0 ? (
                        <span className="shrink-0 font-mono tabular-nums">
                          repo {Math.min(trainProgress.completed_sources + (training ? 1 : 0), trainProgress.total_sources)}/{trainProgress.total_sources}
                        </span>
                      ) : null}
                    </div>
                  </div>
                ) : null}

                {trainError ? (
                  <div
                    role="alert"
                    className="rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs text-risk-high"
                  >
                    {trainError}
                  </div>
                ) : null}

                <Button
                  type="submit"
                  size="sm"
                  disabled={
                    training ||
                    (trainSourceMode === 'links'
                      ? parsedTrainingUrls.length === 0
                      : selectedTrainRepoIds.length === 0)
                  }
                >
                  {training
                    ? trainSourceMode === 'links'
                      ? 'Cloning links & training…'
                      : 'Mining & training…'
                    : trainSourceMode === 'links'
                      ? 'Train from Git links'
                      : trainedModel
                        ? 'Retrain ML model'
                        : 'Train ML model'}
                </Button>
              </form>
            </div>
          </Panel>

          <Panel
            title="Recent analyses"
            subtitle="Newest stored runs, each backed by an analysis result"
            actions={
              <Link
                to="/history"
                className="text-xs font-medium text-accent transition-colors hover:text-accent-deep"
              >
                View history
              </Link>
            }
            bodyClassName=""
          >
            {recent.length === 0 ? (
              <div className="p-5">
                <EmptyState
                  icon={<IconGitCommit className="h-4 w-4" />}
                  title="No analyses yet"
                  description="Compare two commits of a registered repository to create the first result."
                  action={
                    <Link to="/compare" className={buttonStyles('primary', 'sm')}>
                      New analysis
                    </Link>
                  }
                />
              </div>
            ) : (
              <>
                <ul className="divide-y divide-line sm:hidden">
                  {recent.map((item) => (
                    <li key={item.analysis_id} className="flex items-center gap-3 px-4 py-3">
                      <Link
                        to={`/analysis/${item.analysis_id}`}
                        className="font-mono text-xs font-medium text-accent"
                      >
                        {shortId(item.analysis_id)}
                      </Link>
                      <div className="ml-auto flex items-center gap-2">
                        <StatusBadge status={item.status} />
                        <RiskBadge category={item.risk_category} />
                      </div>
                    </li>
                  ))}
                </ul>
                <div className="hidden overflow-x-auto sm:block">
                  <table className="w-full min-w-[560px] text-left text-sm">
                    <thead>
                      <tr className="border-b border-line bg-raised text-xs font-medium text-muted">
                        <th className="px-5 py-2.5 font-medium">Analysis</th>
                        <th className="px-3 py-2.5 font-medium">Repository</th>
                        <th className="px-3 py-2.5 font-medium">Status</th>
                        <th className="px-3 py-2.5 font-medium">Risk</th>
                        <th className="px-5 py-2.5 text-right font-medium">Started</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {recent.map((item) => (
                        <tr key={item.analysis_id} className="transition-colors hover:bg-raised">
                          <td className="px-5 py-3">
                            <Link
                              to={`/analysis/${item.analysis_id}`}
                              className="font-mono text-xs font-medium text-accent transition-colors hover:text-accent-deep"
                            >
                              {shortId(item.analysis_id)}
                            </Link>
                          </td>
                          <td className="px-3 py-3 text-xs text-ink">
                            {repositoryNames.get(item.repository_id) ?? 'Unknown repository'}
                          </td>
                          <td className="px-3 py-3">
                            <StatusBadge status={item.status} />
                          </td>
                          <td className="px-3 py-3">
                            <RiskBadge category={item.risk_category} />
                          </td>
                          <td
                            className="px-5 py-3 text-right text-xs text-muted"
                            title={item.started_at}
                          >
                            {formatRelative(item.started_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </Panel>
        </>
      ) : null}
    </div>
  );
}
