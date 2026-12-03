"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type Brand = {
  id: string;
  name: string;
  website: string;
  industry: string;
  business_description: string;
  product_description: string;
  target_audience: string[];
  problems: string;
  questions: string;
  topics: string[];
  pillars: { name: string; description: string }[];
  tones: string[];
  words_to_use: string[];
  words_to_avoid: string[];
  goals: string[];
  platforms: string[];
  time_window_hours: number;
  rss_feeds: string[];
  enable_hacker_news: boolean;
  timezone: string;
  cadence: { platform: string; weekday: number; hour: number; minute: number }[];
};
type Run = { id: string; status: string; progress: number; created_at: string };

export default function HomePage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedBrand, setSelectedBrand] = useState<Brand | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [loading, setLoading] = useState(true);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function loadWorkspace() {
    setLoading(true);
    try {
      const [brandData, runData] = await Promise.all([
        api<{ brands: Brand[] }>("/api/v1/brands"),
        api<{ runs: Run[] }>("/api/v1/research/runs"),
      ]);
      setBrands(brandData.brands);
      setRuns(runData.runs);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load your workspace.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadWorkspace();
  }, []);

  async function deleteBrand() {
    if (!selectedBrand) return;
    setDeleting(true);
    setError("");
    try {
      await api(`/api/v1/brands/${selectedBrand.id}`, { method: "DELETE" });
      setBrands((current) => current.filter((brand) => brand.id !== selectedBrand.id));
      setSelectedBrand(null);
      setConfirmDelete(false);
      setMessage("Brand deleted.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete this brand.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <Shell title="Workspace">
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="ok" role="status">{message}</p> : null}
      <div className="grid two">
        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>Brands</h2>
            <Link className="ghost" href="/brand">Add brand</Link>
          </div>
          {loading ? <p className="muted">Loading brands…</p> : null}
          {!loading && brands.length === 0 ? <p className="muted">Add a brand before research can run. The profile is what keeps drafts specific.</p> : null}
          {brands.map((brand) => (
            <button
              key={brand.id}
              type="button"
              className="home-brand-button"
              onClick={() => { setSelectedBrand(brand); setConfirmDelete(false); }}
              aria-label={`Preview ${brand.name} brand`}
            >
              <strong>{brand.name}</strong>
              <span className="muted"> · {brand.industry || "Industry not set"}</span>
              <span className="home-brand-action">View profile →</span>
            </button>
          ))}
        </section>
        <section className="card stack">
          <h2>Recent research</h2>
          {runs.length === 0 ? <p className="muted">No runs yet. A run only keeps sources it actually retrieved.</p> : null}
          {runs.map((run) => (
            <p key={run.id}>
              <a href={`/research/${run.id}`}>{run.status}</a>
              <span className="muted"> · {run.progress}%</span>
            </p>
          ))}
          <a href="/research">Start research</a>
        </section>
      </div>

      {selectedBrand ? (
        <div className="brand-dialog-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelectedBrand(null); }}>
          <section className="card brand-dialog" role="dialog" aria-modal="true" aria-labelledby="brand-dialog-title">
            <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
              <div>
                <p className="brand-mark">Brand profile</p>
                <h2 id="brand-dialog-title">{selectedBrand.name}</h2>
                {selectedBrand.website ? <a href={selectedBrand.website} target="_blank" rel="noreferrer">{selectedBrand.website}</a> : null}
              </div>
              <button className="preview-close" type="button" aria-label="Close brand preview" onClick={() => setSelectedBrand(null)}>×</button>
            </div>
            <div className="brand-dialog-content">
              <PreviewField label="Industry">{selectedBrand.industry}</PreviewField>
              <PreviewField label="What the business does">{selectedBrand.business_description}</PreviewField>
              <PreviewField label="Product or service">{selectedBrand.product_description}</PreviewField>
              <PreviewList label="Audience" items={selectedBrand.target_audience} />
              <PreviewList label="Audience problems" items={(selectedBrand.problems || "").split(/\r?\n/).filter(Boolean)} />
              <PreviewList label="Audience questions" items={(selectedBrand.questions || "").split(/\r?\n/).filter(Boolean)} />
              <PreviewList label="Topics" items={selectedBrand.topics} />
              <PreviewList label="Content pillars" items={selectedBrand.pillars.map((pillar) => `${pillar.name}${pillar.description ? ` — ${pillar.description}` : ""}`)} />
              <PreviewList label="Preferred platforms" items={selectedBrand.platforms} />
              <PreviewList label="Tone" items={selectedBrand.tones} />
              <PreviewList label="Goals" items={selectedBrand.goals} />
              <PreviewList label="Words to use" items={selectedBrand.words_to_use} />
              <PreviewList label="Words to avoid" items={selectedBrand.words_to_avoid} />
              <PreviewList label="RSS feeds" items={selectedBrand.rss_feeds} />
              <PreviewField label="Research window">{`${selectedBrand.time_window_hours} hours`}</PreviewField>
              <PreviewField label="Hacker News">{selectedBrand.enable_hacker_news ? "Included in research" : "Not included"}</PreviewField>
              <PreviewField label="Timezone">{selectedBrand.timezone}</PreviewField>
              <PreviewList label="Posting cadence" items={selectedBrand.cadence.map((item) => `${item.platform}: weekday ${item.weekday}, ${String(item.hour).padStart(2, "0")}:${String(item.minute).padStart(2, "0")}`)} />
            </div>
            {confirmDelete ? (
              <div className="delete-confirm" role="alert">
                <p>Delete “{selectedBrand.name}” and its saved brand profile? This cannot be undone.</p>
                <div className="actions">
                  <button className="ghost" type="button" onClick={() => setConfirmDelete(false)} disabled={deleting}>Cancel</button>
                  <button className="warn" type="button" onClick={deleteBrand} disabled={deleting}>{deleting ? "Deleting…" : "Confirm delete"}</button>
                </div>
              </div>
            ) : null}
            <div className="brand-actions">
              <button className="ghost" type="button" onClick={() => setSelectedBrand(null)}>Close</button>
              <Link className="primary inline-flex items-center no-underline" href={`/brand?id=${encodeURIComponent(selectedBrand.id)}`}>Edit brand</Link>
              <button className="warn" type="button" onClick={() => setConfirmDelete(true)}>Delete brand</button>
            </div>
          </section>
        </div>
      ) : null}
    </Shell>
  );
}

function PreviewField({ label, children }: { label: string; children: React.ReactNode }) {
  if (!children) return null;
  return <section className="preview-field"><h3>{label}</h3><p>{children}</p></section>;
}

function PreviewList({ label, items }: { label: string; items: string[] }) {
  if (!items.length) return null;
  return <section className="preview-field"><h3>{label}</h3><ul>{items.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul></section>;
}
