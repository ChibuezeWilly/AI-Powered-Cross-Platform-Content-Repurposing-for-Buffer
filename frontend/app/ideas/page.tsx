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
  core_message: string;
  angle: string;
  hook: string;
  body: string;
  cta: string;
  talking_points: string[];
  hashtags: string[];
  sources: { id: string; title: string; url: string; domain: string; published_at: string | null; excerpt: string; date_precision: string }[];
};
type IdeaFeedback = { kind: "success" | "error"; text: string };

export default function IdeasPage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [feedback, setFeedback] = useState<Record<string, IdeaFeedback>>({});
  const [deletingId, setDeletingId] = useState("");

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
    setFeedback((current) => {
      const next = { ...current };
      delete next[id];
      return next;
    });
    try {
      await api(`/api/v1/ideas/${id}/decision`, { method: "POST", body: JSON.stringify({ decision, note: "" }) });
      const text = decision === "approved"
        ? "Idea approved and ready to send to Buffer."
        : decision === "needs_review"
          ? "Idea marked as needing review."
          : "Idea archived.";
      setFeedback((current) => ({ ...current, [id]: { kind: "success", text } }));
      await load(brandId);
    } catch (err) {
      setFeedback((current) => ({
        ...current,
        [id]: { kind: "error", text: err instanceof Error ? err.message : "Could not update the draft." },
      }));
    }
  }

  async function save(idea: Idea, body: string) {
    setFeedback((current) => {
      const next = { ...current };
      delete next[idea.id];
      return next;
    });
    try {
      await api(`/api/v1/ideas/${idea.id}`, { method: "PATCH", body: JSON.stringify({ body }) });
      setFeedback((current) => ({ ...current, [idea.id]: { kind: "success", text: "Draft edits saved." } }));
      await load(brandId);
    } catch (err) {
      setFeedback((current) => ({
        ...current,
        [idea.id]: { kind: "error", text: err instanceof Error ? err.message : "Could not save the edit." },
      }));
    }
  }

  async function deleteIdea(idea: Idea) {
    const bufferNote = idea.status === "sent_to_buffer"
      ? " The post already in Buffer will remain there."
      : " Any post already sent to Buffer will remain there.";
    if (!window.confirm(`Delete “${idea.title}” and its local draft history?${bufferNote}`)) return;
    setDeletingId(idea.id);
    setError("");
    setNotice("");
    try {
      await api(`/api/v1/ideas/${idea.id}`, { method: "DELETE" });
      setIdeas((current) => current.filter((item) => item.id !== idea.id));
      setFeedback((current) => {
        const next = { ...current };
        delete next[idea.id];
        return next;
      });
      setNotice("Idea deleted from this app.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete this idea.");
    } finally {
      setDeletingId("");
    }
  }

  return (
    <Shell title="Post Ideas & Drafts">
      <div className="page-explainer">
        These are draft posts created from researched opportunities. Read the reason and sources, edit the post, then choose
        <strong> Approve for Buffer</strong> when it is ready. Approval does not publish it; it marks the draft as ready to send.
        Use <strong>Needs review</strong> to keep working on it, or archive ideas you no longer need.
      </div>
      {error ? <p className="error">{error}</p> : null}
      {notice ? <p className="ok" role="status">{notice}</p> : null}
      <label htmlFor="brand">Brand</label>
      <select
        id="brand"
        value={brandId}
        onChange={(event) => {
          setBrandId(event.target.value);
          setFeedback({});
          load(event.target.value).catch((err: Error) => setError(err.message));
        }}
      >
        {brands.map((brand) => <option key={brand.id} value={brand.id}>{brand.name}</option>)}
      </select>
      <div className="stack" style={{ marginTop: 16 }}>
        {ideas.length === 0 ? <p className="muted">No drafts for this brand yet. Go to Opportunities, choose a topic, and create a draft to start here.</p> : null}
        {ideas.map((idea) => (
          <IdeaCard
            key={idea.id}
            idea={idea}
            feedback={feedback[idea.id]}
            deleting={deletingId === idea.id}
            onDecide={decide}
            onSave={save}
            onDelete={deleteIdea}
          />
        ))}
      </div>
    </Shell>
  );
}

function IdeaCard({
  idea,
  feedback,
  deleting,
  onDecide,
  onSave,
  onDelete,
}: {
  idea: Idea;
  feedback?: IdeaFeedback;
  deleting: boolean;
  onDecide: (id: string, decision: "approved" | "needs_review" | "archived") => void;
  onSave: (idea: Idea, body: string) => void;
  onDelete: (idea: Idea) => void;
}) {
  const [body, setBody] = useState(idea.body);

  useEffect(() => {
    setBody(idea.body);
  }, [idea.body]);

  return (
    <article className="card stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2>{idea.title}</h2>
        <div>
          <span className="pill">{idea.status.replace(/_/g, " ")}</span>
          <span className="pill">{idea.platform}</span>
          <span className="pill">{idea.format}</span>
        </div>
      </div>

      {idea.core_message || idea.angle ? (
        <div className="stack">
          <label>Why this post</label>
          {idea.core_message ? <p>{idea.core_message}</p> : null}
          {idea.angle ? <p className="muted">Angle: {idea.angle}</p> : null}
        </div>
      ) : null}

      {idea.hook ? (
        <div>
          <label>Opening hook</label>
          <p>{idea.hook}</p>
        </div>
      ) : null}

      {idea.talking_points.length > 0 ? (
        <div>
          <label>Key talking points</label>
          <ol>{idea.talking_points.map((point, idx) => <li key={idx}>{point}</li>)}</ol>
        </div>
      ) : null}

      <div>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <label htmlFor={`body-${idea.id}`}>Ready-to-post draft</label>
          <span className="muted">{body.length} chars</span>
        </div>
        <textarea id={`body-${idea.id}`} value={body} onChange={(event) => setBody(event.target.value)} style={{ minHeight: 160 }} />
      </div>

      {idea.cta ? (
        <div>
          <label>Call to action</label>
          <p className="muted">{idea.cta}</p>
        </div>
      ) : null}

      {idea.hashtags.length ? <p className="muted">{idea.hashtags.map((tag) => `#${tag}`).join(" ")}</p> : null}

      {idea.sources.length > 0 ? (
        <div className="stack">
          <label>Research sources</label>
          <ul className="source-reference-list">
            {idea.sources.map((source) => (
              <li key={source.id}>
                <a href={source.url} target="_blank" rel="noreferrer"><strong>{source.title}</strong></a>
                <span className="muted"> — {source.domain}{source.published_at ? ` · ${new Date(source.published_at).toLocaleDateString()}` : " · Date unavailable"}</span>
                {source.excerpt ? <p className="muted">{source.excerpt}</p> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="actions">
        <button className="ghost" type="button" onClick={() => onSave(idea, body)}>Save edit</button>
        <button className="primary" type="button" onClick={() => onDecide(idea.id, "approved")}>Approve for Buffer</button>
        <button className="ghost" type="button" onClick={() => onDecide(idea.id, "needs_review")}>Needs review</button>
        <button className="warn" type="button" onClick={() => onDecide(idea.id, "archived")}>Archive</button>
        <button className="warn" type="button" disabled={deleting} onClick={() => onDelete(idea)}>
          {deleting ? "Deleting…" : "Delete idea"}
        </button>
      </div>
      {feedback ? (
        <p className={feedback.kind === "error" ? "error" : "ok"} role={feedback.kind === "error" ? "alert" : "status"}>{feedback.text}</p>
      ) : idea.status === "sent_to_buffer" ? (
        <p className="ok" role="status">Post sent to Buffer.</p>
      ) : idea.status === "approved" ? (
        <p className="ok" role="status">Approved and ready to send to Buffer.</p>
      ) : null}
    </article>
  );
}
