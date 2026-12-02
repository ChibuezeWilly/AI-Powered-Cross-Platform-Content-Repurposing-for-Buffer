"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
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
type Payload = {
  run: { status: string; stage: string; progress: number; limitations: { source: string; message: string }[]; error: string | null };
  sources: Source[];
  opportunities: Opportunity[];
  report: Report | null;
};

export default function RunPage() {
  const params = useParams<{ id: string }>();
  const [data, setData] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let timer = 0;
    const pull = () =>
      api<Payload>(`/api/v1/research/runs/${params.id}`)
        .then((payload) => {
          setData(payload);
          if (payload.run.status === "queued" || payload.run.status === "running") {
            timer = window.setTimeout(pull, 2000);
          }
        })
        .catch((err: Error) => setError(err.message));
    pull();
    return () => window.clearTimeout(timer);
  }, [params.id]);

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

  return (
    <Shell title="Research run">
      {error ? <p className="error">{error}</p> : null}
      {notice ? <p className="ok">{notice}</p> : null}
      {!data ? <p className="muted">Loading the run…</p> : null}
      {data ? (
        <div className="stack">
          <section className="card">
            <h2>{data.run.status}</h2>
            <p className="muted">{data.run.stage} · {data.run.progress}%</p>
            {data.run.error ? <p className="error">{data.run.error}</p> : null}
            {data.run.limitations.map((note, index) => (
              <p key={index} className="muted">{note.source}: {note.message}</p>
            ))}
          </section>
          {data.opportunities.map((opportunity) => (
            <article key={opportunity.id} className="card stack">
              <h2>{opportunity.topic}</h2>
              <p>Heuristic match {Math.round((opportunity.scores.composite || 0) * 100)} / 100. This is not a prediction of reach.</p>
              <p>{opportunity.explanation}</p>
              <p>{opportunity.why_it_matters}</p>
              <p>{opportunity.audience_reason}</p>
              <p className="muted">{opportunity.score_explanation}</p>
              <ul>
                {opportunity.angles.map((angle) => <li key={angle}>{angle}</li>)}
              </ul>
              {opportunity.sources.map((source) => (
                <p key={source.id}><a href={source.url}>{source.title}</a> <span className="muted">{source.domain}</span></p>
              ))}
              <button className="primary" type="button" onClick={() => generate(opportunity.id)}>Create drafts</button>
            </article>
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
