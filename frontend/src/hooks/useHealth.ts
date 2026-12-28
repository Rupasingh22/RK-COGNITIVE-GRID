import { useCallback, useEffect, useState } from 'react';
import { fetchHealth } from '../lib/api';
import type { HealthResponse } from '../types/api';

export interface HealthState {
  data: HealthResponse | null;
  loading: boolean;
  error: string | null;
  lastChecked: Date | null;
  refresh: () => void;
}

export function useHealth(): HealthState {
  const [data, setData] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [lastChecked, setLastChecked] = useState<Date | null>(null);
  const [tick, setTick] = useState<number>(0);

  const refresh = useCallback(() => {
    setLoading(true);
    setError(null);
    setTick((prev) => prev + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;

    fetchHealth(controller.signal)
      .then((payload) => {
        if (cancelled) return;
        setData(payload);
        setLastChecked(new Date());
      })
      .catch((err: unknown) => {
        if (cancelled || controller.signal.aborted) return;
        const message =
          err instanceof Error ? err.message : 'Unable to reach backend API.';
        setData(null);
        setError(message);
        setLastChecked(new Date());
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [tick]);

  return { data, loading, error, lastChecked, refresh };
}
