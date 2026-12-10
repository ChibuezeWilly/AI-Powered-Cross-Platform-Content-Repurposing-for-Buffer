"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import LoadingScreen from "@/components/LoadingScreen";
import { api } from "@/lib/api";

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
type StageRecord = {
  id: string;
  stage_name: string;
  status: string;
  input_count: number;
  output_count: number;
  rejected_count: number;
  retry_count: number;
  error: string | null;
};
type Payload = {
  run: {
    status: string;
    stage: string;
    progress: number;
    sources_discovered?: number;
    sources_processed?: number;
    sources_rejected?: number;
    insights_extracted?: number;
    opportunities_generated?: number;
    retry_count?: number;
    limitations: { source: string; message: string }[];
    error: string | null;
  };
  stages?: StageRecord[];
  sources: Source[];
  opportunities: Opportunity[];
  report: Report | null;
};

export default function RunPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [data, setData] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [controlBusy, setControlBusy] = useState(false);

  async function deleteRun() {
    if (!window.confirm("Delete this research and its report, queries, sources, and opportunities? Existing drafts will be kept.")) return;
    setControlBusy(true);
    setError("");
    try {
      await api(`/api/v1/research/runs/${params.id}`, { method: "DELETE" });
      router.push("/research");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete this research.");
    } finally {
      setControlBusy(false);
    }
  }

  useEffect(() => {
    let timer = 0;
    let active = true;
    const pull = () =>
      api<Payload>(`/api/v1/research/runs/${params.id}`)
        .then((payload) => {
          if (!active) return;
          setData(payload);
          if (["queued", "running", "pausing", "stopping"].includes(payload.run.status)) {
            timer = window.setTimeout(pull, 2000);
          }
        })
        .catch((err: Error) => { if (active) setError(err.message); });
    if (!data || ["queued", "running", "pausing", "stopping"].includes(data.run.status)) pull();
    return () => { active = false; window.clearTimeout(timer); };
  }, [params.id, data?.run.status]);

  async function generate(opportunityId: string) {
    setNotice("");
    setError("");
    try {
      const result = await api<{ ideas: { id: string }[] }>("/api/v1/ideas/generate", {
        method: "POST",
        body: JSON.stringify({ opportunity_id: opportunityId }),
      });
      setNotice(`Created ${result.ideas.length} drafts. Review them before anything is sent.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create drafts.");
    }
  }

  async function control(action: "pause" | "restart" | "stop") {
    setControlBusy(true);
    setError("");
    try {
      const run = await api<Payload["run"]>(`/api/v1/research/runs/${params.id}/${action}`, { method: "POST" });
      setData((current) => current ? { ...current, run } : current);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update the research run.");
    } finally {
      setControlBusy(false);
    }
  }

  if (!data && !error) return <LoadingScreen />;

  return (
    <Shell title="Research run">
      <div className="actions">
        <button className="ghost" type="button" onClick={() => router.push("/research")}>← Back to research</button>
      </div>
      {error ? <p className="error">{error}</p> : null}
      {notice ? <p className="ok">{notice}</p> : null}
      {data ? (
        <div className="stack">
          <section className="card">
            <h2>{data.run.status}</h2>
            <p className="muted">{data.run.stage} · {data.run.progress}%</p>
            {data.run.error ? <p className="error">{data.run.error}</p> : null}
            <div className="actions">
              {["queued", "running"].includes(data.run.status) ? <button className="ghost" type="button" disabled={controlBusy} onClick={() => control("pause")}>Pause research</button> : null}
              {data.run.status === "paused" ? <button className="primary" type="button" disabled={controlBusy} onClick={() => control("restart")}>Restart research</button> : null}
              {["queued", "running", "paused"].includes(data.run.status) ? <button className="warn" type="button" disabled={controlBusy} onClick={() => control("stop")}>Stop research</button> : null}
              {["failed", "interrupted", "partially_completed"].includes(data.run.status) ? (
                <button
                  className="primary"
                  type="button"
                  disabled={controlBusy}
                  onClick={async () => {
                    setControlBusy(true);
                    try {
                      const run = await api<Payload["run"]>(`/api/v1/research/runs/${params.id}/retry-stage`, { method: "POST" });
                      setData((current) => current ? { ...current, run } : current);
                      setNotice("Retrying failed stage without repeating completed stages.");
                    } catch (err) {
                      setError(err instanceof Error ? err.message : "Could not retry stage.");
                    } finally {
                      setControlBusy(false);
                    }
                  }}
                >
                  Retry failed stage
                </button>
              ) : null}
              <button className="warn" type="button" disabled={controlBusy || ["queued", "running", "pausing", "stopping"].includes(data.run.status)} onClick={deleteRun}>
                {["queued", "running", "pausing", "stopping"].includes(data.run.status) ? "Stop before deleting" : "Delete research"}
              </button>
            </div>
            {data.stages && data.stages.length > 0 ? (
              <div className="setup-preview stack" style={{ marginTop: 12 }}>
                <label style={{ marginTop: 0 }}>Pipeline Stages</label>
                {data.stages.map((st) => (
                  <div key={st.id} className="row" style={{ justifyContent: "space-between", fontSize: "0.88rem" }}>
                    <span>
                      <strong>{st.stage_name}</strong>: {st.status} — in {st.input_count}, out {st.output_count}
                      {st.rejected_count > 0 ? `, rejected ${st.rejected_count}` : ""}
                      {st.error ? <span className="error"> · {st.error}</span> : null}
                    </span>
                    <span className="pill">{st.status}</span>
                  </div>
                ))}
              </div>
            ) : null}
            {data.run.limitations.map((note, index) => (
              <p key={index} className="muted">{note.source}: {note.message}</p>
            ))}
          </section>
          {data.opportunities.map((opportunity) => (
            <div key={opportunity.id} className="stack">
              <article className="card stack">
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h2>{opportunity.topic}</h2>
                  <span className="pill">Evidence match {Math.round((opportunity.scores.composite || 0) * 100)} / 100</span>
                </div>
                <div>
                  <label>Post idea</label>
                  <p>{opportunity.explanation}</p>
                </div>
                <div>
                  <label>Why it matters</label>
                  <p>{opportunity.why_it_matters}</p>
                </div>
                <div>
                  <label>Why it fits the audience</label>
                  <p>{opportunity.audience_reason}</p>
                </div>
                <p className="muted">{opportunity.score_explanation}</p>
                {opportunity.angles.length > 0 ? (
                  <div>
                    <label>Suggested ways to write about it</label>
                    <ol>
                      {opportunity.angles.map((angle) => <li key={angle}>{angle}</li>)}
                    </ol>
                  </div>
                ) : null}
                <div className="actions">
                  <button className="primary" type="button" onClick={() => generate(opportunity.id)}>Create drafts</button>
                </div>
              </article>
              {opportunity.sources.length > 0 ? (
                <section className="card stack">
                  <label>Sources for this idea ({opportunity.sources.length})</label>
                  <ul>
                    {opportunity.sources.map((source) => (
                      <li key={source.id}>
                        <a href={source.url} target="_blank" rel="noreferrer"><strong>{source.title}</strong></a>
                        <span className="muted"> — {source.domain}{source.published_at ? ` · ${new Date(source.published_at).toLocaleDateString()}` : ""}</span>
                        {source.excerpt ? <p className="muted">{source.excerpt}</p> : null}
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}
            </div>
          ))}
          {data.report ? (
            <section className="card">
              <h2>{data.report.title}</h2>
              <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit" }}>{data.report.body}</pre>
            </section>
          ) : null}
        </div>
      ) : null}
    </Shell>
  );
}
