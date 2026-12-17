"use client";

import { useCallback, useRef, useState } from "react";
import { ApiError } from "@/lib/api";

/**
 * Runs one intended change with a stable Idempotency-Key.
 *
 * - The key is reused when the same payload is retried after a network/503
 *   failure, so the server applies it at most once.
 * - A new key is minted after success, or whenever the payload changes
 *   (a different intended action).
 */
export function useOperation<TInput, TResult>(fn: (input: TInput, key: string) => Promise<TResult>) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const last = useRef<{ payload: string; key: string } | null>(null);
  const lastError = useRef<ApiError | null>(null);

  const run = useCallback(
    async (input: TInput): Promise<TResult | null> => {
      const payload = JSON.stringify(input);
      if (!last.current || last.current.payload !== payload) {
        last.current = { payload, key: crypto.randomUUID() };
      }
      setPending(true);
      setError(null);
      lastError.current = null;
      try {
        const result = await fn(input, last.current.key);
        last.current = null;
        return result;
      } catch (e) {
        const err = e instanceof ApiError ? e : new ApiError(0, "UNEXPECTED", "Something went wrong.");
        if (!err.retryable) last.current = null;
        lastError.current = err;
        setError(err);
        return null;
      } finally {
        setPending(false);
      }
    },
    [fn],
  );

  /** The error from the most recent run, readable right after `await run(...)`. */
  const getLastError = useCallback(() => lastError.current, []);

  return { run, pending, error, getLastError, clearError: () => setError(null) };
}
