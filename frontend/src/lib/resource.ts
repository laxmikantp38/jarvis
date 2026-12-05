import { useCallback, useEffect, useRef, useState } from "react";
import { getJson } from "./api";

export interface Resource<T> {
  data: T | null;
  error: string;
  loading: boolean;
  /** When the data last arrived (ms since epoch), or null before the first answer. */
  updatedAt: number | null;
  reload: () => void;
}

/**
 * One GET kept current. A slower earlier answer never replaces a newer one, and a failed
 * refresh keeps the last good data on screen while the error is shown beside it.
 */
export function useResource<T>(url: string | null, refreshKey: unknown = null, pollMs = 0): Resource<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(Boolean(url));
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const sequence = useRef(0);

  const load = useCallback(async () => {
    if (!url) return;
    const mine = ++sequence.current;
    try {
      const body = await getJson<T>(url);
      if (mine !== sequence.current) return;
      setData(body);
      setUpdatedAt(Date.now());
      setError("");
    } catch (failure) {
      if (mine !== sequence.current) return;
      setError(failure instanceof Error ? failure.message : "Could not load.");
    } finally {
      if (mine === sequence.current) setLoading(false);
    }
  }, [url]);

  // A different address starts clean: no other address's data under the new heading.
  useEffect(() => {
    sequence.current += 1;
    setData(null);
    setUpdatedAt(null);
    setError("");
    setLoading(Boolean(url));
  }, [url]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  useEffect(() => {
    if (!pollMs || !url) return;
    const timer = window.setInterval(() => void load(), pollMs);
    return () => window.clearInterval(timer);
  }, [load, pollMs, url]);

  return { data, error, loading, updatedAt, reload: () => void load() };
}
