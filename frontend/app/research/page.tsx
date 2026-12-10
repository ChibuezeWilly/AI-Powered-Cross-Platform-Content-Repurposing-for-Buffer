"use client";

import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type Brand = { id: string; name: string };
type Run = { id: string; status: string; stage: string; progress: number; created_at: string | null; limitations: { source: string; message: string }[]; error: string | null };
type QueryItem = { id: string; query: string; rationale: string };
type Source = { id: string; title: string; url: string; domain: string; published_at: string | null; excerpt: string };
type Opportunity = {
  id: string;
  topic: string;
  explanation: string;
  why_it_matters: string;
  audience_reason: string;
  angles: string[];
  score_explanation: string;
  scores: { composite?: number };
  sources: Source[];
};
type Report = { title: string; body: string };
type RunDetail = {
  run: Run;
  queries: QueryItem[];
  sources: Source[];
  opportunities: Opportunity[];
  report: Report | null;
};

const ACTIVE_STATUSES = new Set(["queued", "running", "pausing", "stopping"]);

function researchDate(value: string | null) {
  if (!value) return "Date unavailable";
  return new Intl.DateTimeFormat(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" }).format(new Date(value));
}

export default function ResearchPage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [focus, setFocus] = useState("");
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [controlBusy, setControlBusy] = useState("");

  async function loadRuns(nextBrand = brandId) {
    const data = await api<{ runs: Run[] }>(`/api/v1/research/runs${nextBrand ? `?brand_id=${nextBrand}` : ""}`);
    setRuns(data.runs);
    setSelectedRunId((current) => {
      if (current && data.runs.some((r) => r.id === current)) return current;
      return data.runs[0]?.id || "";
    });
    return data.runs;
  }

  async function loadDetail(runId: string) {
    if (!runId) {
      setDetail(null);
      return;
    }
    const payload = await api<RunDetail>(`/api/v1/research/runs/${runId}`);
    setDetail(payload);
  }

  useEffect(() => {
    api<{ brands: Brand[] }>("/api/v1/brands")
      .then(async (data) => {
        setBrands(data.brands);
        const id = data.brands[0]?.id || "";
        setBrandId(id);
        const loaded = await loadRuns(id);
        if (loaded[0]) await loadDetail(loaded[0].id);
      })
      .catch((err: Error) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedRunId) return;
    loadDetail(selectedRunId).catch((err: Error) => setError(err.message));
  }, [selectedRunId]);

  useEffect(() => {
    const hasActiveRun =
      runs.some((run) => ACTIVE_STATUSES.has(run.status)) ||
      (detail?.run && ACTIVE_STATUSES.has(detail.run.status));
    if (!hasActiveRun) return;
    const timer = window.setInterval(() => {
      loadRuns(brandId).catch((err: Error) => setError(err.message));
      if (selectedRunId) {
        loadDetail(selectedRunId).catch((err: Error) => setError(err.message));
      }
    }, 2000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runs, detail?.run?.status, brandId, selectedRunId]);

  async function start() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const started = await api<Run>("/api/v1/research/runs", {
        method: "POST",
        body: JSON.stringify({ brand_id: brandId, focus_topics: focus.split(",").map((item) => item.trim()).filter(Boolean) }),
      });
      setSelectedRunId(started.id);
      await loadRuns(brandId);
      await loadDetail(started.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Research did not start.");
    } finally {
      setBusy(false);
    }
  }

  async function control(runId: string, action: "pause" | "restart" | "stop") {
    setControlBusy(runId);
    setError("");
    try {
      await api(`/api/v1/research/runs/${runId}/${action}`, { method: "POST" });
      await loadRuns(brandId);
      if (selectedRunId === runId) await loadDetail(runId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update the research run.");
    } finally {
      setControlBusy("");
    }
  }

  async function deleteRun(run: Run) {
    if (!window.confirm("Delete this research and its report, queries, sources, and opportunities? Existing drafts will be kept.")) return;
    setControlBusy(run.id);
    setError("");
    setNotice("");
    try {
      await api(`/api/v1/research/runs/${run.id}`, { method: "DELETE" });
      const remaining = await loadRuns(brandId);
      if (selectedRunId === run.id) {
        setDetail(null);
        if (remaining[0]) {
          setSelectedRunId(remaining[0].id);
          await loadDetail(remaining[0].id);
        }
      }
      setNotice("Research deleted.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete this research.");
    } finally {
      setControlBusy("");
    }
  }

  async function generateDrafts(opportunityId: string) {
    setNotice("");
    setError("");
    try {
      const result = await api<{ ideas: { id: string }[] }>("/api/v1/ideas/generate", {
        method: "POST",
        body: JSON.stringify({ opportunity_id: opportunityId }),
      });
      setNotice(`Created ${result.ideas.length} drafts. Review them in Ideas before sending to Buffer.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create drafts.");
    }
  }

  const activeRun = runs.some((run) => ACTIVE_STATUSES.has(run.status));

  return (
    <Shell title="Research">
      {error ? <p className="error">{error}</p> : null}
      {notice ? <p className="ok">{notice}</p> : null}
      <div className="grid two research-layout" style={{ alignItems: "start" }}>
        <div className="stack research-column">
          <section className="card stack">
            <p className="muted">Runs search public sources, then keep only items inside the brand window. Missing providers are reported on the run.</p>
            <label htmlFor="brand">Brand</label>
            <select
              id="brand"
              value={brandId}
              onChange={(event) => {
                const next = event.target.value;
                setBrandId(next);
                setSelectedRunId("");
                loadRuns(next).catch((err: Error) => setError(err.message));
              }}
            >
              {brands.map((brand) => (
                <option key={brand.id} value={brand.id}>{brand.name}</option>
              ))}
            </select>
            <label htmlFor="focus">Focus topics, optional</label>
            <input id="focus" value={focus} onChange={(event) => setFocus(event.target.value)} />
            <div className="actions">
              <button className="primary" type="button" disabled={!brandId || busy || activeRun} onClick={start}>
                {busy ? "Starting…" : "Start research"}
              </button>
            </div>
          </section>

          <div className="stack">
            {runs.map((run) => (
              <article
                key={run.id}
                className="card"
                style={{
                  borderColor: selectedRunId === run.id ? "var(--color-accent)" : undefined,
                }}
              >
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h2>
                    <button
                      type="button"
                      onClick={() => setSelectedRunId(run.id)}
                      style={{ background: "none", border: "none", padding: 0, textAlign: "left" }}
                    >
                      {run.status}
                    </button>
                  </h2>
                  <a href={`/research/${run.id}`} className="muted">Open full page</a>
                </div>
                <p className="muted research-date">Last research: {researchDate(run.created_at)}</p>
                <p className="muted">{run.stage} · {run.progress}%</p>
                {run.limitations.slice(0, 2).map((note, index) => (
                  <p key={index} className="muted">{note.source}: {note.message}</p>
                ))}
                <div className="actions">
                  {["queued", "running"].includes(run.status) ? <button className="ghost" type="button" disabled={controlBusy === run.id} onClick={() => control(run.id, "pause")}>Pause research</button> : null}
                  {["paused", "interrupted"].includes(run.status) ? <button className="primary" type="button" disabled={controlBusy === run.id} onClick={() => control(run.id, "restart")}>Restart research</button> : null}
                  {["queued", "running", "paused"].includes(run.status) ? <button className="warn" type="button" disabled={controlBusy === run.id} onClick={() => control(run.id, "stop")}>Stop research</button> : null}
                  <button className="warn" type="button" disabled={controlBusy === run.id || ACTIVE_STATUSES.has(run.status)} onClick={() => deleteRun(run)}>
                    {ACTIVE_STATUSES.has(run.status) ? "Stop before deleting" : "Delete research"}
                  </button>
                </div>
              </article>
            ))}
          </div>
        </div>

        <aside className="stack research-column">
          <section className="card stack research-detail">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h2>What research is getting</h2>
              {detail?.run ? <span className="pill">{detail.run.status} · {detail.run.progress}%</span> : null}
            </div>
            <div style={{ minHeight: 0, flex: 1, overflowY: "auto" }}>
            {!detail ? (
              <p className="muted">Start research or select a run on the left to see queries, sources, opportunities, and the report as they arrive.</p>
            ) : (
              <div className="stack">
                <p className="muted">Current stage: <strong>{detail.run.stage}</strong></p>
                {detail.run.error ? <p className="error">{detail.run.error}</p> : null}
                {detail.run.limitations.map((note, index) => (
                  <p key={index} className="muted">{note.source}: {note.message}</p>
                ))}

                {detail.queries && detail.queries.length > 0 ? (
                  <div className="stack">
                    <label>1. What the AI searched ({detail.queries.length} queries)</label>
                    <div className="stack">
                      {detail.queries.map((q, index) => (
                        <article key={q.id} style={{ borderTop: "1px solid var(--color-line)", paddingTop: 8 }}>
                          <strong>{index + 1}. &ldquo;{q.query}&rdquo;</strong>
                          <p className="muted">{q.rationale}</p>
                        </article>
                      ))}
                    </div>
                  </div>
                ) : null}

                {detail.sources.length > 0 ? (
                  <div className="stack">
                    <label>2. Sources found ({detail.sources.length})</label>
                    <div className="stack">
                      {detail.sources.map((source) => (
                        <article key={source.id} style={{ borderTop: "1px solid var(--color-line)", paddingTop: 8 }}>
                          <a href={source.url} target="_blank" rel="noreferrer"><strong>{source.title}</strong></a>
                          <span className="muted">
                            {" "}· {source.domain}
                            {source.published_at ? ` · ${new Date(source.published_at).toLocaleDateString()}` : ""}
                          </span>
                          {source.excerpt ? <p className="muted" style={{ marginTop: 4 }}>{source.excerpt.slice(0, 220)}{source.excerpt.length > 220 ? "…" : ""}</p> : null}
                        </article>
                      ))}
                    </div>
                  </div>
                ) : ACTIVE_STATUSES.has(detail.run.status) ? (
                  <p className="muted">Collecting and filtering sources…</p>
                ) : null}

                {detail.opportunities.length > 0 ? (
                  <div className="stack">
                    <label>3. Post ideas & opportunities created ({detail.opportunities.length})</label>
                    {detail.opportunities.map((opp, index) => (
                      <article key={opp.id} className="card stack">
                        <div className="row" style={{ justifyContent: "space-between" }}>
                          <strong>{index + 1}. {opp.topic}</strong>
                          <span className="pill">Match {Math.round((opp.scores.composite || 0) * 100)} / 100</span>
                        </div>
                        {opp.why_it_matters ? <p><strong>Why it matters:</strong> {opp.why_it_matters}</p> : null}
                        {opp.explanation ? <p className="muted">{opp.explanation}</p> : null}
                        {opp.angles.length > 0 ? (
                          <div>
                            <label>Suggested post angles</label>
                            <ul>
                              {opp.angles.map((angle) => <li key={angle}>{angle}</li>)}
                            </ul>
                          </div>
                        ) : null}
                        <div className="actions">
                          <button className="primary" type="button" onClick={() => generateDrafts(opp.id)}>Create post drafts</button>
                          <a href="/ideas" className="ghost">View drafts</a>
                        </div>
                      </article>
                    ))}
                  </div>
                ) : null}

                {detail.report ? (
                  <div className="stack">
                    <label>4. Research summary</label>
                    <strong>{detail.report.title}</strong>
                    <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit" }}>{detail.report.body}</pre>
                  </div>
                ) : null}
              </div>
            )}
            </div>
          </section>
        </aside>
      </div>
    </Shell>
  );
}
