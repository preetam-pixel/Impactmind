import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { apiClient } from '../api/client';
import type {
  AnalysisResult,
  AnalysisStatusResponse,
  AnalysisSummary,
} from '../types/api';
import { useApiResource } from './useApiResource';

const POLL_INTERVAL_MS = 750;

function messageOf(error: unknown): string {
  if (error instanceof Error) return error.message;
  return 'Unknown API error';
}

/** Resolve the route id (or the most recent real run) and poll live status before loading the result. */
export function useAnalysisContext() {
  const { analysisId: routeId } = useParams<{ analysisId?: string }>();
  const latest = useApiResource<AnalysisSummary[] | null>(
    (signal) => (routeId ? Promise.resolve(null) : apiClient.listAnalyses(signal)),
    [routeId],
  );
  const analysisId = routeId ?? latest.data?.[0]?.analysis_id ?? null;

  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [status, setStatus] = useState<AnalysisStatusResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(analysisId));
  const [error, setError] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((value) => value + 1), []);

  useEffect(() => {
    if (!analysisId) {
      setResult(null);
      setStatus(null);
      setLoading(false);
      return;
    }
    let cancelled = false;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    setResult(null);
    setStatus(null);
    setLoading(true);
    setError(null);

    async function tick() {
      try {
        const current = await apiClient.getAnalysisStatus(analysisId as string, controller.signal);
        if (cancelled) return;
        setStatus(current);
        if (current.status === 'queued' || current.status === 'running') {
          timer = setTimeout(tick, POLL_INTERVAL_MS);
          return;
        }
        if (current.status === 'failed' || current.status === 'cancelled') {
          setError(current.error_detail ?? `Analysis ${current.status}`);
          setLoading(false);
          return;
        }
        const value = await apiClient.getAnalysisResult(analysisId as string, controller.signal);
        if (!cancelled) {
          setResult(value);
          setLoading(false);
        }
      } catch (reason: unknown) {
        if (!cancelled && !controller.signal.aborted) {
          setError(messageOf(reason));
          setLoading(false);
        }
      }
    }

    void tick();
    return () => {
      cancelled = true;
      controller.abort();
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [analysisId, revision]);

  return {
    analysisId,
    result,
    status,
    loading: loading || (!routeId && latest.loading),
    error: error ?? latest.error,
    refresh,
  };
}
