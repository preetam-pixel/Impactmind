/** Typed API response fixtures for frontend tests. */
import type {
  AnalysisCreatedResponse,
  AnalysisResult,
  AnalysisStatusResponse,
  AnalysisSummary,
  CommitRef,
  RepositoryResponse,
} from '../types/api';

export const REPOSITORY_ID = '11111111-1111-4111-8111-111111111111';
export const ANALYSIS_ID = '22222222-2222-4222-8222-222222222222';
export const BASE_SHA = 'aaaaaaa';
export const TARGET_SHA = 'bbbbbbb';

export const repository: RepositoryResponse = {
  repository_id: REPOSITORY_ID,
  display_name: 'Sample',
  root_path: 'D:/projects/sample',
  default_branch: 'main',
};

export const commit: CommitRef = {
  sha: TARGET_SHA,
  short_sha: TARGET_SHA,
  message_summary: 'change core',
  authored_at: '2026-01-01T00:00:00Z',
  parents: [BASE_SHA],
};

export const created: AnalysisCreatedResponse = {
  analysis_id: ANALYSIS_ID,
  repository_id: REPOSITORY_ID,
  status: 'queued',
};

export function statusResponse(
  status: AnalysisStatusResponse['status'],
  overrides: Partial<AnalysisStatusResponse> = {},
): AnalysisStatusResponse {
  return {
    analysis_id: ANALYSIS_ID,
    repository_id: REPOSITORY_ID,
    status,
    started_at: '2026-01-01T00:00:00Z',
    changed_file_count: 1,
    prediction_mode: 'heuristic',
    risk_category: 'Medium',
    finished_at: status === 'succeeded' ? '2026-01-01T00:00:01Z' : null,
    error_detail: status === 'failed' ? 'boom' : null,
    ...overrides,
  };
}

export const summary: AnalysisSummary = {
  analysis_id: ANALYSIS_ID,
  repository_id: REPOSITORY_ID,
  status: 'succeeded',
  started_at: '2026-01-01T00:00:00Z',
  changed_file_count: 1,
  prediction_mode: 'heuristic',
  risk_category: 'Medium',
};

export const analysisResult: AnalysisResult = {
  analysis_id: ANALYSIS_ID,
  repository_id: REPOSITORY_ID,
  schema_version: 'analysis-1.0',
  execution_status: 'succeeded',
  comparison_kind: 'commits',
  prediction_mode: 'heuristic',
  model_version: null,
  started_at: '2026-01-01T00:00:00Z',
  finished_at: '2026-01-01T00:00:01Z',
  base_commit: { ...commit, sha: BASE_SHA, short_sha: BASE_SHA, message_summary: 'base' },
  target_commit: commit,
  changed_files: [
    {
      path: 'pkg/core.py',
      change_type: 'modified',
      insertions: 2,
      deletions: 1,
      binary: false,
      language: 'python',
      hunks: [
        { old_line: 1, new_line: 1, kind: 'context', content: 'def calculate(value):' },
        { old_line: 2, new_line: null, kind: 'deleted', content: '    return value + 1' },
        { old_line: null, new_line: 2, kind: 'added', content: '    return value + 2' },
      ],
    },
  ],
  impacted_components: [
    {
      component_id: 'pkg/consumer.py:run',
      component_label: 'run',
      file_path: 'pkg/consumer.py',
      kind: 'function',
      depth: 1,
      confidence: 'confirmed',
      reason: 'depends on changed symbol',
    },
  ],
  risk: {
    prediction_mode: 'heuristic',
    score: 0.5,
    category: 'Medium',
    threshold_config: 'default-v1',
    contributions: [
      {
        factor: 'diff_size',
        raw_value: 3,
        normalised_value: 0.5,
        weight: 0.2,
        contribution: 0.1,
        explanation: 'small change',
      },
    ],
    rationale: 'heuristic score from real diff',
  },
  test_recommendations: [
    {
      test_id: 'test:pkg/core.py',
      path: 'tests/test_core.py',
      tier: 'direct',
      reason: 'observed import',
      confidence: 'confirmed',
      executed: false,
    },
  ],
  warnings: [],
  limitations: ['historical data unavailable'],
  graph_snapshot: {
    nodes: [
      {
        node_id: 'pkg/core.py:calculate',
        kind: 'function',
        label: 'calculate',
        file_path: 'pkg/core.py',
      },
      {
        node_id: 'pkg/consumer.py:run',
        kind: 'function',
        label: 'run',
        file_path: 'pkg/consumer.py',
      },
    ],
    edges: [
      {
        source: 'pkg/consumer.py:run',
        target: 'pkg/core.py:calculate',
        relation: 'calls',
        confidence: 'confirmed',
        provenance: 'python-ast',
      },
    ],
    cycles: [],
  },
};
