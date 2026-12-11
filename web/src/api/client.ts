import type {
  AIChatHistory,
  AIChatRequest,
  AIChatResponse,
  AIExplanation,
  AnalysisCreatedResponse,
  AnalysisResult,
  AnalysisStatusResponse,
  AnalysisSummary,
  CloneRepositoryRequest,
  CommitRef,
  CreateAnalysisRequest,
  HealthResponse,
  InfoResponse,
  MLModelMetadata,
  MLModelStatusResponse,
  MLTrainingProgress,
  MLTrainRequest,
  RegisterRepositoryRequest,
  ReportFormat,
  RepositoryFileResponse,
  RepositoryResponse,
} from '../types/api';

export const apiBaseUrl =
  import.meta.env.VITE_API_BASE_URL ??
  (import.meta.env.PROD && typeof window !== 'undefined' && window.location.origin.startsWith('http')
    ? `${window.location.origin}/api/v1`
    : 'http://localhost:8000/api/v1');

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly problem: Record<string, unknown>;

  constructor(status: number, problem: Record<string, unknown>) {
    const detail = typeof problem['detail'] === 'string' ? problem['detail'] : undefined;
    const code = typeof problem['code'] === 'string' ? problem['code'] : null;
    super(detail ?? `Request failed with HTTP ${status}`);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.problem = problem;
  }
}

function url(path: string): string {
  return `${apiBaseUrl}${path}`;
}

async function readProblem(response: Response): Promise<Record<string, unknown>> {
  try {
    const payload: unknown = await response.json();
    return payload && typeof payload === 'object' ? (payload as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
  };
  const response = await fetch(url(path), {
    ...init,
    headers: {
      ...headers,
      ...init?.headers,
    },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await readProblem(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { method: 'GET', signal });
}

function post<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: 'POST',
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal,
  });
}

function del<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { method: 'DELETE', signal });
}

export const apiClient = {
  getHealth: (signal?: AbortSignal): Promise<HealthResponse> =>
    get<HealthResponse>('/health/ready', signal),

  getInfo: (signal?: AbortSignal): Promise<InfoResponse> => get<InfoResponse>('/info', signal),

  listRepositories: (signal?: AbortSignal): Promise<RepositoryResponse[]> =>
    get<RepositoryResponse[]>('/repositories', signal),

  registerRepository: (
    body: RegisterRepositoryRequest,
    signal?: AbortSignal,
  ): Promise<RepositoryResponse> => post<RepositoryResponse>('/repositories', body, signal),

  cloneRepository: (
    body: CloneRepositoryRequest,
    signal?: AbortSignal,
  ): Promise<RepositoryResponse> => post<RepositoryResponse>('/repositories/clone', body, signal),

  pullRepository: (repositoryId: string, signal?: AbortSignal): Promise<RepositoryResponse> =>
    post<RepositoryResponse>(`/repositories/${encodeURIComponent(repositoryId)}/pull`, undefined, signal),

  getRepositoryHistory: (repositoryId: string, signal?: AbortSignal): Promise<CommitRef[]> =>
    get<CommitRef[]>(`/repositories/${encodeURIComponent(repositoryId)}/history`, signal),

  listRepositoryFiles: (repositoryId: string, signal?: AbortSignal): Promise<string[]> =>
    get<string[]>(`/repositories/${encodeURIComponent(repositoryId)}/files`, signal),

  readRepositoryFile: (
    repositoryId: string,
    filePath: string,
    signal?: AbortSignal,
  ): Promise<RepositoryFileResponse> =>
    get<RepositoryFileResponse>(
      `/repositories/${encodeURIComponent(repositoryId)}/file?path=${encodeURIComponent(filePath)}`,
      signal,
    ),

  deleteRepository: (repositoryId: string, signal?: AbortSignal): Promise<void> =>
    del<void>(`/repositories/${encodeURIComponent(repositoryId)}`, signal),

  createAnalysis: (
    body: CreateAnalysisRequest,
    signal?: AbortSignal,
  ): Promise<AnalysisCreatedResponse> => post<AnalysisCreatedResponse>('/analyses', body, signal),

  listAnalyses: (signal?: AbortSignal): Promise<AnalysisSummary[]> =>
    get<AnalysisSummary[]>('/analyses', signal),

  getAnalysisStatus: (analysisId: string, signal?: AbortSignal): Promise<AnalysisStatusResponse> =>
    get<AnalysisStatusResponse>(`/analyses/${encodeURIComponent(analysisId)}`, signal),

  getAnalysisResult: (analysisId: string, signal?: AbortSignal): Promise<AnalysisResult> =>
    get<AnalysisResult>(`/analyses/${encodeURIComponent(analysisId)}/result`, signal),

  deleteAnalysis: (analysisId: string, signal?: AbortSignal): Promise<void> =>
    del<void>(`/analyses/${encodeURIComponent(analysisId)}`, signal),

  getAiExplanation: (
    analysisId: string,
    signal?: AbortSignal,
  ): Promise<AIExplanation | null> =>
    get<AIExplanation | null>(`/analyses/${encodeURIComponent(analysisId)}/explanation`, signal),

  generateAiExplanation: (
    analysisId: string,
    signal?: AbortSignal,
  ): Promise<AIExplanation> =>
    post<AIExplanation>(`/analyses/${encodeURIComponent(analysisId)}/explanation`, undefined, signal),

  getAiChatHistory: (analysisId: string, signal?: AbortSignal): Promise<AIChatHistory> =>
    get<AIChatHistory>(`/analyses/${encodeURIComponent(analysisId)}/chat`, signal),

  chatAboutAnalysis: (
    analysisId: string,
    body: AIChatRequest,
    signal?: AbortSignal,
  ): Promise<AIChatResponse> =>
    post<AIChatResponse>(`/analyses/${encodeURIComponent(analysisId)}/chat`, body, signal),

  clearAiChatHistory: (analysisId: string, signal?: AbortSignal): Promise<void> =>
    del<void>(`/analyses/${encodeURIComponent(analysisId)}/chat`, signal),

  getMlStatus: (signal?: AbortSignal): Promise<MLModelStatusResponse> =>
    get<MLModelStatusResponse>('/ml/status', signal),

  getMlProgress: (signal?: AbortSignal): Promise<MLTrainingProgress> =>
    get<MLTrainingProgress>('/ml/progress', signal),

  trainMlModel: (body: MLTrainRequest, signal?: AbortSignal): Promise<MLModelMetadata> =>
    post<MLModelMetadata>('/ml/train', body, signal),

  reportUrl: (analysisId: string, format: ReportFormat): string =>
    url(`/analyses/${encodeURIComponent(analysisId)}/report?format=${format}`),
};
