"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/api";

/** Fetch on mount, manual reload, optional polling (paused while `paused`). */
export function useApiData<T>(fetcher: () => Promise<T>, opts: { pollMs?: number; paused?: boolean } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    try {
      const d = await fetcher();
      setData(d);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "UNEXPECTED", "Something went wrong."));
    } finally {
      setLoading(false);
    }
  }, [fetcher]);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    if (!opts.pollMs || opts.paused) return;
    const id = window.setInterval(() => void reload(), opts.pollMs);
    return () => window.clearInterval(id);
  }, [reload, opts.pollMs, opts.paused]);

  return { data, error, loading, reload };
}
