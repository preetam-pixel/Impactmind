export type AnalysisStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';
export type ComparisonKind = 'commits' | 'working_tree' | 'proposed_files';
export type Confidence = 'confirmed' | 'inferred' | 'unknown';
export type DatabaseStatus = 'ok' | 'unavailable';
export type PredictionMode = 'heuristic' | 'ml' | 'unavailable';
export type ChangeType = 'added' | 'modified' | 'deleted' | 'renamed';
export type ReportFormat = 'json' | 'csv';
export type RiskCategory = 'Low' | 'Medium' | 'High';

export interface RegisterRepositoryRequest {
  display_name: string;
  path: string;
}

export interface CloneRepositoryRequest {
  url: string;
  display_name?: string | null;
  depth?: number | null;
}

export interface RepositoryResponse {
  repository_id: string;
  display_name: string;
  root_path: string;
  default_branch: string | null;
}

export interface CommitRef {
  sha: string;
  short_sha: string;
  message_summary: string;
  authored_at: string;
  parents: string[];
}

export interface ProposedFileInput {
  path: string;
  content: string;
}

export interface RepositoryFileResponse {
  path: string;
  content: string;
}

export interface CreateAnalysisRequest {
  repository_id: string;
  base_ref?: string | null;
  target_ref?: string | null;
  proposed_files?: ProposedFileInput[] | null;
  allow_ml?: boolean;
}

export interface AnalysisCreatedResponse {
  analysis_id: string;
  repository_id: string;
  status: AnalysisStatus;
}

export interface AnalysisStatusResponse {
  analysis_id: string;
  repository_id: string;
  status: AnalysisStatus;
  prediction_mode: PredictionMode | null;
  risk_category: RiskCategory | null;
  changed_file_count: number;
  started_at: string;
  finished_at: string | null;
  error_detail: string | null;
}

export interface AnalysisSummary {
  analysis_id: string;
  repository_id: string;
  status: AnalysisStatus;
  risk_category: RiskCategory | null;
  prediction_mode: PredictionMode | null;
  changed_file_count: number;
  started_at: string;
}

export interface ChangedLine {
  old_line?: number | null;
  new_line?: number | null;
  kind: 'added' | 'deleted' | 'context';
  content: string;
}

export interface FileChange {
  path: string;
  old_path?: string | null;
  change_type: ChangeType | string;
  insertions: number;
  deletions: number;
  binary: boolean;
  language: string | null;
  hunks?: ChangedLine[];
}

export interface ImpactItem {
  component_id: string;
  component_label: string;
  file_path: string;
  kind: string;
  depth: number;
  confidence: Confidence;
  reason: string;
}

export interface RiskFactorContribution {
  factor: string;
  raw_value: number;
  normalised_value: number;
  weight: number;
  contribution: number;
  explanation: string;
}

export interface RiskResult {
  prediction_mode: PredictionMode;
  score: number;
  category: RiskCategory;
  threshold_config: string;
  contributions: RiskFactorContribution[];
  uncertain_factors?: string[];
  model_version?: string | null;
  feature_schema_version?: string | null;
  rationale: string;
}

export interface TestRecommendation {
  test_id: string;
  path: string;
  tier: string;
  reason: string;
  confidence: Confidence;
  executed: boolean;
  execution_result?: string | null;
}

export interface Warning {
  code: string;
  severity: string;
  message: string;
  component?: string | null;
}

export interface GraphNode {
  node_id: string;
  kind: string;
  label: string;
  file_path: string;
  attributes?: Record<string, unknown>;
}

export interface GraphEdge {
  source: string;
  target: string;
  relation: string;
  confidence: Confidence;
  provenance: string;
  weight?: number;
}

export interface GraphSnapshot {
  nodes: GraphNode[];
  edges: GraphEdge[];
  cycles: string[][];
}

export interface AnalysisResult {
  analysis_id: string;
  repository_id: string;
  schema_version: string;
  execution_status: AnalysisStatus;
  comparison_kind: ComparisonKind;
  prediction_mode: PredictionMode;
  model_version: string | null;
  started_at: string;
  finished_at: string | null;
  base_commit: CommitRef | null;
  target_commit: CommitRef | null;
  changed_files: FileChange[];
  impacted_components: ImpactItem[];
  risk: RiskResult;
  heuristic_risk?: RiskResult | null;
  ml_risk?: RiskResult | null;
  test_recommendations: TestRecommendation[];
  warnings: Warning[];
  limitations: string[];
  changed_symbols?: unknown[];
  graph_snapshot?: GraphSnapshot | null;
  stage_timings_ms?: Record<string, number>;
}

export interface AIExplanation {
  analysis_id: string;
  summary: string;
  risk_reasoning: string;
  impact_reasoning: string;
  test_guidance: string;
  model: string;
  generated_at: string;
}

export interface AIChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface AIChatRequest {
  messages: AIChatMessage[];
}

export interface AIChatResponse {
  analysis_id: string;
  reply: string;
  model: string;
  generated_at: string;
}

export interface AIChatHistory {
  analysis_id: string;
  messages: AIChatMessage[];
  model: string | null;
  updated_at: string | null;
}

export interface HealthResponse {
  status: 'ok' | 'degraded';
  version: string;
  database: DatabaseStatus;
  environment: string;
  checked_at: string;
}

export interface InfoResponse {
  name: string;
  version: string;
  analysis_schema_version: string;
  feature_schema_version: string;
  ai_configured?: boolean;
}

export interface MLModelMetrics {
  accuracy: number;
  precision: number;
  recall: number;
  f1: number;
  roc_auc: number | null;
  positive_rate: number;
  train_samples: number;
  test_samples: number;
}

export interface MLModelMetadata {
  model_version: string;
  algorithm: 'logistic' | 'random_forest';
  trained_at: string;
  repository_id: string;
  repository_name: string;
  repository_ids?: string[];
  repository_names?: string[];
  repository_urls?: string[];
  feature_names: string[];
  metrics: MLModelMetrics;
  label_strategy: string;
  commit_count_scanned: number;
}

export interface MLTrainRequest {
  repository_id?: string;
  repository_ids?: string[];
  repository_urls?: string[];
  max_commits?: number;
  lookahead_commits?: number;
  algorithm?: 'auto' | 'logistic' | 'random_forest';
}

export type MLTrainingStage =
  | 'idle'
  | 'cloning'
  | 'mining'
  | 'evaluating'
  | 'saving'
  | 'succeeded'
  | 'failed';

export interface MLTrainingProgress {
  active: boolean;
  stage: MLTrainingStage;
  progress_percent: number;
  message: string;
  current_source: string | null;
  completed_sources: number;
  total_sources: number;
  current_commit: number;
  total_commits: number;
  updated_at: string;
}

export interface MLModelStatusResponse {
  available: boolean;
  model: MLModelMetadata | null;
}
