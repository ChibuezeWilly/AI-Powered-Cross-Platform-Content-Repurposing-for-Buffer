"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import SourceReferenceList, { EvidenceSource } from "@/components/SourceReferenceList";
import { api } from "@/lib/api";

type OpportunityDetail = {
  id: string;
  run_id: string;
  brand_id: string;
  topic: string;
  explanation: string;
  why_it_matters: string;
  audience_reason: string;
  angles: string[];
  platforms: string[];
  suggested_format: string;
  score_explanation: string;
  coverage_status: string;
  coverage_explanation: string;
  missing_angle: string;
  confidence: string;
  limitations: string[];
  matched_brand_content: { id: string; title: string; url: string; platform: string; excerpt: string }[];
  status: string;
  research_date: string | null;
  sources: EvidenceSource[];
};

export default function OpportunityDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [opp, setOpp] = useState<OpportunityDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!params?.id) return;
    api<OpportunityDetail>(`/api/v1/opportunities/${params.id}`)
      .then((data) => setOpp(data))
      .catch((err: Error) => setError(err.message));
  }, [params?.id]);

  async function generateDraft() {
    if (!opp) return;
    setBusy(true);
    try {
      await api("/api/v1/ideas/generate", {
        method: "POST",
        body: JSON.stringify({
          opportunity_id: opp.id,
          briefs: [{ format: opp.suggested_format || "linkedin_post", platform: opp.platforms?.[0] || "linkedin" }],
        }),
      });
      router.push("/content");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate draft.");
      setBusy(false);
    }
  }

  async function setStatus(status: "saved" | "dismissed") {
    if (!opp) return;
    const updated = await api<OpportunityDetail>(`/api/v1/opportunities/${opp.id}/status`, {
      method: "POST",
      body: JSON.stringify({ status }),
    });
    setOpp(updated);
    setMessage(`Opportunity marked as ${status}.`);
  }

  return (
    <Shell title="Opportunity Detail">
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="ok" role="status">{message}</p> : null}

      {!opp ? (
        <p className="muted">Loading opportunity…</p>
      ) : (
        <div className="stack">
          <section className="card stack">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <Link href="/opportunities" className="ghost">← All Opportunities</Link>
              <div className="row">
                <span className="pill">Coverage: {opp.coverage_status.replace(/_/g, " ")}</span>
                <span className="pill">Confidence: {opp.confidence}</span>
                <span className="pill">Status: {opp.status}</span>
              </div>
            </div>

            <h2>{opp.topic}</h2>
            <p style={{ margin: 0 }}><strong>Why Content Radar identified this:</strong> {opp.why_it_matters}</p>
            <p style={{ margin: 0 }}><strong>Audience problem:</strong> {opp.audience_reason || opp.explanation}</p>
            <p style={{ margin: 0 }}><strong>Existing brand coverage:</strong> {opp.coverage_explanation}</p>
            {opp.missing_angle ? <p style={{ margin: 0 }}><strong>Missing angle:</strong> {opp.missing_angle}</p> : null}

            <div className="actions">
              <Link
                href={`/assistant?context_type=opportunity&context_id=${encodeURIComponent(opp.id)}&title=${encodeURIComponent(opp.topic)}`}
                className="primary"
              >
                Ask AI about this opportunity
              </Link>
              <button type="button" className="ghost" disabled={busy} onClick={generateDraft}>
                {busy ? "Generating…" : "Create Content Draft"}
              </button>
              <button type="button" className="ghost" onClick={() => setStatus("saved")}>Save</button>
              <button type="button" className="warn" onClick={() => setStatus("dismissed")}>Dismiss</button>
              <Link href={`/research/${opp.run_id}`} className="ghost">Inspect Research Run</Link>
            </div>
          </section>

          <div className="grid two">
            <section className="card stack">
              <h3>Evidence &amp; Supporting Sources ({opp.sources.length})</h3>
              <SourceReferenceList sources={opp.sources} />
              {opp.limitations?.length > 0 ? (
                <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
                  <strong>Limitations:</strong> {opp.limitations.join(" ")}
                </p>
              ) : null}
            </section>

            <section className="card stack">
              <h3>Suggested Content Angles &amp; Ranking</h3>
              {opp.angles?.length > 0 ? (
                <ol style={{ margin: 0, paddingLeft: 18 }}>
                  {opp.angles.map((a, idx) => <li key={idx}>{a}</li>)}
                </ol>
              ) : null}
              <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
                <strong>Ranking factors:</strong> {opp.score_explanation}
              </p>
              {opp.matched_brand_content?.length > 0 ? (
                <div className="setup-preview">
                  <label style={{ marginTop: 0 }}>Existing Brand Content Reviewed</label>
                  <ul style={{ margin: 0, paddingLeft: 18 }}>
                    {opp.matched_brand_content.map((b) => (
                      <li key={b.id}>{b.title} ({b.platform})</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </section>
          </div>
        </div>
      )}
    </Shell>
  );
}
