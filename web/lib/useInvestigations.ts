"use client";

import { useEffect, useState } from "react";
import { ApiError, listInvestigations, Report } from "./api";

export function pendingInvestigation(row: Report) {
  return ["QUEUED", "ANALYZING", "RETRYING"].includes(row.status || "");
}

export function retryable(error: unknown) {
  return (
    error instanceof ApiError &&
    (error.status === 0 || error.status === 429 || error.status >= 500)
  );
}

// Refresh only while at least one visible investigation is unfinished.
export function useInvestigations(
  owner: string | undefined,
  {
    limit,
    offset,
    q,
    classification,
    sort,
  }: Parameters<typeof listInvestigations>[0] = {},
) {
  const [reports, setReports] = useState<Report[]>([]);
  const [error, setError] = useState<unknown>();
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    setReports([]);
    setError(null);
    if (!owner) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    setLoading(true);
    async function load() {
      try {
        const rows = await listInvestigations({
          limit,
          offset,
          q,
          classification,
          sort,
        });
        if (!active) return;
        setReports(rows);
        setError(null);
        if (rows.some(pendingInvestigation))
          timer = setTimeout(load, document.hidden ? 10000 : 2500);
      } catch (e) {
        if (!active) return;
        setError(e);
        if (retryable(e)) timer = setTimeout(load, 10000);
        else setReports([]);
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [owner, limit, offset, q, classification, sort, refresh]);

  return { reports, loading, error, retry: () => setRefresh((n) => n + 1) };
}
