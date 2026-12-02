"use client";

import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type Brand = { id: string; name: string };
type Idea = {
  id: string;
  title: string;
  status: string;
  platform: string;
  format: string;
  hook: string;
  body: string;
  cta: string;
  talking_points: string[];
  hashtags: string[];
};

export default function IdeasPage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [error, setError] = useState("");

  async function load(id: string) {
    if (!id) return;
    const data = await api<{ ideas: Idea[] }>(`/api/v1/ideas?brand_id=${id}`);
    setIdeas(data.ideas);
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

  async function decide(id: string, decision: "approved" | "needs_review" | "archived") {
    setError("");
    try {
      await api(`/api/v1/ideas/${id}/decision`, { method: "POST", body: JSON.stringify({ decision, note: "" }) });
      await load(brandId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update the draft.");
    }
  }

  async function save(idea: Idea, body: string) {
    setError("");
    try {
      await api(`/api/v1/ideas/${idea.id}`, { method: "PATCH", body: JSON.stringify({ body }) });
      await load(brandId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the edit.");
    }
  }

  return (
    <Shell title="Ideas">
      {error ? <p className="error">{error}</p> : null}
      <label htmlFor="brand">Brand</label>
      <select
        id="brand"
        value={brandId}
        onChange={(event) => {
          setBrandId(event.target.value);
          load(event.target.value).catch((err: Error) => setError(err.message));
        }}
      >
        {brands.map((brand) => <option key={brand.id} value={brand.id}>{brand.name}</option>)}
      </select>
      <div className="stack" style={{ marginTop: 16 }}>
        {ideas.length === 0 ? <p className="muted">Drafts appear here after you create them from a researched opportunity.</p> : null}
        {ideas.map((idea) => (
          <IdeaCard key={idea.id} idea={idea} onDecide={decide} onSave={save} />
        ))}
      </div>
    </Shell>
  );
}

function IdeaCard({
  idea,
  onDecide,
  onSave,
}: {
  idea: Idea;
  onDecide: (id: string, decision: "approved" | "needs_review" | "archived") => void;
  onSave: (idea: Idea, body: string) => void;
}) {
  const [body, setBody] = useState(idea.body);
  return (
    <article className="card stack">
      <h2>{idea.title}</h2>
      <p>
        <span className="pill">{idea.status}</span>
        <span className="pill">{idea.platform}</span>
        <span className="pill">{idea.format}</span>
      </p>
      <p>{idea.hook}</p>
      <ul>{idea.talking_points.map((point) => <li key={point}>{point}</li>)}</ul>
      <label htmlFor={`body-${idea.id}`}>Draft</label>
      <textarea id={`body-${idea.id}`} value={body} onChange={(event) => setBody(event.target.value)} />
      <p className="muted">{idea.cta}</p>
      {idea.hashtags.length ? <p>{idea.hashtags.map((tag) => `#${tag}`).join(" ")}</p> : null}
      <div className="actions">
        <button className="ghost" type="button" onClick={() => onSave(idea, body)}>Save edit</button>
        <button className="primary" type="button" onClick={() => onDecide(idea.id, "approved")}>Approve</button>
        <button className="ghost" type="button" onClick={() => onDecide(idea.id, "needs_review")}>Needs review</button>
        <button className="warn" type="button" onClick={() => onDecide(idea.id, "archived")}>Archive</button>
      </div>
    </article>
  );
}
