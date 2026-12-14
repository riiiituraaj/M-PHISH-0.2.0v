"use client";
import { FormEvent, useState } from "react";
import Link from "next/link";
import { useInvestigations } from "../../lib/useInvestigations";
import {readTrust,changes} from "../../lib/trust";
import type {Report} from "../../lib/api";
function HistoryScore({report,rows}:{report:Report;rows:Report[]}){
  const t=readTrust(report);
  if(!t)return <span>Legacy report · {report.classification}</span>;
  const previous=rows.map(r=>readTrust(r)).filter(r=>changes(t,r)).sort((a,b)=>Date.parse(b!.observed_at)-Date.parse(a!.observed_at))[0];
  const diff=changes(t,previous);
  return <div>
    <strong>{t.score===null?t.classification:t.score+"/100 · "+t.classification}</strong>
    <p className="date">{t.methodology} · {t.coverage}% coverage</p>
    {diff && <p>Change from {formatDate(previous?.observed_at)} on this page · {diff.delta>0?"+":""}{diff.delta} pts
     {diff.added.length?" · Added "+diff.added.join(", "):""}
     {diff.removed.length?" · No longer observed "+diff.removed.join(", "):""}</p>}
  </div>
}
import { ErrorNotice, RequireSession, useSession } from "../../components/auth";
import { formatDate } from "../../components/report";
export default function Investigations() {
  const { user } = useSession();
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("ALL");
  const [sort, setSort] = useState("newest");
  const [page, setPage] = useState(0);
  const { reports, loading, error, retry } = useInvestigations(user?.id, {
    limit: 20,
    offset: page * 20,
    q: search,
    classification: filter,
    sort,
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    setPage(0);
    setSearch(query);
  }
  return (
    <RequireSession>
      <main className="investigations-page">
        <div className="section-head">
          <div>
            <div className="eyebrow">Private account history</div>
            <h1>Investigations</h1>
            <p className="subtle">
              Your stored investigations. No-history scans and isolated demos
              are excluded.
            </p>
          </div>
          <Link className="primary-action" href="/">
            New investigation
          </Link>
        </div>
        <form className="list-tools" onSubmit={submit}>
          <label>
            Search
            <input
              aria-label="Search investigations"
              maxLength={200}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          <button className="secondary-action">Search</button>
          <label>
            Legacy risk
            <select
              value={filter}
              onChange={(e) => {
                setFilter(e.target.value);
                setPage(0);
              }}
            >
              {["ALL", "UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"].map(
                (v) => (
                  <option key={v}>{v}</option>
                ),
              )}
            </select>
          </label>
          <label>
            Sort
            <select
              value={sort}
              onChange={(e) => {
                setSort(e.target.value);
                setPage(0);
              }}
            >
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
            </select>
          </label>
        </form>
        <ErrorNotice error={error} />
        {!!error && <button onClick={retry}>Retry</button>}
        <section className="surface recent" aria-busy={loading}>
          {loading ? (
            <p className="empty" role="status">
              Loading history…
            </p>
          ) : reports.length ? (
            reports.map((report) => (
              <Link
                className="recent-row"
                href={"/investigations/" + report.id}
                key={report.id}
              >
                <div>
                  <strong>{report.hostname || report.url}</strong>
                  <p className="date">
                    {formatDate(report.created_at)} ·{" "}
                    {report.status || "UNKNOWN"}
                  </p>
                </div>
                <div className="row-summary">
                  <span>{report.evidence?.length ?? 0} evidence items</span>
                  <HistoryScore report={report} rows={reports}/>
                </div>
              </Link>
            ))
          ) : (
            !error && (
              <p className="empty">
                No investigations match this page. Start a scan or change the
                filters.
              </p>
            )
          )}
        </section>
        <div className="button-row">
          <button
            className="secondary-action"
            disabled={page === 0 || loading}
            onClick={() => setPage((n) => n - 1)}
          >
            Previous
          </button>
          <span>Page {page + 1}</span>
          <button
            className="secondary-action"
            disabled={reports.length < 20 || loading}
            onClick={() => setPage((n) => n + 1)}
          >
            Next
          </button>
        </div>
      </main>
    </RequireSession>
  );
}
