import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../api/client';
import {
  ANALYSIS_ID,
  analysisResult,
  commit,
  created,
  repository,
  statusResponse,
  summary,
} from '../test/fixtures';
import { App } from '../App';

vi.mock('../api/client', () => ({
  apiBaseUrl: 'http://localhost:8000/api/v1',
  apiClient: {
    getHealth: vi.fn(),
    getInfo: vi.fn(),
    listRepositories: vi.fn(),
    registerRepository: vi.fn(),
    cloneRepository: vi.fn(),
    pullRepository: vi.fn(),
    getRepositoryHistory: vi.fn(),
    listRepositoryFiles: vi.fn(),
    readRepositoryFile: vi.fn(),
    deleteRepository: vi.fn(),
    createAnalysis: vi.fn(),
    listAnalyses: vi.fn(),
    getAnalysisStatus: vi.fn(),
    getAnalysisResult: vi.fn(),
    deleteAnalysis: vi.fn(),
    getAiExplanation: vi.fn(),
    generateAiExplanation: vi.fn(),
    getAiChatHistory: vi.fn(),
    chatAboutAnalysis: vi.fn(),
    clearAiChatHistory: vi.fn(),
    getMlStatus: vi.fn(),
    getMlProgress: vi.fn(),
    trainMlModel: vi.fn(),
    reportUrl: vi.fn((id: string, format: string) => `http://localhost:8000/api/v1/analyses/${id}/report?format=${format}`),
  },
}));

const api = vi.mocked(apiClient);

function successfulBackend() {
  api.getHealth.mockResolvedValue({
    status: 'ok',
    version: '0.1.0',
    database: 'ok',
    environment: 'test',
    checked_at: '2026-01-01T00:00:00Z',
  });
  api.getInfo.mockResolvedValue({
    name: 'IMPACTMIND',
    version: '0.1.0',
    analysis_schema_version: 'analysis-1.0',
    feature_schema_version: 'features-1.0',
  });
  api.listRepositories.mockResolvedValue([repository]);
  api.getRepositoryHistory.mockResolvedValue([commit]);
  api.listRepositoryFiles.mockResolvedValue(['src/app.py']);
  api.readRepositoryFile.mockResolvedValue({ path: 'src/app.py', content: 'def run():\n    return 1\n' });
  api.createAnalysis.mockResolvedValue(created);
  api.listAnalyses.mockResolvedValue([summary]);
  api.getAnalysisStatus.mockResolvedValue(statusResponse('succeeded'));
  api.getAnalysisResult.mockResolvedValue(analysisResult);
  api.getAiExplanation.mockResolvedValue(null);
  api.getAiChatHistory.mockResolvedValue({
    analysis_id: ANALYSIS_ID,
    messages: [],
    model: null,
    updated_at: null,
  });
  api.clearAiChatHistory.mockResolvedValue(undefined);
  api.deleteRepository.mockResolvedValue(undefined);
  api.deleteAnalysis.mockResolvedValue(undefined);
  api.getMlStatus.mockResolvedValue({ available: false, model: null });
  api.getMlProgress.mockResolvedValue({
    active: false,
    stage: 'idle',
    progress_percent: 0,
    message: 'Ready to train',
    current_source: null,
    completed_sources: 0,
    total_sources: 0,
    current_commit: 0,
    total_commits: 0,
    updated_at: '2026-01-01T00:00:00Z',
  });
}

function renderApp(route = '/') {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <App />
    </MemoryRouter>,
  );
}

describe('dashboard API integration flows', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    successfulBackend();
  });

  it('registers a repository from the form using the typed client', async () => {
    api.listRepositories.mockResolvedValueOnce([]).mockResolvedValueOnce([repository]);
    api.registerRepository.mockResolvedValue(repository);
    renderApp('/repositories');

    await screen.findByText('Registered repositories');
    await userEvent.type(screen.getByLabelText('Display name'), 'Sample');
    await userEvent.type(screen.getByLabelText('Repository path'), 'D:/projects/sample');
    await userEvent.click(screen.getByRole('button', { name: 'Register repository' }));

    await waitFor(() =>
      expect(api.registerRepository).toHaveBeenCalledWith({
        display_name: 'Sample',
        path: 'D:/projects/sample',
      }),
    );
    expect(await screen.findByText('Compare commits')).toBeInTheDocument();
    expect(api.listRepositories).toHaveBeenCalledTimes(2);
  });

  it('shows an error when registration fails', async () => {
    api.listRepositories.mockResolvedValue([]);
    api.registerRepository.mockRejectedValue(new Error('PATH_NOT_ALLOWED'));
    renderApp('/repositories');

    await userEvent.type(screen.getByLabelText('Display name'), 'Sample');
    await userEvent.type(screen.getByLabelText('Repository path'), 'D:/forbidden');
    await userEvent.click(screen.getByRole('button', { name: 'Register repository' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('PATH_NOT_ALLOWED');
    expect(api.listRepositories).toHaveBeenCalledTimes(1);
  });

  it('compares commits and renders the unified analysis result page', async () => {
    renderApp('/compare');

    await screen.findByRole('button', { name: 'Run analysis' });
    await waitFor(() =>
      expect(api.getRepositoryHistory).toHaveBeenCalledWith(repository.repository_id, expect.anything()),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Commit range' }));
    await userEvent.click(screen.getByRole('button', { name: 'Run analysis' }));

    await waitFor(() =>
      expect(api.createAnalysis).toHaveBeenCalledWith({
        repository_id: repository.repository_id,
        base_ref: commit.sha,
        target_ref: commit.sha,
        allow_ml: true,
      }),
    );
    expect(await screen.findByText('Changed files (1)')).toBeInTheDocument();
    expect(screen.getByText('Impacted components (1)')).toBeInTheDocument();
    expect(screen.getByText('Recommended tests (1)')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Export JSON' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Export CSV' })).toBeInTheDocument();
    expect(api.getAnalysisResult).toHaveBeenCalledWith(ANALYSIS_ID, expect.anything());
  });

  it('polls status while an analysis is queued before loading its result', async () => {
    api.getAnalysisStatus
      .mockResolvedValueOnce(statusResponse('queued'))
      .mockResolvedValueOnce(statusResponse('running'))
      .mockResolvedValue(statusResponse('succeeded'));
    renderApp(`/analysis/${ANALYSIS_ID}`);

    expect(await screen.findByText('Impacted components (1)', {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getAllByText('run').length).toBeGreaterThan(0);
    await waitFor(() => expect(api.getAnalysisStatus).toHaveBeenCalledTimes(3), { timeout: 5000 });
    expect(api.getAnalysisResult).toHaveBeenCalledWith(ANALYSIS_ID, expect.anything());
  });

  it('surfaces failed analysis status as an error', async () => {
    api.getAnalysisStatus.mockResolvedValue(statusResponse('failed'));
    renderApp(`/analysis/${ANALYSIS_ID}`);

    expect(await screen.findByRole('alert')).toHaveTextContent('boom');
    expect(api.getAnalysisResult).not.toHaveBeenCalled();
  });

  it('generates AI explanation and supports follow-up chat on an analysis', async () => {
    api.generateAiExplanation.mockResolvedValue({
      analysis_id: ANALYSIS_ID,
      summary: 'Modified calculate() in core.py.',
      risk_reasoning: 'Medium risk due to downstream consumer.',
      impact_reasoning: 'Affects pkg/consumer.py:run.',
      test_guidance: 'Run tests/test_core.py first.',
      model: 'gpt-4o-mini',
      generated_at: '2026-01-01T00:00:00Z',
    });
    api.chatAboutAnalysis.mockResolvedValue({
      analysis_id: ANALYSIS_ID,
      reply: 'Run tests/test_core.py to cover calculate().',
      model: 'gpt-4o-mini',
      generated_at: '2026-01-01T00:00:01Z',
    });

    renderApp(`/analysis/${ANALYSIS_ID}`);

    await userEvent.click(await screen.findByRole('button', { name: 'Generate AI explanation' }));
    expect(await screen.findByText('Modified calculate() in core.py.')).toBeInTheDocument();

    await userEvent.type(
      screen.getByLabelText('Ask AI about this analysis'),
      'Which test should I run?',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(
      await screen.findByText('Run tests/test_core.py to cover calculate().'),
    ).toBeInTheDocument();
    expect(api.chatAboutAnalysis).toHaveBeenCalledWith(
      ANALYSIS_ID,
      { messages: [{ role: 'user', content: 'Which test should I run?' }] },
      expect.any(AbortSignal),
    );
  });

  it('renders the interactive dependency graph and inspects a clicked node', async () => {
    renderApp(`/analysis/${ANALYSIS_ID}`);

    expect(await screen.findByText('Dependency graph (2 nodes · 1 edges)')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Dependency graph visualization' })).toBeInTheDocument();

    await userEvent.click(screen.getByText('calculate'));
    expect(await screen.findByText('Dependents (1)')).toBeInTheDocument();
    expect(screen.getByText('Dependencies (0)')).toBeInTheDocument();
  });

  it('clones a public Git URL without login and pulls repository updates', async () => {
    api.listRepositories.mockResolvedValueOnce([]).mockResolvedValueOnce([repository]);
    api.cloneRepository.mockResolvedValue(repository);
    api.pullRepository.mockResolvedValue(repository);

    renderApp('/repositories');
    await screen.findByText('No repositories connected');

    await userEvent.click(screen.getByRole('button', { name: 'Git URL (no login)' }));
    await userEvent.type(
      screen.getByLabelText('Public Git URL'),
      'https://github.com/encode/httpx.git',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Clone & connect' }));

    await waitFor(() =>
      expect(api.cloneRepository).toHaveBeenCalledWith({
        url: 'https://github.com/encode/httpx.git',
        display_name: null,
        depth: 50,
      }),
    );

    await userEvent.click(await screen.findByRole('button', { name: 'Pull latest for Sample' }));
    await waitFor(() => expect(api.pullRepository).toHaveBeenCalledWith(repository.repository_id));
  });

  it('trains an ML risk model from the overview panel', async () => {
    api.getHealth.mockResolvedValue({
      status: 'ok',
      version: '0.1.0',
      database: 'ok',
      environment: 'test',
      checked_at: '2026-01-01T00:00:00Z',
    });
    api.getInfo.mockResolvedValue({
      name: 'IMPACTMIND',
      version: '0.1.0',
      analysis_schema_version: 'analysis-1.0',
      feature_schema_version: 'features-1.0',
    });
    api.trainMlModel.mockResolvedValue({
      model_version: 'abc123def456',
      algorithm: 'logistic',
      trained_at: '2026-01-01T00:00:00Z',
      repository_id: repository.repository_id,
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
    });

    renderApp('/');
    await userEvent.click(await screen.findByRole('button', { name: 'Project repos' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Train ML model' }));

    await waitFor(() =>
      expect(api.trainMlModel).toHaveBeenCalledWith({
        repository_id: repository.repository_id,
        algorithm: 'auto',
      }),
    );
    expect(await screen.findByText('logistic · vabc123def456')).toBeInTheDocument();
  });

  it('restores persisted AI explanation/chat and deletes repository or analysis after confirmation', async () => {
    api.getAiExplanation.mockResolvedValue({
      analysis_id: ANALYSIS_ID,
      summary: 'Saved summary from SQLite.',
      risk_reasoning: 'Saved risk reasoning.',
      impact_reasoning: 'Saved impact reasoning.',
      test_guidance: 'Saved test guidance.',
      model: 'gemini-3.5-flash-lite',
      generated_at: '2026-01-01T00:00:00Z',
    });
    api.getAiChatHistory.mockResolvedValue({
      analysis_id: ANALYSIS_ID,
      messages: [
        { role: 'user', content: 'Saved question?' },
        { role: 'assistant', content: 'Saved answer.' },
      ],
      model: 'gemini-3.5-flash-lite',
      updated_at: '2026-01-01T00:00:01Z',
    });

    const view = renderApp(`/analysis/${ANALYSIS_ID}`);
    expect(await screen.findByText('Saved summary from SQLite.')).toBeInTheDocument();
    expect(screen.getByText('Saved answer.')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Clear chat' }));
    await waitFor(() => expect(api.clearAiChatHistory).toHaveBeenCalledWith(ANALYSIS_ID));
    view.unmount();

    // Delete repository flow
    api.listRepositories.mockResolvedValueOnce([repository]).mockResolvedValueOnce([]);
    const repoView = renderApp('/repositories');
    await userEvent.click(
      await screen.findByRole('button', { name: 'Delete repository Sample' }),
    );
    await userEvent.click(await screen.findByRole('button', { name: 'Remove repository' }));
    await waitFor(() => expect(api.deleteRepository).toHaveBeenCalledWith(repository.repository_id));
    repoView.unmount();

    // Delete analysis flow
    api.listAnalyses.mockResolvedValueOnce([summary]).mockResolvedValueOnce([]);
    renderApp('/history');
    const deleteButtons = await screen.findAllByRole('button', {
      name: `Delete analysis ${ANALYSIS_ID.slice(0, 8)}`,
    });
    await userEvent.click(deleteButtons[0]);
    await userEvent.click(await screen.findByRole('button', { name: 'Delete analysis' }));
    await waitFor(() => expect(api.deleteAnalysis).toHaveBeenCalledWith(ANALYSIS_ID));
  });

  it('displays heuristic vs ML comparison side-by-side and supports multi-repo ML training', async () => {
    api.getAnalysisResult.mockResolvedValue({
      ...analysisResult,
      prediction_mode: 'ml',
      model_version: 'ml-v99',
      risk: {
        ...analysisResult.risk,
        prediction_mode: 'ml',
        score: 0.72,
        category: 'High',
        model_version: 'ml-v99',
      },
      heuristic_risk: {
        ...analysisResult.risk,
        prediction_mode: 'heuristic',
        score: 0.41,
        category: 'Medium',
      },
      ml_risk: {
        ...analysisResult.risk,
        prediction_mode: 'ml',
        score: 0.72,
        category: 'High',
        model_version: 'ml-v99',
      },
      stage_timings_ms: { diff: 12, parse: 45, graph: 28 },
    });
    const resView = renderApp(`/analysis/${ANALYSIS_ID}`);
    expect(await screen.findByText('Deterministic heuristic')).toBeInTheDocument();
    expect(screen.getByText('0.410')).toBeInTheDocument();
    expect(screen.getByText('72.0%')).toBeInTheDocument();
    expect(screen.getByText(/Differs · Δ \+0\.31/)).toBeInTheDocument();
    expect(screen.getByText('Pipeline execution timeline')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'View diff (3)' }));
    expect(screen.getByText('return value + 2')).toBeInTheDocument();
    resView.unmount();

    const secondRepo = {
      ...repository,
      repository_id: '22222222-2222-4222-8222-222222222222',
      display_name: 'Second Repo',
    };
    api.listRepositories.mockResolvedValue([repository, secondRepo]);
    api.getHealth.mockResolvedValue({
      status: 'ok',
      version: '0.1.0',
      database: 'ok',
      environment: 'test',
      checked_at: '2026-01-01T00:00:00Z',
    });
    api.getInfo.mockResolvedValue({
      name: 'IMPACTMIND',
      version: '0.1.0',
      analysis_schema_version: 'analysis-1.0',
      feature_schema_version: 'features-1.0',
    });
    api.trainMlModel.mockResolvedValue({
      model_version: 'multi123456',
      algorithm: 'random_forest',
      trained_at: '2026-01-01T00:00:00Z',
      repository_id: repository.repository_id,
      repository_name: 'Sample + Second Repo',
      repository_ids: [repository.repository_id, secondRepo.repository_id],
      repository_names: ['Sample', 'Second Repo'],
      feature_names: ['changed_files'],
      metrics: {
        accuracy: 0.88,
        precision: 0.85,
        recall: 0.8,
        f1: 0.82,
        roc_auc: 0.9,
        positive_rate: 0.3,
        train_samples: 30,
        test_samples: 10,
      },
      label_strategy: 'szz_lookahead_5_fix_commits',
      commit_count_scanned: 45,
    });

    renderApp('/');
    await userEvent.click(await screen.findByRole('button', { name: 'Project repos' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Select all' }));
    await userEvent.click(screen.getByRole('button', { name: 'Train ML model' }));
    await waitFor(() =>
      expect(api.trainMlModel).toHaveBeenCalledWith({
        repository_ids: [repository.repository_id, secondRepo.repository_id],
        algorithm: 'auto',
      }),
    );
  });

  it('trains ML model directly from public Git links without adding repositories to the project', async () => {
    api.listRepositories.mockResolvedValue([]);
    api.listAnalyses.mockResolvedValue([]);
    api.trainMlModel.mockResolvedValue({
      model_version: 'links789',
      algorithm: 'random_forest',
      trained_at: '2026-01-01T00:00:00Z',
      repository_id: repository.repository_id,
      repository_name: 'pallets/click',
      repository_ids: [],
      repository_names: ['pallets/click'],
      repository_urls: ['https://github.com/pallets/click.git'],
      feature_names: ['changed_files'],
      metrics: {
        accuracy: 0.9,
        precision: 0.88,
        recall: 0.84,
        f1: 0.86,
        roc_auc: 0.92,
        positive_rate: 0.32,
        train_samples: 45,
        test_samples: 15,
      },
      label_strategy: 'szz_lookahead_5_fix_commits',
      commit_count_scanned: 120,
    });

    renderApp('/');
    await userEvent.click(await screen.findByRole('button', { name: '+ pallets/click' }));
    await userEvent.click(screen.getByRole('button', { name: 'Train from Git links' }));

    await waitFor(() =>
      expect(api.trainMlModel).toHaveBeenCalledWith({
        repository_urls: ['https://github.com/pallets/click.git'],
        max_commits: 120,
        algorithm: 'auto',
      }),
    );
    expect(await screen.findByText('Trained via Git links')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'ML model training progress' })).toHaveAttribute(
      'aria-valuenow',
      '100',
    );
  });

  it('analyzes pre-commit new or updated code files without requiring base or target commits', async () => {
    api.getRepositoryHistory.mockResolvedValue([]);
    renderApp('/compare');

    await screen.findByText('Provide new or updated code files');
    await userEvent.click(await screen.findByRole('button', { name: 'Update file' }));

    await waitFor(() =>
      expect(api.readRepositoryFile).toHaveBeenCalledWith(repository.repository_id, 'src/app.py'),
    );
    const codeBox = await screen.findByLabelText('Code content 1');
    await userEvent.clear(codeBox);
    await userEvent.type(codeBox, 'def run(): return 42');
    await userEvent.click(screen.getByRole('button', { name: 'Run analysis' }));

    await waitFor(() =>
      expect(api.createAnalysis).toHaveBeenCalledWith({
        repository_id: repository.repository_id,
        proposed_files: [{ path: 'src/app.py', content: 'def run(): return 42' }],
        allow_ml: true,
      }),
    );
    expect(await screen.findByText('Changed files (1)')).toBeInTheDocument();
  });

  it('displays live connection readiness pill and allows quick-cloning from overview when empty', async () => {
    api.listRepositories.mockResolvedValueOnce([]).mockResolvedValueOnce([repository]);
    api.listAnalyses.mockResolvedValueOnce([]);
    api.cloneRepository.mockResolvedValue(repository);

    renderApp('/');
    expect(await screen.findByText('Pre-commit impact workflow')).toBeInTheDocument();
    expect(await screen.findByText('API Ready · Heuristic')).toBeInTheDocument();

    await userEvent.type(
      screen.getByLabelText('Quick clone public Git URL'),
      'https://github.com/encode/httpx.git',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Clone & analyze' }));

    await waitFor(() =>
      expect(api.cloneRepository).toHaveBeenCalledWith({
        url: 'https://github.com/encode/httpx.git',
        display_name: null,
        depth: 50,
      }),
    );
  });

  it('trims AI chat payload to 20 messages past 10 turns, rolls back on error, and guards stale analysisId', async () => {
    const twentyMessages = Array.from({ length: 20 }, (_, idx) => ({
      role: (idx % 2 === 0 ? 'user' : 'assistant') as 'user' | 'assistant',
      content: `msg-${idx + 1}`,
    }));
    api.getAiChatHistory.mockResolvedValue({
      analysis_id: ANALYSIS_ID,
      messages: twentyMessages,
      model: 'gemini-2.5-flash',
      updated_at: '2026-01-01T00:00:00Z',
    });
    api.chatAboutAnalysis.mockResolvedValue({
      analysis_id: ANALYSIS_ID,
      reply: 'Turn 11 grounded reply',
      model: 'gemini-2.5-flash',
      generated_at: '2026-01-01T00:01:00Z',
    });

    const { unmount } = renderApp(`/analysis/${ANALYSIS_ID}`);
    const input = await screen.findByLabelText('Ask AI about this analysis');
    await screen.findByText('msg-20');

    await userEvent.type(input, 'Turn 11 question');
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));

    await waitFor(() => expect(api.chatAboutAnalysis).toHaveBeenCalledTimes(1));
    const sentPayload = api.chatAboutAnalysis.mock.calls[0][1];
    expect(sentPayload.messages).toHaveLength(20);
    expect(sentPayload.messages[0].content).toBe('msg-2');
    expect(sentPayload.messages[19]).toEqual({ role: 'user', content: 'Turn 11 question' });
    expect(await screen.findByText('Turn 11 grounded reply')).toBeInTheDocument();

    // Now simulate an API error and confirm optimistic message is rolled back and draft restored
    api.chatAboutAnalysis.mockRejectedValueOnce(new Error('Provider error 502'));
    await userEvent.type(input, 'Failing question');
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Provider error 502');
    expect(screen.queryByText('Failing question')).not.toBeInTheDocument();
    expect(input).toHaveValue('Failing question');

    // Verify stale analysisId / unmount aborts in-flight requests cleanly
    let capturedSignal: AbortSignal | undefined;
    api.chatAboutAnalysis.mockImplementationOnce((_id, _body, signal) => {
      capturedSignal = signal;
      return new Promise(() => {});
    });
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(capturedSignal).toBeDefined());
    expect(capturedSignal?.aborted).toBe(false);
    unmount();
    expect(capturedSignal?.aborted).toBe(true);
  });
});
