import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Server-side pagination for DRF list endpoints.
 *
 * `fetchPage(page)` must resolve to the raw response body — either the
 * paginated `{ results, count, next, previous }` shape or a plain array
 * (treated as a single page). Changing `resetKey` jumps back to page 1 and
 * refetches; `reload()` refetches the current page.
 */
export function usePaginatedFetch(fetchPage, resetKey = null) {
  const fetchRef = useRef(fetchPage);
  fetchRef.current = fetchPage;

  // Page is remembered per resetKey, so a new key reads as page 1 on the
  // very same render — no stale request for page N under new filters.
  const [pageState, setPageState] = useState({ key: resetKey, page: 1 });
  const page = pageState.key === resetKey ? pageState.page : 1;
  const setPage = useCallback(
    (p) => setPageState((s) => {
      const cur = s.key === resetKey ? s.page : 1;
      return { key: resetKey, page: typeof p === "function" ? p(cur) : p };
    }),
    [resetKey],
  );
  const [rows, setRows] = useState([]);
  const [count, setCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.resolve(fetchRef.current(page))
      .then((res) => {
        if (cancelled) return;
        const list = Array.isArray(res) ? res : res?.results ?? [];
        setRows(list);
        setCount(Array.isArray(res) ? list.length : res?.count ?? list.length);
        setError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        // A page that no longer exists (rows removed since) — step back.
        if (err?.response?.status === 404 && page > 1) { setPage(1); return; }
        setError(err);
      })
      .finally(() => {
        if (cancelled) return;
        setLoading(false);
        setLoaded(true);
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, tick, resetKey]);

  const reload = useCallback(() => setTick((t) => t + 1), []);

  return { rows, count, page, setPage, loading, loaded, error, reload };
}
