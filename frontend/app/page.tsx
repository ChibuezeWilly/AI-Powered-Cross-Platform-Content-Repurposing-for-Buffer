"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, saveSession, token, Workspace } from "@/lib/api";

type Brand = {
  id: string;
  name: string;
  industry: string;
  brand_type?: string;
  is_demo?: boolean;
  business_description: string;
};
type Run = { id: string; status: string; progress: number; created_at: string };
type Theme = { id: string; title: string; recurrence: string; coverage_status: string; signal_count: number };
type Opportunity = { id: string; topic: string; coverage_status: string; confidence: string };

export default function HomePage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [themes, setThemes] = useState<Theme[]>([]);
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [sourceCounts, setSourceCounts] = useState({ pub: 0, fp: 0, bc: 0 });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function loadWorkspace() {
    setLoading(true);
    try {
      const [brandData, runData] = await Promise.all([
        api<{ brands: Brand[] }>("/api/v1/brands"),
        api<{ runs: Run[] }>("/api/v1/research/runs"),
      ]);
      setBrands(brandData.brands);
      setRuns(runData.runs);
      const active = brandData.brands[0];
      if (active) {
        const [th, op, src] = await Promise.all([
          api<{ themes: Theme[] }>(`/api/v1/research/themes?brand_id=${encodeURIComponent(active.id)}`),
          api<{ opportunities: Opportunity[] }>(`/api/v1/opportunities?brand_id=${encodeURIComponent(active.id)}`),
          api<{ public_sources: unknown[]; first_party_sources: unknown[]; brand_content: unknown[] }>(
            `/api/v1/sources?brand_id=${encodeURIComponent(active.id)}`
          ),
        ]);
        setThemes(th.themes);
        setOpportunities(op.opportunities);
        setSourceCounts({
          pub: src.public_sources.length,
          fp: src.first_party_sources.length,
          bc: src.brand_content.length,
        });
      }
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load workspace.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadWorkspace();
  }, []);

  async function openBufferDemo() {
    setBusy(true);
    setError("");
    try {
      const ws = await api<Workspace>("/api/v1/workspaces/demo-buffer", { method: "POST" });
      if (token()) {
        saveSession(token()!, ws.id);
        window.location.reload();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open Buffer demo workspace.");
      setBusy(false);
    }
  }

  const activeBrand = brands[0] || null;
  const latestRun = runs[0] || null;

  return (
    <Shell title="Brand Radar Overview">
      {error ? <p className="error" role="alert">{error}</p> : null}

      <section className="card stack">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <div className="brand-mark">
              {activeBrand?.is_demo ? "Buffer Demo Workspace" : "Active Brand Workspace"}
            </div>
            <h2 style={{ marginTop: 4 }}>{activeBrand ? activeBrand.name : "No brand configured yet"}</h2>
            <p className="muted" style={{ margin: 0 }}>
              {activeBrand
                ? `${activeBrand.industry} · ${activeBrand.brand_type || "business"}`
                : "Create your own brand workspace or load the Buffer demo workspace to explore the complete workflow."}
            </p>
          </div>
          <div className="row">
            <Link href="/research" className="primary">
              Find Missing Conversations
            </Link>
            <button type="button" className="ghost" disabled={busy} onClick={openBufferDemo}>
              {busy ? "Loading demo…" : "Open Buffer Demo"}
            </button>
          </div>
        </div>

        {activeBrand ? (
          <p style={{ margin: 0 }}>{activeBrand.business_description}</p>
        ) : (
          <div className="actions">
            <Link href="/brand" className="primary">Create Brand Profile</Link>
          </div>
        )}
      </section>

      <div className="pillar-grid" style={{ marginTop: 16 }}>
        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3>Latest Research</h3>
            <span className="pill">{latestRun ? `${latestRun.status} · ${latestRun.progress}%` : "None yet"}</span>
          </div>
          {loading ? <p className="muted">Loading…</p> : null}
          {latestRun ? (
            <p className="muted" style={{ margin: 0 }}>
              Started {new Date(latestRun.created_at).toLocaleString()} ·{" "}
              <Link href={`/research/${latestRun.id}`}>Inspect run</Link>
            </p>
          ) : (
            <p className="muted" style={{ margin: 0 }}>No research run started yet for this brand.</p>
          )}
        </section>

        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3>Sources &amp; Brand Content</h3>
            <Link href="/sources" className="ghost" style={{ padding: "2px 10px", fontSize: "0.85rem" }}>Manage</Link>
          </div>
          <p className="muted" style={{ margin: 0 }}>
            {sourceCounts.pub} public source(s) · {sourceCounts.fp} private upload(s) · {sourceCounts.bc} existing brand item(s)
          </p>
        </section>

        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3>Missing Conversations</h3>
            <Link href="/opportunities" className="ghost" style={{ padding: "2px 10px", fontSize: "0.85rem" }}>Explore</Link>
          </div>
          <p className="muted" style={{ margin: 0 }}>
            {themes.length} audience theme(s) · {opportunities.length} opportunity(ies) identified
          </p>
        </section>
      </div>

      <div className="grid two" style={{ marginTop: 16 }}>
        <section className="card stack">
          <h2>Recent Audience Themes</h2>
          {themes.length === 0 ? (
            <p className="muted">Run research to extract audience signals and group recurring themes.</p>
          ) : (
            themes.slice(0, 5).map((t) => (
              <div key={t.id} className="pillar-card stack">
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>{t.title}</strong>
                  <span className="pill">{t.recurrence} · {t.signal_count} signal(s)</span>
                </div>
                <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
                  Coverage: {t.coverage_status.replace(/_/g, " ")}
                </p>
              </div>
            ))
          )}
        </section>

        <section className="card stack">
          <h2>Top Opportunities</h2>
          {opportunities.length === 0 ? (
            <p className="muted">Opportunities appear here once audience conversations are compared with your brand.</p>
          ) : (
            opportunities.slice(0, 5).map((o) => (
              <div key={o.id} className="pillar-card stack">
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <Link href="/opportunities"><strong>{o.topic}</strong></Link>
                  <span className="pill">{o.coverage_status.replace(/_/g, " ")}</span>
                </div>
              </div>
            ))
          )}
        </section>
      </div>
    </Shell>
  );
}
