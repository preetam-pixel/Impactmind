import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AiExplanationPanel } from './AiExplanationPanel';
import { DependencyGraphPanel } from './DependencyGraphPanel';
import {
  IconAlertTriangle,
  IconArrowLeft,
  IconCheckCircle,
  IconCopy,
  IconDownload,
  IconFile,
  IconGitCommit,
  IconLayers,
  IconRefresh,
  IconTest,
} from './icons';
import { useToast } from './Toast';
import {
  AnimatedNumber,
  Badge,
  Button,
  buttonStyles,
  copyToClipboard,
  DetailList,
  formatDate,
  Metric,
  Panel,
  pluralise,
  RiskBadge,
  shortId,
  StatusBadge,
} from './ui';
import type { AnalysisResult, ReportFormat, RiskCategory } from '../types/api';

const FORMATS: ReportFormat[] = ['json', 'csv'];

const riskStroke: Record<RiskCategory, string> = {
  Low: '#16A34A',
  Medium: '#D97706',
  High: '#DC2626',
};

const riskText: Record<RiskCategory, string> = {
  Low: 'text-risk-low',
  Medium: 'text-risk-medium',
  High: 'text-risk-high',
};

const changeTone: Record<string, string> = {
  added: 'text-risk-low',
  modified: 'text-risk-medium',
  deleted: 'text-risk-high',
  renamed: 'text-accent',
};

function RiskGauge({ score, category }: { score: number; category: RiskCategory }) {
  const radius = 46;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(1, score));
  const [animatedScore, setAnimatedScore] = useState(0);

  useEffect(() => {
    const id = requestAnimationFrame(() => setAnimatedScore(clamped));
    return () => cancelAnimationFrame(id);
  }, [clamped]);

  return (
    <div className="relative grid h-[132px] w-[132px] shrink-0 place-items-center">
      <svg viewBox="0 0 120 120" className="h-full w-full -rotate-90">
        <circle cx="60" cy="60" r={radius} fill="none" stroke="#E8E9F0" strokeWidth="9" />
        <circle
          cx="60"
          cy="60"
          r={radius}
          fill="none"
          stroke={riskStroke[category]}
          strokeWidth="9"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - animatedScore)}
          className="transition-[stroke-dashoffset] duration-700 ease-out"
        />
      </svg>
      <div className="absolute text-center">
        <p className={`text-2xl font-semibold tabular-nums ${riskText[category]}`}>
          <AnimatedNumber value={clamped} decimals={2} />
        </p>
        <p className="text-[11px] font-medium text-muted">score</p>
      </div>
    </div>
  );
}

function SectionEmpty({ children }: { children: string }) {
  return (
    <p className="rounded-[12px] border border-dashed border-line-strong bg-raised px-3 py-4 text-center text-xs text-muted">
      {children}
    </p>
  );
}

export function AnalysisResultView({
  result,
  reportUrlFor,
  onRefresh,
}: {
  result: AnalysisResult;
  reportUrlFor: (format: ReportFormat) => string;
  onRefresh?: () => void;
}) {
  const { notify } = useToast();
  const [copied, setCopied] = useState(false);
  const [expandedDiffs, setExpandedDiffs] = useState<Record<string, boolean>>({});
  const anyExecuted = result.test_recommendations?.some((item) => item.executed) ?? false;
  const category = result.risk.category;
  const heuristicRisk =
    result.heuristic_risk ?? (result.prediction_mode === 'heuristic' ? result.risk : null);
  const mlRisk = result.ml_risk ?? (result.prediction_mode === 'ml' ? result.risk : null);
  const scoreDelta = heuristicRisk && mlRisk ? mlRisk.score - heuristicRisk.score : null;
  const contributions = result.risk.contributions ?? [];
  const stageTimings = Object.entries(result.stage_timings_ms ?? {});
  const totalStageMs = stageTimings.reduce((sum, [, ms]) => sum + ms, 0);
  const maxStageMs = Math.max(1, ...stageTimings.map(([, ms]) => ms));
  const graphNodes = result.graph_snapshot?.nodes.length ?? null;
  const graphEdges = result.graph_snapshot?.edges.length ?? null;

  function toggleDiff(path: string) {
    setExpandedDiffs((prev) => ({ ...prev, [path]: !prev[path] }));
  }

  async function copyId() {
    const ok = await copyToClipboard(result.analysis_id);
    setCopied(ok);
    notify(ok ? 'Analysis ID copied.' : 'Could not copy the analysis ID.', ok ? 'success' : 'error');
    if (ok) setTimeout(() => setCopied(false), 2000);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <Link
            to="/history"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-muted transition-colors hover:text-ink"
          >
            <IconArrowLeft className="h-3.5 w-3.5" />
            Analysis history
          </Link>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-[26px]">
            Analysis result
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-xs text-muted">
            <StatusBadge status={result.execution_status} />
            <span className="inline-flex items-center gap-1 font-mono text-xs text-ink">
              {shortId(result.analysis_id)}
              <button
                type="button"
                onClick={copyId}
                aria-label="Copy analysis ID"
                className="rounded p-0.5 text-muted transition-colors hover:text-ink focus-visible:ring-2 focus-visible:ring-accent/40"
              >
                {copied ? (
                  <IconCheckCircle className="h-3.5 w-3.5 text-risk-low" />
                ) : (
                  <IconCopy className="h-3.5 w-3.5" />
                )}
              </button>
            </span>
            <span aria-hidden="true">·</span>
            <span>{formatDate(result.started_at)}</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onRefresh ? (
            <Button variant="secondary" size="sm" onClick={onRefresh}>
              <IconRefresh className="h-3.5 w-3.5" />
              Refresh
            </Button>
          ) : null}
          {FORMATS.map((fmt) => (
            <a
              key={fmt}
              href={reportUrlFor(fmt)}
              target="_blank"
              rel="noreferrer"
              className={buttonStyles('secondary', 'sm')}
            >
              <IconDownload className="h-3.5 w-3.5" />
              Export {fmt.toUpperCase()}
            </a>
          ))}
        </div>
      </div>

      <section className="rounded-[16px] border border-line bg-surface shadow-card">
        <div className="flex flex-col gap-6 p-5 sm:p-6 lg:flex-row lg:items-center">
          <RiskGauge score={result.risk.score} category={category} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <RiskBadge category={category} />
              <Badge tone="accent">{result.prediction_mode}</Badge>
              <span className="text-xs text-muted">Threshold {result.risk.threshold_config}</span>
            </div>
            <h2 className="mt-2.5 text-lg font-semibold tracking-tight text-ink">
              {category === 'High'
                ? 'Elevated regression risk'
                : category === 'Medium'
                  ? 'Moderate regression risk'
                  : 'Low regression risk'}
            </h2>
            <p className="mt-1 max-w-2xl text-sm leading-relaxed text-ink/80">
              {result.risk.rationale}
            </p>
            <dl className="mt-4 grid gap-x-6 gap-y-2 text-xs sm:grid-cols-2">
              <div className="flex items-center justify-between gap-3 border-b border-line pb-1.5">
                <dt className="text-muted">Comparison</dt>
                <dd className="font-mono font-medium text-ink">{result.comparison_kind}</dd>
              </div>
              <div className="flex items-center justify-between gap-3 border-b border-line pb-1.5">
                <dt className="text-muted">Model version</dt>
                <dd className="font-mono font-medium text-ink">
                  {result.model_version ?? 'heuristic-v1'}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3 border-b border-line pb-1.5">
                <dt className="text-muted">Schema</dt>
                <dd className="font-mono font-medium text-ink">
                  {result.schema_version ?? 'analysis-1.0'}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3 border-b border-line pb-1.5">
                <dt className="text-muted">Finished</dt>
                <dd className="text-ink">{formatDate(result.finished_at)}</dd>
              </div>
            </dl>

            <div className="mt-5 grid gap-3 sm:grid-cols-2">
              <div className="rounded-[12px] border border-line bg-raised px-4 py-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-ink">Deterministic heuristic</span>
                  {heuristicRisk ? <RiskBadge category={heuristicRisk.category} /> : null}
                </div>
                {heuristicRisk ? (
                  <div className="mt-2 flex items-baseline justify-between gap-3">
                    <span className={`text-xl font-semibold tabular-nums ${riskText[heuristicRisk.category]}`}>
                      <AnimatedNumber value={heuristicRisk.score} decimals={3} />
                    </span>
                    <span className="text-xs text-muted">
                      {result.prediction_mode === 'heuristic' ? 'Primary score' : 'Baseline reference'}
                    </span>
                  </div>
                ) : (
                  <p className="mt-2 text-xs text-muted">Unavailable for this run.</p>
                )}
              </div>

              <div className="rounded-[12px] border border-line bg-raised px-4 py-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-ink">ML risk probability</span>
                  {mlRisk ? <RiskBadge category={mlRisk.category} /> : <Badge tone="lavender">Not trained</Badge>}
                </div>
                {mlRisk ? (
                  <div className="mt-2 flex items-baseline justify-between gap-3">
                    <span className={`text-xl font-semibold tabular-nums ${riskText[mlRisk.category]}`}>
                      <AnimatedNumber value={mlRisk.score * 100} decimals={1} suffix="%" />
                    </span>
                    <span className="text-xs text-muted">
                      {scoreDelta !== null
                        ? `${heuristicRisk?.category === mlRisk.category ? 'Agrees' : 'Differs'} · Δ ${scoreDelta >= 0 ? '+' : ''}${scoreDelta.toFixed(2)}`
                        : `v${mlRisk.model_version ?? 'ml'}`}
                    </span>
                  </div>
                ) : (
                  <p className="mt-2 text-xs text-muted">
                    Train an ML model on Overview to compare ML probability side-by-side.
                  </p>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      <AiExplanationPanel analysisId={result.analysis_id} />

      <DependencyGraphPanel result={result} />

      <div className="stagger-children grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Metric
          label="Changed files"
          tone="blue"
          value={<AnimatedNumber value={result.changed_files?.length ?? 0} />}
          hint={`${result.changed_files?.reduce((sum, file) => sum + file.insertions, 0) ?? 0} insertions · ${
            result.changed_files?.reduce((sum, file) => sum + file.deletions, 0) ?? 0
          } deletions`}
          icon={<IconFile className="h-4 w-4" />}
        />
        <Metric
          label="Impacted components"
          tone="lavender"
          value={<AnimatedNumber value={result.impacted_components?.length ?? 0} />}
          hint="Downstream dependents in the dependency graph"
          icon={<IconLayers className="h-4 w-4" />}
        />
        <Metric
          label="Recommended tests"
          tone="mint"
          value={<AnimatedNumber value={result.test_recommendations?.length ?? 0} />}
          hint={anyExecuted ? 'Some tests report an execution result' : 'Suggestions only — not executed'}
          icon={<IconTest className="h-4 w-4" />}
        />
        <Metric
          label="Warnings"
          tone="peach"
          value={<AnimatedNumber value={result.warnings?.length ?? 0} />}
          hint={(result.warnings?.length ?? 0) === 0 ? 'No analysis warnings' : 'Review before merging'}
          icon={<IconAlertTriangle className="h-4 w-4" />}
        />
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-2">
        <Panel
          title="Risk factor breakdown"
          subtitle="Weighted contribution of each heuristic factor"
        >
          {contributions.length === 0 ? (
            <SectionEmpty>No risk factors were reported for this analysis.</SectionEmpty>
          ) : (
            <ul className="space-y-4">
              {contributions.map((factor) => (
                <li key={factor.factor}>
                  <div className="flex items-baseline justify-between gap-3">
                    <p className="font-mono text-xs font-medium text-ink">{factor.factor}</p>
                    <p
                      className={`text-xs font-medium tabular-nums ${
                        factor.contribution < 0 ? 'text-risk-low' : 'text-accent'
                      }`}
                    >
                      {factor.contribution >= 0
                        ? `+${factor.contribution.toFixed(3)}`
                        : factor.contribution.toFixed(3)}
                    </p>
                  </div>
                  <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-sidebar">
                    <div
                      className="h-full origin-left animate-bar-grow rounded-full bg-accent"
                      style={{ width: `${Math.min(100, factor.normalised_value * 100)}%` }}
                    />
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-muted">{factor.explanation}</p>
                  <p className="mt-0.5 font-mono text-[11px] text-muted">
                    raw {factor.raw_value} · normalised {factor.normalised_value.toFixed(2)} · weight{' '}
                    {factor.weight.toFixed(2)}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel title="Comparison" subtitle="Commits, provenance, and pipeline timings">
          <DetailList
            items={[
              [
                'Base commit',
                <span key="base" className="font-mono text-xs" title={result.base_commit?.sha}>
                  {result.base_commit?.short_sha ?? 'working tree'}
                </span>,
              ],
              [
                'Target commit',
                <span key="target" className="font-mono text-xs" title={result.target_commit?.sha}>
                  {result.target_commit?.short_sha ??
                    (result.comparison_kind === 'proposed_files'
                      ? 'pre-commit files'
                      : 'working tree')}
                </span>,
              ],
              ['Target message', result.target_commit?.message_summary ?? '—'],
              [
                'Authored',
                result.target_commit ? formatDate(result.target_commit.authored_at) : '—',
              ],
              [
                'Changed symbols',
                result.changed_symbols ? result.changed_symbols.length : 'not reported',
              ],
              ['Graph', graphNodes === null ? 'not reported' : `${graphNodes} nodes · ${graphEdges} edges`],
            ]}
          />
          {stageTimings.length > 0 ? (
            <div className="mt-4 border-t border-line pt-4">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-semibold text-ink">Pipeline execution timeline</p>
                <span className="font-mono text-xs tabular-nums text-muted">
                  {totalStageMs} ms total
                </span>
              </div>
              <ol className="mt-3 space-y-2">
                {stageTimings.map(([stage, ms]) => (
                  <li key={stage} className="grid grid-cols-[88px_1fr_54px] items-center gap-3 text-xs">
                    <span className="truncate font-medium capitalize text-ink">
                      {stage.replace(/_/g, ' ')}
                    </span>
                    <span className="h-2 overflow-hidden rounded-full bg-sidebar">
                      <span
                        className="block h-full origin-left animate-bar-grow rounded-full bg-accent"
                        style={{ width: `${Math.max(4, Math.round((ms / maxStageMs) * 100))}%` }}
                      />
                    </span>
                    <span className="text-right font-mono tabular-nums text-muted">{ms} ms</span>
                  </li>
                ))}
              </ol>
            </div>
          ) : null}
        </Panel>
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-2">
        <Panel
          title={`Changed files (${result.changed_files?.length ?? 0})`}
          subtitle="Files and diff hunks touched between base and target"
          bodyClassName="p-0"
        >
          {!result.changed_files || result.changed_files.length === 0 ? (
            <div className="p-5">
              <SectionEmpty>No changed files reported.</SectionEmpty>
            </div>
          ) : (
            <ul className="divide-y divide-line">
              {result.changed_files.map((file) => {
                const hunks = file.hunks ?? [];
                const isExpanded = Boolean(expandedDiffs[file.path]);
                return (
                  <li key={file.path} className="px-5 py-3.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <IconFile className="h-4 w-4 shrink-0 text-accent" />
                      <span className="min-w-0 flex-1 truncate font-mono text-xs font-medium text-ink">
                        {file.path}
                      </span>
                      <span className={`text-xs font-semibold ${changeTone[file.change_type] ?? 'text-muted'}`}>
                        {file.change_type}
                      </span>
                      {hunks.length > 0 ? (
                        <button
                          type="button"
                          onClick={() => toggleDiff(file.path)}
                          aria-expanded={isExpanded}
                          className="rounded-[10px] border border-line bg-raised px-2.5 py-1 text-xs font-medium text-ink transition-colors hover:border-accent hover:text-accent focus-visible:ring-2 focus-visible:ring-accent/40"
                        >
                          {isExpanded ? 'Hide diff' : `View diff (${hunks.length})`}
                        </button>
                      ) : null}
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2.5 pl-6 text-xs">
                      <span className="font-mono font-medium text-risk-low">+{file.insertions}</span>
                      <span className="font-mono font-medium text-risk-high">−{file.deletions}</span>
                      {file.language ? <span className="text-muted">{file.language}</span> : null}
                      {file.binary ? <Badge tone="warning">binary</Badge> : null}
                      {file.old_path ? (
                        <span className="truncate font-mono text-muted">from {file.old_path}</span>
                      ) : null}
                    </div>
                    {isExpanded && hunks.length > 0 ? (
                      <div className="mt-3 max-h-72 animate-rise overflow-auto rounded-[10px] border border-line bg-canvas font-mono text-xs leading-5">
                        {hunks.map((line, idx) => (
                          <div
                            key={`${idx}-${line.old_line ?? ''}-${line.new_line ?? ''}`}
                            className={`flex items-stretch border-b border-line/60 last:border-b-0 ${
                              line.kind === 'added'
                                ? 'bg-[#F0FDF4] text-[#14532D]'
                                : line.kind === 'deleted'
                                  ? 'bg-[#FEF2F2] text-[#7F1D1D]'
                                  : 'bg-surface text-ink/80'
                            }`}
                          >
                            <span className="w-10 shrink-0 select-none border-r border-line px-2 text-right text-muted tabular-nums">
                              {line.old_line ?? ''}
                            </span>
                            <span className="w-10 shrink-0 select-none border-r border-line px-2 text-right text-muted tabular-nums">
                              {line.new_line ?? ''}
                            </span>
                            <span className="w-6 shrink-0 select-none text-center font-semibold">
                              {line.kind === 'added' ? '+' : line.kind === 'deleted' ? '-' : ' '}
                            </span>
                            <pre className="min-w-0 flex-1 overflow-x-auto whitespace-pre px-2">
                              {line.content}
                            </pre>
                          </div>
                        ))}
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>

        <Panel
          title={`Impacted components (${result.impacted_components?.length ?? 0})`}
          subtitle="Downstream dependencies discovered in the repository graph"
          bodyClassName="p-0"
        >
          {!result.impacted_components || result.impacted_components.length === 0 ? (
            <div className="p-5">
              <SectionEmpty>No downstream impacted components found.</SectionEmpty>
            </div>
          ) : (
            <ul className="divide-y divide-line">
              {result.impacted_components.map((item) => (
                <li key={item.component_id} className="px-5 py-3.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate font-mono text-xs font-semibold text-accent">
                      {item.component_label}
                    </span>
                    <Badge tone="neutral">depth {item.depth}</Badge>
                    <Badge tone={item.confidence === 'confirmed' ? 'success' : 'neutral'}>
                      {item.confidence}
                    </Badge>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-ink/80">{item.reason}</p>
                  <p className="mt-0.5 truncate font-mono text-[11px] text-muted">{item.file_path}</p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel
        title={`Recommended tests (${result.test_recommendations?.length ?? 0})`}
        subtitle={
          anyExecuted
            ? 'Test recommendations with observed execution status'
            : 'Recommendations only — tests were not executed automatically'
        }
        bodyClassName="p-0"
      >
        {!result.test_recommendations || result.test_recommendations.length === 0 ? (
          <div className="p-5">
            <SectionEmpty>
              No matching test files identified. Run the repository&apos;s standard test suite.
            </SectionEmpty>
          </div>
        ) : (
          <ul className="divide-y divide-line">
            {result.test_recommendations.map((rec) => (
              <li key={rec.test_id} className="flex flex-col gap-2 px-5 py-3.5 sm:flex-row sm:items-start">
                <span className="mt-0.5 hidden sm:block">
                  <IconTest className="h-4 w-4 text-[#15803D]" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate font-mono text-xs font-medium text-ink">
                      {rec.path}
                    </span>
                    <Badge tone="accent">{rec.tier.replace(/_/g, ' ')}</Badge>
                    <Badge tone={rec.executed ? 'success' : 'neutral'}>
                      {rec.executed ? 'executed' : 'not executed'}
                    </Badge>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-muted">{rec.reason}</p>
                  {rec.execution_result ? (
                    <p className="mt-1 font-mono text-[11px] text-muted">{rec.execution_result}</p>
                  ) : null}
                </div>
                <span className="shrink-0 text-xs font-medium capitalize text-muted">
                  {rec.confidence}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      {(result.warnings && result.warnings.length > 0) ||
      (result.limitations && result.limitations.length > 0) ? (
        <Panel
          title="Warnings & limitations"
          subtitle="Constraints that apply to this result"
          bodyClassName="p-5"
        >
          <ul className="space-y-2">
            {result.warnings?.map((warning, idx) => (
              <li
                key={`${warning.code}-${idx}`}
                className="flex items-start gap-2 rounded-[10px] border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs leading-relaxed text-[#92400E]"
              >
                <IconAlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-risk-medium" />
                <span>
                  <span className="mr-1.5 font-mono font-semibold">{warning.code}</span>
                  {warning.message}
                </span>
              </li>
            ))}
            {result.limitations?.map((limitation, idx) => (
              <li key={idx} className="flex items-start gap-2 px-1 text-xs leading-relaxed text-muted">
                <span aria-hidden="true" className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-line-strong" />
                {limitation}
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}

      <Panel title="Provenance" subtitle="Audit metadata for this analysis run" bodyClassName="p-5">
        <div className="grid gap-4 text-xs sm:grid-cols-2">
          <div>
            <p className="font-medium text-muted">Analysis ID</p>
            <p className="mt-1 break-all font-mono text-ink">{result.analysis_id}</p>
          </div>
          <div>
            <p className="font-medium text-muted">Repository ID</p>
            <p className="mt-1 break-all font-mono text-ink">{result.repository_id}</p>
          </div>
          <div>
            <p className="font-medium text-muted">Prediction mode</p>
            <p className="mt-1 flex items-center gap-2 text-ink">
              <IconGitCommit className="h-3.5 w-3.5 text-muted" />
              {result.prediction_mode} · {pluralise(result.changed_files?.length ?? 0, 'file')}
            </p>
          </div>
          <div>
            <p className="font-medium text-muted">Result schema</p>
            <p className="mt-1 font-mono text-ink">{result.schema_version ?? 'analysis-1.0'}</p>
          </div>
        </div>
      </Panel>
    </div>
  );
}
