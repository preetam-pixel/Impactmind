import { useCallback, useEffect, useState } from 'react';

export interface ApiResource<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  refresh: () => void;
}

function messageOf(error: unknown): string {
  if (error instanceof Error) return error.message;
  return 'Unknown API error';
}

/**
 * Load one API resource with explicit loading, error and cancellation states.
 * Every screen uses real API calls; this hook never supplies fallback data.
 */
export function useApiResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  dependencies: readonly unknown[] = [],
): ApiResource<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setLoading(true);
    setError(null);
    load(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) {
          setData(value);
          setLoading(false);
        }
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(messageOf(reason));
        setLoading(false);
      });
    return () => controller.abort();
    // The loader is intentionally recreated by callers; dependencies identify the request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [revision, ...dependencies]);

  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  return { data, loading, error, refresh };
}
