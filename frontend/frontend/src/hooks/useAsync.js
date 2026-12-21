import { useCallback, useEffect, useState } from 'react';

/** Runs an async loader on mount (and when deps change) and exposes loading / error / reload. */
export function useAsync(loader, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await loader();
      setState({ data, error: null, loading: false });
      return data;
    } catch (e) {
      setState({ data: null, error: e.userMessage || e.message, loading: false });
      return null;
    }
  }, deps);
  useEffect(() => { run(); }, [run]);
  return { ...state, reload: run };
}
