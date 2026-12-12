import { useCallback, useEffect, useState } from 'react';

/**
 * Load data on mount and whenever deps change. Keeps the last data while reloading.
 * Returns { data, error, loading, reload, setData }.
 */
export function useApi(load, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setState((previous) => ({ ...previous, loading: true, error: null }));
    load()
      .then((data) => { if (active) setState({ data, error: null, loading: false }); })
      .catch((error) => { if (active) setState((previous) => ({ ...previous, error, loading: false })); });
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt]);

  const reload = useCallback(() => setAttempt((count) => count + 1), []);
  const setData = useCallback((updater) => setState((previous) => ({
    ...previous, data: typeof updater === 'function' ? updater(previous.data) : updater,
  })), []);
  return { ...state, reload, setData };
}
