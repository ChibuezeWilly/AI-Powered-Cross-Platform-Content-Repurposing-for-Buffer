"use client";

import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type Brand = { id: string; name: string };
type Run = { id: string; status: string; stage: string; progress: number; limitations: { source: string; message: string }[] };

export default function ResearchPage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [focus, setFocus] = useState("");
  const [runs, setRuns] = useState<Run[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load(nextBrand = brandId) {
    const data = await api<{ runs: Run[] }>(`/api/v1/research/runs${nextBrand ? `?brand_id=${nextBrand}` : ""}`);
    setRuns(data.runs);
  }

  useEffect(() => {
    api<{ brands: Brand[] }>("/api/v1/brands")
      .then(async (data) => {
        setBrands(data.brands);
        const id = data.brands[0]?.id || "";
        setBrandId(id);
        await load(id);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!runs.some((run) => run.status === "queued" || run.status === "running")) return;
    const timer = window.setInterval(() => {
      load(brandId).catch((err: Error) => setError(err.message));
    }, 2000);
    return () => window.clearInterval(timer);
  }, [runs, brandId]);

  async function start() {
    setBusy(true);
    setError("");
    try {
      await api("/api/v1/research/runs", {
        method: "POST",
        body: JSON.stringify({ brand_id: brandId, focus_topics: focus.split(",").map((item) => item.trim()).filter(Boolean) }),
      });
      await load(brandId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Research did not start.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Shell title="Research">
      <section className="card stack">
        <p className="muted">Runs search public sources, then keep only items inside the brand window. Missing providers are reported on the run.</p>
        <label htmlFor="brand">Brand</label>
        <select id="brand" value={brandId} onChange={(event) => setBrandId(event.target.value)}>
          {brands.map((brand) => (
            <option key={brand.id} value={brand.id}>{brand.name}</option>
          ))}
        </select>
        <label htmlFor="focus">Focus topics, optional</label>
        <input id="focus" value={focus} onChange={(event) => setFocus(event.target.value)} />
        {error ? <p className="error">{error}</p> : null}
        <div className="actions">
          <button className="primary" type="button" disabled={!brandId || busy} onClick={start}>
            {busy ? "Running…" : "Run research"}
          </button>
        </div>
      </section>
      <div className="stack" style={{ marginTop: 16 }}>
        {runs.map((run) => (
          <article key={run.id} className="card">
            <h2><a href={`/research/${run.id}`}>{run.status}</a></h2>
            <p className="muted">{run.stage} · {run.progress}%</p>
            {run.limitations.slice(0, 2).map((note, index) => (
              <p key={index} className="muted">{note.source}: {note.message}</p>
            ))}
          </article>
        ))}
      </div>
    </Shell>
  );
}
