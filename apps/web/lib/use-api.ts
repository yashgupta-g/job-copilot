"use client";

import { useCallback, useEffect, useEffectEvent, useState } from "react";

type State<T> = {
  /** The request key this result belongs to. */
  key: string | null;
  data: T | undefined;
  error: Error | undefined;
};

export type ApiResult<T> = {
  /** Last successful data. Kept while a new request is in flight so the UI doesn't flash. */
  data: T | undefined;
  /** Error for the current request (not for an older one). */
  error: Error | undefined;
  /** True until the current request settles. */
  loading: boolean;
  /** True when `data` belongs to the current request. */
  fresh: boolean;
  /** Run the request again with the same key. */
  reload: () => void;
};

/**
 * Tiny fetch hook. `key` identifies the request (e.g. the query string); when it
 * changes the request runs again and older in-flight requests are aborted.
 * Pass `key = null` to skip.
 */
export function useApi<T>(key: string | null, fetcher: (signal: AbortSignal) => Promise<T>): ApiResult<T> {
  const [nonce, setNonce] = useState(0);
  const [state, setState] = useState<State<T>>({ key: null, data: undefined, error: undefined });
  const fullKey = key === null ? null : `${key}#${nonce}`;

  const run = useEffectEvent((signal: AbortSignal) => fetcher(signal));

  useEffect(() => {
    if (fullKey === null) return;
    const controller = new AbortController();
    run(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ key: fullKey, data, error: undefined });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setState((prev) => ({
          key: fullKey,
          data: prev.data,
          error: error instanceof Error ? error : new Error(String(error)),
        }));
      }
    );
    return () => controller.abort();
  }, [fullKey]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);

  const settled = state.key === fullKey;
  return {
    data: state.data,
    error: settled ? state.error : undefined,
    loading: fullKey !== null && !settled,
    fresh: settled && state.error === undefined,
    reload,
  };
}
