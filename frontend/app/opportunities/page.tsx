"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import SourceReferenceList, { EvidenceSource } from "@/components/SourceReferenceList";
import { api } from "@/lib/api";

type Brand = { id: string; name: string; is_demo?: boolean };
type MatchedContent = {
  id: string;
  title: string;
  url: string;
  platform: string;
  source_kind: string;
  excerpt: string;
};
type Opportunity = {
  id: string;
  brand_id: string;
  topic: string;
  explanation: string;
  why_it_matters: string;
  audience_reason: string;
  angles: string[];
  platforms: string[];
  suggested_format: string;
  score_explanation: string;
  scores: { overall?: number; composite?: number };
  coverage_status: string;
  coverage_explanation: string;
  missing_angle: string;
  confidence: string;
  limitations: string[];
  matched_brand_content: MatchedContent[];
  status: string;
  research_date: string | null;
  sources: EvidenceSource[];
};

const COVERAGE_LABELS: Record<string, string> = {
  covered: "Already covered by your content",
  partially_covered: "Partly covered",
  not_found_in_reviewed_content: "No matching content found",
  insufficient_evidence: "Not enough evidence yet",
};

export default function OpportunitiesPage() {
  const router = useRouter();
  const [brands, setBrands] = useState<Brand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [expandedId, setExpandedId] = useState<string>("");
  const [busyId, setBusyId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function loadOpportunities(id: string) {
    if (!id) return;
    setLoading(true);
    try {
      const data = await api<{ opportunities: Opportunity[] }>(`/api/v1/opportunities?brand_id=${encodeURIComponent(id)}`);
      setOpportunities(data.opportunities.filter((o) => o.status !== "dismissed"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load opportunities.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    api<{ brands: Brand[] }>("/api/v1/brands")
      .then(async (data) => {
        setBrands(data.brands);
        const id = data.brands[0]?.id || "";
        setBrandId(id);
        await loadOpportunities(id);
      })
      .catch((err: Error) => {
        setError(err.message);
        setLoading(false);
      });
  }, []);

  async function createBriefAndDraft(opp: Opportunity) {
    setBusyId(opp.id);
    setError("");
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
      setBusyId("");
    }
  }

  async function setStatus(oppId: string, status: "saved" | "dismissed") {
    setBusyId(oppId);
    setError("");
    try {
      await api(`/api/v1/opportunities/${oppId}/status`, {
        method: "POST",
        body: JSON.stringify({ status }),
      });
      setMessage(status === "saved" ? "Opportunity saved." : "Opportunity dismissed.");
      await loadOpportunities(brandId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update opportunity.");
    } finally {
      setBusyId("");
    }
  }

  const strongest = opportunities[0] || null;
  const rest = opportunities.slice(1);

  return (
    <Shell title="Missing Conversations & Opportunities">
      <div className="page-explainer">
        This page finds questions and topics your audience cares about, then checks whether your existing content addresses them.
        Review the strongest opportunity first, open its evidence, then save it or create a draft to work on in Content Studio.
        Coverage describes what was found in your content; evidence reflects how much research supports the recommendation.
      </div>
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="ok" role="status">{message}</p> : null}

      <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
        <select
          aria-label="Select brand"
          value={brandId}
          onChange={(e) => {
            setBrandId(e.target.value);
            void loadOpportunities(e.target.value);
          }}
          style={{ maxWidth: 300 }}
        >
          {brands.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}{b.is_demo ? " (Demo)" : ""}
            </option>
          ))}
        </select>
        <a href="/research" className="primary">Run New Research</a>
      </div>

      {loading ? <p className="muted">Loading opportunities…</p> : null}

      {!loading && !strongest ? (
        <section className="card stack">
          <h2>No opportunities discovered yet</h2>
          <p className="muted">
            Start a research run on the Research page (or upload customer feedback on Sources) to uncover audience
            conversations and compare them against your existing brand content.
          </p>
        </section>
      ) : null}

      {strongest ? (
        <section className="card stack" style={{ borderColor: "var(--color-accent)" }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="brand-mark">Strongest Missing Conversation</span>
            <div className="row">
              <span className="pill">Coverage: {COVERAGE_LABELS[strongest.coverage_status] || strongest.coverage_status}</span>
              <span className="pill">Evidence: {strongest.confidence}</span>
              {strongest.status === "saved" ? <span className="pill">Saved</span> : null}
            </div>
          </div>

          <Link href={`/opportunities/${strongest.id}`}>
            <h2 style={{ textDecoration: "underline" }}>{strongest.topic}</h2>
          </Link>
          <p style={{ margin: 0 }}><strong>Audience conversation:</strong> {strongest.audience_reason || strongest.explanation}</p>
          <p style={{ margin: 0 }}><strong>Why it matters:</strong> {strongest.why_it_matters}</p>
          <p style={{ margin: 0 }}><strong>Existing brand coverage:</strong> {strongest.coverage_explanation}</p>
          {strongest.missing_angle ? (
            <p style={{ margin: 0 }}><strong>Missing / underdeveloped angle:</strong> {strongest.missing_angle}</p>
          ) : null}

          {strongest.matched_brand_content?.length > 0 ? (
            <div className="setup-preview stack">
              <label style={{ marginTop: 0 }}>Related existing brand content reviewed</label>
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {strongest.matched_brand_content.map((item) => (
                  <li key={item.id}>
                    {item.url ? (
                      <a href={item.url} target="_blank" rel="noreferrer"><strong>{item.title}</strong></a>
                    ) : (
                      <strong>{item.title}</strong>
                    )}
                    <span className="muted"> ({item.platform}) — {item.excerpt}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div>
            <label>Supporting Evidence ({strongest.sources.length})</label>
            <SourceReferenceList sources={strongest.sources} />
          </div>

          {strongest.limitations?.length > 0 ? (
            <div className="muted" style={{ fontSize: "0.88rem" }}>
              <strong>Research limitations:</strong> {strongest.limitations.join(" ")}
            </div>
          ) : null}

          <div>
            <button
              type="button"
              className="ghost"
              onClick={() => setExpandedId(expandedId === strongest.id ? "" : strongest.id)}
            >
              {expandedId === strongest.id ? "Hide reasoning" : "Why did Content Radar recommend this?"}
            </button>
            {expandedId === strongest.id ? (
              <div className="setup-preview stack" style={{ marginTop: 8 }}>
                <p><strong>Ranking factors:</strong> {strongest.score_explanation || "Ranked by relevance and evidence coverage."}</p>
                {strongest.angles?.length > 0 ? (
                  <div>
                    <label style={{ marginTop: 0 }}>Recommended angles</label>
                    <ol style={{ margin: 0, paddingLeft: 18 }}>
                      {strongest.angles.map((a, idx) => <li key={idx}>{a}</li>)}
                    </ol>
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>

          <div className="actions">
            <Link
              href={`/assistant?context_type=opportunity&context_id=${encodeURIComponent(strongest.id)}&title=${encodeURIComponent(strongest.topic)}`}
              className="primary"
            >
              Ask AI
            </Link>
            <button
              type="button"
              className="ghost"
              disabled={busyId === strongest.id}
              onClick={() => createBriefAndDraft(strongest)}
            >
              {busyId === strongest.id ? "Creating draft…" : "Create Brief & Draft in Content Studio"}
            </button>
            <button type="button" className="ghost" disabled={busyId === strongest.id} onClick={() => setStatus(strongest.id, "saved")}>
              Save
            </button>
            <button type="button" className="warn" disabled={busyId === strongest.id} onClick={() => setStatus(strongest.id, "dismissed")}>
              Dismiss
            </button>
          </div>
        </section>
      ) : null}

      {rest.length > 0 ? (
        <div className="stack" style={{ marginTop: 16 }}>
          {rest.map((opp) => (
            <article key={opp.id} className="card stack">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <h3>{opp.topic}</h3>
                <div className="row">
                  <span className="pill">{COVERAGE_LABELS[opp.coverage_status] || opp.coverage_status}</span>
                  <span className="pill">Evidence: {opp.confidence}</span>
                </div>
              </div>
              <p style={{ margin: 0 }}>{opp.why_it_matters}</p>
              <p className="muted" style={{ margin: 0 }}>{opp.coverage_explanation}</p>
              <SourceReferenceList sources={opp.sources} />
              <div className="actions">
                <button type="button" className="primary" disabled={busyId === opp.id} onClick={() => createBriefAndDraft(opp)}>
                  Create Brief &amp; Draft
                </button>
                <button type="button" className="ghost" disabled={busyId === opp.id} onClick={() => setStatus(opp.id, "saved")}>
                  Save
                </button>
                <button type="button" className="warn" disabled={busyId === opp.id} onClick={() => setStatus(opp.id, "dismissed")}>
                  Dismiss
                </button>
              </div>
            </article>
          ))}
        </div>
      ) : null}
    </Shell>
  );
}
