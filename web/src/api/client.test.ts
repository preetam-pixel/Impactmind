import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiBaseUrl, apiClient, ApiError } from './client';
import { ANALYSIS_ID, REPOSITORY_ID, repository } from '../test/fixtures';

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('typed API client', () => {
  const fetchMock = vi.fn<typeof globalThis.fetch>();

  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('builds every request from the configured API base URL', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([repository]));

    await expect(apiClient.listRepositories()).resolves.toEqual([repository]);

    expect(fetchMock).toHaveBeenCalledWith(
      `${apiBaseUrl}/repositories`,
      expect.objectContaining({
        method: 'GET',
        headers: expect.objectContaining({ Accept: 'application/json' }),
      }),
    );
    expect(apiBaseUrl).toMatch(/\/api\/v1$/);
  });

  it('posts typed JSON bodies and URL-encodes path parameters', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(repository, 201))
      .mockResolvedValueOnce(jsonResponse([]));

    await apiClient.registerRepository({ display_name: 'Sample', path: 'D:/projects/sample' });
    await apiClient.getRepositoryHistory(REPOSITORY_ID);

    const [registerUrl, registerInit] = fetchMock.mock.calls[0];
    expect(registerUrl).toBe(`${apiBaseUrl}/repositories`);
    expect(registerInit?.method).toBe('POST');
    expect(JSON.parse(String(registerInit?.body))).toEqual({
      display_name: 'Sample',
      path: 'D:/projects/sample',
    });
    expect(fetchMock.mock.calls[1][0]).toBe(
      `${apiBaseUrl}/repositories/${REPOSITORY_ID}/history`,
    );
  });

  it('maps a structured backend problem into ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ detail: 'Repository not registered', code: 'REPOSITORY_NOT_FOUND' }, 404),
    );

    const failure = apiClient.getAnalysisStatus(ANALYSIS_ID).catch((error: unknown) => error);
    const error = await failure;
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      name: 'ApiError',
      status: 404,
      message: 'Repository not registered',
    });
  });

  it('exposes deterministic report links for JSON and CSV formats', () => {
    expect(apiClient.reportUrl(ANALYSIS_ID, 'json')).toBe(
      `${apiBaseUrl}/analyses/${ANALYSIS_ID}/report?format=json`,
    );
    expect(apiClient.reportUrl(ANALYSIS_ID, 'csv')).toMatch(/format=csv$/);
  });

  it('calls AI explanation and chat endpoints for an analysis', async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse({
          analysis_id: ANALYSIS_ID,
          summary: 'Summary',
          risk_reasoning: 'Risk',
          impact_reasoning: 'Impact',
          test_guidance: 'Tests',
          model: 'gpt-4o-mini',
          generated_at: '2026-01-01T00:00:00Z',
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          analysis_id: ANALYSIS_ID,
          reply: 'Run test_core.py',
          model: 'gpt-4o-mini',
          generated_at: '2026-01-01T00:00:00Z',
        }),
      );

    const explained = await apiClient.generateAiExplanation(ANALYSIS_ID);
    expect(explained.summary).toBe('Summary');
    expect(fetchMock.mock.calls[0][0]).toBe(
      `${apiBaseUrl}/analyses/${ANALYSIS_ID}/explanation`,
    );

    const chatted = await apiClient.chatAboutAnalysis(ANALYSIS_ID, {
      messages: [{ role: 'user', content: 'What tests?' }],
    });
    expect(chatted.reply).toBe('Run test_core.py');
    expect(fetchMock.mock.calls[1][0]).toBe(`${apiBaseUrl}/analyses/${ANALYSIS_ID}/chat`);
  });

  it('clones public Git URLs and pulls updates without login', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(repository, 201))
      .mockResolvedValueOnce(jsonResponse(repository, 200));

    await apiClient.cloneRepository({ url: 'https://github.com/encode/httpx.git', depth: 50 });
    await apiClient.pullRepository(REPOSITORY_ID);

    expect(fetchMock.mock.calls[0][0]).toBe(`${apiBaseUrl}/repositories/clone`);
    expect(fetchMock.mock.calls[1][0]).toBe(`${apiBaseUrl}/repositories/${REPOSITORY_ID}/pull`);
  });

  it('fetches ML model status and triggers ML training', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ available: false, model: null }))
      .mockResolvedValueOnce(
        jsonResponse({
          model_version: 'abc123def456',
          algorithm: 'random_forest',
          trained_at: '2026-01-01T00:00:00Z',
          repository_id: REPOSITORY_ID,
          repository_name: 'Sample',
          feature_names: ['changed_files'],
          metrics: {
            accuracy: 0.85,
            precision: 0.8,
            recall: 0.75,
            f1: 0.77,
            roc_auc: 0.88,
            positive_rate: 0.3,
            train_samples: 20,
            test_samples: 7,
          },
          label_strategy: 'szz_lookahead_5_fix_commits',
          commit_count_scanned: 30,
        }),
      );

    await expect(apiClient.getMlStatus()).resolves.toEqual({ available: false, model: null });
    const trained = await apiClient.trainMlModel({ repository_id: REPOSITORY_ID, algorithm: 'auto' });
    expect(trained.algorithm).toBe('random_forest');
    expect(fetchMock.mock.calls[0][0]).toBe(`${apiBaseUrl}/ml/status`);
    expect(fetchMock.mock.calls[1][0]).toBe(`${apiBaseUrl}/ml/train`);
  });

  it('supports delete and persisted AI history endpoints', async () => {
    fetchMock
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(jsonResponse(null, 200))
      .mockResolvedValueOnce(
        jsonResponse({
          analysis_id: ANALYSIS_ID,
          messages: [{ role: 'user', content: 'Hi' }],
          model: 'gemini-3.5-flash-lite',
          updated_at: '2026-01-01T00:00:00Z',
        }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    await expect(apiClient.deleteRepository(REPOSITORY_ID)).resolves.toBeUndefined();
    await expect(apiClient.deleteAnalysis(ANALYSIS_ID)).resolves.toBeUndefined();
    await expect(apiClient.getAiExplanation(ANALYSIS_ID)).resolves.toBeNull();
    await expect(apiClient.getAiChatHistory(ANALYSIS_ID)).resolves.toMatchObject({
      model: 'gemini-3.5-flash-lite',
    });
    await expect(apiClient.clearAiChatHistory(ANALYSIS_ID)).resolves.toBeUndefined();

    expect(fetchMock.mock.calls[0][1]?.method).toBe('DELETE');
    expect(fetchMock.mock.calls[1][1]?.method).toBe('DELETE');
    expect(fetchMock.mock.calls[4][1]?.method).toBe('DELETE');
  });
});
