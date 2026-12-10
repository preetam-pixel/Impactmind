import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiClient } from '../api/client';
import { AnalysisResultView } from '../components/AnalysisResultView';
import { IconCheck, IconGitCommit } from '../components/icons';
import {
  AnimatedNumber,
  buttonStyles,
  Dot,
  EmptyState,
  ErrorNote,
  PageHeader,
  Panel,
  Skeleton,
  StatusBadge,
} from '../components/ui';
import { useAnalysisContext } from '../hooks/useAnalysis';

const PIPELINE_STAGES = ['diff', 'parse', 'graph', 'features', 'risk', 'tests'] as const;

function ResultSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Loading analysis result">
      <div className="space-y-2">
        <Skeleton className="h-3 w-28" />
        <Skeleton className="h-8 w-56" />
      </div>
      <Skeleton className="h-44 w-full rounded-[16px]" />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((key) => (
          <Skeleton key={key} className="h-24 w-full rounded-[16px]" />
        ))}
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <Skeleton className="h-64 w-full rounded-[16px]" />
        <Skeleton className="h-64 w-full rounded-[16px]" />
      </div>
    </div>
  );
}

export function AnalysisResultPage() {
  const { result, status, loading, error, refresh, analysisId } = useAnalysisContext();
  const [stageIdx, setStageIdx] = useState(0);

  useEffect(() => {
    if (!loading || !status || (status.status !== 'queued' && status.status !== 'running')) {
      setStageIdx(0);
      return;
    }
    const id = setInterval(() => {
      setStageIdx((prev) => Math.min(PIPELINE_STAGES.length - 1, prev + 1));
    }, 650);
    return () => clearInterval(id);
  }, [loading, status]);

  if (loading) {
    if (status && (status.status === 'queued' || status.status === 'running')) {
      const activeStage = status.status === 'queued' ? 0 : Math.max(1, stageIdx);
      return (
        <div className="mx-auto max-w-xl space-y-6 py-10">
          <PageHeader
            eyebrow="Analysis"
            title="Analysis in progress"
            description="IMPACTMIND is inspecting the diff, building the dependency graph and scoring risk."
          />
          <Panel>
            <div className="flex flex-col items-center gap-5 py-4 text-center">
              <div className="relative grid h-14 w-14 place-items-center">
                <span className="absolute inset-0 animate-halo-pulse rounded-full border border-accent/40 bg-[#EEF3FE]" />
                <span className="relative h-3 w-3 animate-pulse-soft rounded-full bg-accent" />
              </div>
              <div className="flex flex-col items-center gap-2">
                <StatusBadge status={status.status} />
                <p className="text-sm text-ink">
                  {status.status === 'queued'
                    ? 'Waiting for a worker to pick up the run.'
                    : `Running ${PIPELINE_STAGES[activeStage]} stage across repository graph…`}
                </p>
                <p className="flex items-center gap-2 text-xs text-muted">
                  <Dot tone="accent" pulse />
                  Polling status every 750 ms
                </p>
              </div>

              <ol className="grid w-full grid-cols-6 gap-1.5 pt-1 text-[11px]">
                {PIPELINE_STAGES.map((stage, idx) => {
                  const done = status.status === 'running' && idx < activeStage;
                  const current = idx === activeStage;
                  return (
                    <li key={stage} className="flex flex-col items-center gap-1.5">
                      <span
                        className={`grid h-6 w-6 place-items-center rounded-full border text-[10px] font-semibold transition-all duration-300 ${
                          done
                            ? 'border-[#BBF7D0] bg-[#F0FDF4] text-risk-low'
                            : current
                              ? 'scale-110 border-accent bg-[#EEF3FE] text-accent shadow-sm'
                              : 'border-line bg-raised text-muted'
                        }`}
                      >
                        {done ? <IconCheck className="h-3 w-3" /> : idx + 1}
                      </span>
                      <span
                        className={`font-mono capitalize transition-colors ${
                          current ? 'font-semibold text-ink' : 'text-muted'
                        }`}
                      >
                        {stage}
                      </span>
                    </li>
                  );
                })}
              </ol>

              <dl className="mt-1 grid w-full max-w-xs grid-cols-2 gap-3 text-left text-xs">
                <div className="rounded-[10px] border border-line bg-raised p-2.5">
                  <dt className="text-muted">Changed files</dt>
                  <dd className="mt-0.5 text-base font-semibold text-ink tabular-nums">
                    <AnimatedNumber value={status.changed_file_count} />
                  </dd>
                </div>
                <div className="rounded-[10px] border border-line bg-raised p-2.5">
                  <dt className="text-muted">Started</dt>
                  <dd className="mt-0.5 text-xs font-medium text-ink">
                    {new Date(status.started_at).toLocaleTimeString()}
                  </dd>
                </div>
              </dl>
            </div>
          </Panel>
        </div>
      );
    }
    return <ResultSkeleton />;
  }

  if (error) {
    return (
      <div className="space-y-6">
        <PageHeader
          eyebrow="Analysis"
          title="Analysis result"
          description={analysisId ? `Run ${analysisId.slice(0, 8)}` : undefined}
          actions={
            <Link to="/history" className={buttonStyles('secondary', 'md')}>
              Back to history
            </Link>
          }
        />
        <ErrorNote message={error} onRetry={refresh} />
      </div>
    );
  }

  if (!result) {
    return (
      <div className="space-y-6">
        <PageHeader
          eyebrow="Analysis"
          title="No analysis selected"
          description="Choose a stored run from history or start a new comparison."
        />
        <Panel>
          <EmptyState
            icon={<IconGitCommit className="h-4 w-4" />}
            title="Nothing to display"
            description="An analysis result appears here after a run succeeds."
            action={
              <Link to="/compare" className={buttonStyles('primary', 'sm')}>
                New analysis
              </Link>
            }
          />
        </Panel>
      </div>
    );
  }

  return (
    <AnalysisResultView
      result={result}
      onRefresh={refresh}
      reportUrlFor={(format) => apiClient.reportUrl(result.analysis_id, format)}
    />
  );
}
