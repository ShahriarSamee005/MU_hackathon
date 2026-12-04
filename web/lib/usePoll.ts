"use client";

// SWR-style polling without a new dependency (AGENTS.md rule 11).
// Keeps the last good data when a poll fails, so the UI can say "showing last data from hh:mm".
import { useCallback, useEffect, useRef, useState } from "react";
import { POLL_MS } from "./config";

export interface PollState<T> {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  /** time of the last successful fetch (ms since epoch) */
  updatedAt: number | undefined;
  /** fetch now (after a POST), without waiting for the next tick */
  refresh: () => void;
}

type Stored<T> = Omit<PollState<T>, "refresh"> & { key: string | null };

export function usePoll<T>(key: string | null, fetcher: () => Promise<T>, intervalMs = POLL_MS): PollState<T> {
  const [nonce, setNonce] = useState(0);
  const refresh = useCallback(() => setNonce((n) => n + 1), []);
  const [state, setState] = useState<Stored<T>>({
    key,
    data: undefined,
    error: undefined,
    loading: key !== null,
    updatedAt: undefined,
  });
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  useEffect(() => {
    if (key === null) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const tick = async () => {
      try {
        const data = await fetcherRef.current();
        if (alive) setState({ key, data, error: undefined, loading: false, updatedAt: Date.now() });
      } catch (error) {
        if (alive) setState((s) => ({ ...s, key, error, loading: false }));
      }
      if (alive && !document.hidden) timer = setTimeout(tick, intervalMs);
      else if (alive) timer = setTimeout(tick, intervalMs * 5);
    };
    tick();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [key, intervalMs, nonce]);

  // A new key shows loading until its first result arrives (no stale data from another key).
  if (state.key !== key) return { data: undefined, error: undefined, loading: key !== null, updatedAt: undefined, refresh };
  return { ...state, refresh };
}
