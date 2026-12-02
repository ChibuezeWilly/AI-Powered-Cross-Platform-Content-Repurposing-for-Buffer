"use client";

import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type Brand = { id: string; name: string; industry: string; onboarding_completed: boolean };
type Run = { id: string; status: string; progress: number; created_at: string };

export default function HomePage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api<{ brands: Brand[] }>("/api/v1/brands"), api<{ runs: Run[] }>("/api/v1/research/runs")])
      .then(([brandData, runData]) => {
        setBrands(brandData.brands);
        setRuns(runData.runs);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <Shell title="Workspace">
      {error ? <p className="error">{error}</p> : null}
      <div className="grid two">
        <section className="card stack">
          <h2>Brands</h2>
          {brands.length === 0 ? <p className="muted">Add a brand before research can run. The profile is what keeps drafts specific.</p> : null}
          {brands.map((brand) => (
            <p key={brand.id}>
              <strong>{brand.name}</strong>
              <span className="muted"> — {brand.industry}</span>
            </p>
          ))}
          <a href="/brand">Edit brand profile</a>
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
    </Shell>
  );
}
