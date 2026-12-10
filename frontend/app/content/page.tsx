"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import RichTextEditor, { RichTextEditorHandle } from "@/components/RichTextEditor";
import Shell from "@/components/Shell";
import SourceReferenceList, { EvidenceSource } from "@/components/SourceReferenceList";
import { api } from "@/lib/api";

type Brand = { id: string; name: string };
type StudioIdea = {
  id: string;
  brand_id: string;
  opportunity_id: string | null;
  status: string;
  title: string;
  core_message: string;
  target_audience: string;
  audience_problem: string;
  angle: string;
  hook: string;
  talking_points: string[];
  cta: string;
  hashtags: string[];
  platform: string;
  format: string;
  body: string;
  rich_content?: { html?: string; json?: Record<string, unknown> };
  brief?: Record<string, string>;
  sources: EvidenceSource[];
  updated_at: string | null;
};

type BufferChannel = { id: string; display_name: string; service: string };

const PLATFORM_LIMITS: Record<string, number> = {
  linkedin: 3000,
  x: 280,
  threads: 500,
  instagram: 2200,
  facebook: 5000,
  bluesky: 300,
};

function textToHtml(text: string): string {
  const parts = (text || "").split(/\n\n+/).map((p) => p.trim()).filter(Boolean);
  if (parts.length === 0) return "<p></p>";
  return parts
    .map((p) => `<p>${p.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/\n/g, "<br />")}</p>`)
    .join("");
}

export default function ContentStudioPage() {
  const editorRef = useRef<RichTextEditorHandle>(null);
  const autosaveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [brands, setBrands] = useState<Brand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [ideas, setIdeas] = useState<StudioIdea[]>([]);
  const [activeId, setActiveId] = useState("");

  const [title, setTitle] = useState("");
  const [platform, setPlatform] = useState("linkedin");
  const [format, setFormat] = useState("linkedin_post");
  const [coreMessage, setCoreMessage] = useState("");
  const [angle, setAngle] = useState("");
  const [cta, setCta] = useState("");
  const [bodyText, setBodyText] = useState("");
  const [editorHtml, setEditorHtml] = useState("<p></p>");
  const [richJson, setRichJson] = useState<Record<string, unknown>>({});

  const [channels, setChannels] = useState<BufferChannel[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState("");
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [aiProposal, setAiProposal] = useState<{ text: string; summary: string } | null>(null);
  const [aiTone, setAiTone] = useState("conversational");
  const [aiBusy, setAiBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");

  const activeIdea = ideas.find((i) => i.id === activeId) || null;

  function hydrateIdea(idea: StudioIdea) {
    setActiveId(idea.id);
    setTitle(idea.title);
    setPlatform(idea.platform || "linkedin");
    setFormat(idea.format || "linkedin_post");
    setCoreMessage(idea.core_message || "");
    setAngle(idea.angle || "");
    setCta(idea.cta || "");
    setBodyText(idea.body || "");
    const html = idea.rich_content?.html || textToHtml(idea.body || "");
    setEditorHtml(html);
    setRichJson(idea.rich_content?.json || {});
    setAiProposal(null);
    setSaveState("idle");
  }

  async function loadBrandIdeas(id: string) {
    if (!id) return;
    const data = await api<{ ideas: StudioIdea[] }>(`/api/v1/ideas?brand_id=${encodeURIComponent(id)}`);
    setIdeas(data.ideas);
    if (data.ideas.length > 0) {
      hydrateIdea(data.ideas[0]);
    } else {
      setActiveId("");
    }
  }

  useEffect(() => {
    Promise.all([
      api<{ brands: Brand[] }>("/api/v1/brands"),
      api<{ connected: boolean; channels: BufferChannel[] }>("/api/v1/buffer/status").catch(() => ({
        connected: false,
        channels: [],
      })),
    ])
      .then(async ([bData, bufData]) => {
        setBrands(bData.brands);
        if (bufData.connected && bufData.channels.length > 0) {
          setChannels(bufData.channels);
          setSelectedChannelId(bufData.channels[0].id);
        }
        const id = bData.brands[0]?.id || "";
        setBrandId(id);
        await loadBrandIdeas(id);
      })
      .catch((err: Error) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function saveDraft(explicit = false, overrides?: { html?: string; text?: string; json?: Record<string, unknown> }) {
    if (!activeIdea) return;
    setSaveState("saving");
    setError("");
    const nextText = overrides?.text ?? bodyText;
    const nextHtml = overrides?.html ?? editorHtml;
    const nextJson = overrides?.json ?? richJson;
    try {
      const updated = await api<StudioIdea>(`/api/v1/ideas/${activeIdea.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title,
          platform,
          format,
          core_message: coreMessage,
          angle,
          cta,
          body: nextText,
          rich_content: { html: nextHtml, json: nextJson },
        }),
      });
      setIdeas((prev) => prev.map((i) => (i.id === updated.id ? updated : i)));
      setSaveState("saved");
      if (explicit) setStatusMsg("Draft saved.");
    } catch (err) {
      setSaveState("error");
      setError(err instanceof Error ? err.message : "Could not save draft.");
    }
  }

  function handleEditorChange(payload: { html: string; text: string; json: Record<string, unknown> }) {
    setEditorHtml(payload.html);
    setBodyText(payload.text);
    setRichJson(payload.json);
    setSaveState("idle");
    if (autosaveTimer.current) clearTimeout(autosaveTimer.current);
    autosaveTimer.current = setTimeout(() => {
      void saveDraft(false, payload);
    }, 1800);
  }

  async function runAiEdit(action: string) {
    if (!activeIdea) return;
    setAiBusy(true);
    setError("");
    try {
      const res = await api<{ proposed_text: string; summary: string }>(`/api/v1/ideas/${activeIdea.id}/ai-edit`, {
        method: "POST",
        body: JSON.stringify({ action, text: bodyText, tone: aiTone }),
      });
      setAiProposal({ text: res.proposed_text, summary: res.summary });
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI edit failed.");
    } finally {
      setAiBusy(false);
    }
  }

  async function duplicateCurrent() {
    if (!activeIdea) return;
    try {
      const copy = await api<StudioIdea>(`/api/v1/ideas/${activeIdea.id}/duplicate`, { method: "POST" });
      setIdeas((prev) => [copy, ...prev]);
      hydrateIdea(copy);
      setStatusMsg("Draft duplicated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not duplicate draft.");
    }
  }

  async function approveDraft() {
    if (!activeIdea) return;
    await saveDraft(false);
    try {
      const updated = await api<StudioIdea>(`/api/v1/ideas/${activeIdea.id}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision: "approved", note: "Approved in Content Studio" }),
      });
      setIdeas((prev) => prev.map((i) => (i.id === updated.id ? updated : i)));
      setStatusMsg("Draft approved for publishing or export.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not approve draft.");
    }
  }

  async function sendToBuffer() {
    if (!activeIdea || !selectedChannelId) return;
    setError("");
    setStatusMsg("");
    try {
      await api(`/api/v1/buffer/ideas/${activeIdea.id}/send`, {
        method: "POST",
        body: JSON.stringify({ channel_id: selectedChannelId, action: "draft" }),
      });
      setStatusMsg("Saved as a Buffer draft.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send to Buffer. Your draft is preserved here.");
    }
  }

  const limit = PLATFORM_LIMITS[platform] || 3000;

  return (
    <Shell title="Content Studio">
      {error ? <p className="error" role="alert">{error}</p> : null}
      {statusMsg ? <p className="ok" role="status">{statusMsg}</p> : null}

      <div className="row" style={{ justifyContent: "space-between", marginBottom: 14 }}>
        <div className="row" style={{ flex: 1 }}>
          <select
            aria-label="Select brand"
            value={brandId}
            onChange={(e) => {
              setBrandId(e.target.value);
              void loadBrandIdeas(e.target.value);
            }}
            style={{ maxWidth: 260 }}
          >
            {brands.map((b) => (
              <option key={b.id} value={b.id}>{b.name}</option>
            ))}
          </select>
          <select
            aria-label="Select draft"
            value={activeId}
            onChange={(e) => {
              const found = ideas.find((i) => i.id === e.target.value);
              if (found) hydrateIdea(found);
            }}
            style={{ flex: 1, maxWidth: 420 }}
          >
            {ideas.length === 0 ? <option value="">No drafts yet — create one from Opportunities</option> : null}
            {ideas.map((i) => (
              <option key={i.id} value={i.id}>{i.title} ({i.status})</option>
            ))}
          </select>
        </div>
        <div className="row">
          <span className="pill">
            {saveState === "saving" ? "Saving…" : saveState === "saved" ? "Saved ✓" : saveState === "error" ? "Save failed" : activeIdea?.status || "—"}
          </span>
          {activeIdea ? (
            <button type="button" className="ghost" onClick={duplicateCurrent}>
              Duplicate
            </button>
          ) : null}
        </div>
      </div>

      {!activeIdea ? (
        <section className="card stack">
          <h2>No drafts in this brand workspace yet</h2>
          <p className="muted">
            Start from <Link href="/opportunities"><strong>Missing Conversations / Opportunities</strong></Link> to turn an
            evidence-backed opportunity into a structured brief and draft.
          </p>
        </section>
      ) : (
        <div className="grid two">
          <section className="card stack">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h2>Draft &amp; Rich-Text Editor</h2>
              {activeIdea.opportunity_id ? (
                <Link href="/opportunities" className="ghost">
                  Back to Opportunity
                </Link>
              ) : null}
            </div>

            <div className="grid two">
              <div>
                <label htmlFor="studio-title">Draft title</label>
                <input id="studio-title" value={title} onChange={(e) => setTitle(e.target.value)} />
              </div>
              <div className="row">
                <div style={{ flex: 1 }}>
                  <label htmlFor="studio-platform">Platform</label>
                  <select id="studio-platform" value={platform} onChange={(e) => setPlatform(e.target.value)}>
                    <option value="linkedin">LinkedIn</option>
                    <option value="x">X</option>
                    <option value="threads">Threads</option>
                    <option value="instagram">Instagram</option>
                    <option value="facebook">Facebook</option>
                    <option value="bluesky">Bluesky</option>
                  </select>
                </div>
                <div style={{ flex: 1 }}>
                  <label htmlFor="studio-format">Format</label>
                  <select id="studio-format" value={format} onChange={(e) => setFormat(e.target.value)}>
                    <option value="linkedin_post">LinkedIn post</option>
                    <option value="x_post">X post</option>
                    <option value="x_thread">X thread</option>
                    <option value="instagram_caption">Instagram caption</option>
                    <option value="facebook_post">Facebook post</option>
                    <option value="blog_outline">Blog outline</option>
                    <option value="blog_article">Blog article</option>
                    <option value="video_script">Short video script</option>
                    <option value="newsletter">Email newsletter</option>
                  </select>
                </div>
              </div>
            </div>

            <RichTextEditor
              ref={editorRef}
              initialHtml={editorHtml}
              onChange={handleEditorChange}
            />

            <div className="row" style={{ justifyContent: "space-between" }}>
              <span className={bodyText.length > limit ? "error" : "muted"} style={{ fontSize: "0.88rem" }}>
                {bodyText.length} / {limit} chars ({platform})
              </span>
              <div className="row">
                <button type="button" className="ghost" disabled={aiBusy} onClick={() => runAiEdit("improve_clarity")}>
                  Improve clarity
                </button>
                <button type="button" className="ghost" disabled={aiBusy} onClick={() => runAiEdit("shorten")}>
                  Shorten
                </button>
                <button type="button" className="ghost" disabled={aiBusy} onClick={() => runAiEdit("expand")}>
                  Expand
                </button>
                <select value={aiTone} onChange={(e) => setAiTone(e.target.value)} style={{ width: "auto" }}>
                  <option value="conversational">Conversational</option>
                  <option value="professional">Professional</option>
                  <option value="educational">Educational</option>
                  <option value="bold">Direct / Bold</option>
                </select>
                <button type="button" className="ghost" disabled={aiBusy} onClick={() => runAiEdit("change_tone")}>
                  Apply tone
                </button>
              </div>
            </div>

            {aiProposal ? (
              <div className="setup-preview stack" style={{ borderColor: "var(--color-accent)" }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>AI Proposed Revision (review before applying)</strong>
                  <span className="muted" style={{ fontSize: "0.85rem" }}>{aiProposal.summary}</span>
                </div>
                <p style={{ whiteSpace: "pre-wrap" }}>{aiProposal.text}</p>
                <div className="actions">
                  <button
                    type="button"
                    className="primary"
                    onClick={() => {
                      const html = textToHtml(aiProposal.text);
                      editorRef.current?.setHtml(html);
                      setAiProposal(null);
                    }}
                  >
                    Apply to editor
                  </button>
                  <button type="button" className="ghost" onClick={() => setAiProposal(null)}>
                    Discard
                  </button>
                </div>
              </div>
            ) : null}

            <div className="actions">
              <button type="button" className="ghost" onClick={() => saveDraft(true)}>
                Save draft
              </button>
              <button type="button" className="primary" onClick={approveDraft}>
                Approve draft
              </button>
              <button
                type="button"
                className="ghost"
                onClick={async () => {
                  await navigator.clipboard.writeText(bodyText);
                  setStatusMsg("Copied plain text to clipboard.");
                }}
              >
                Copy text
              </button>
              {channels.length > 0 ? (
                <>
                  <select value={selectedChannelId} onChange={(e) => setSelectedChannelId(e.target.value)} style={{ width: "auto" }}>
                    {channels.map((ch) => (
                      <option key={ch.id} value={ch.id}>{ch.display_name} ({ch.service})</option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="primary"
                    disabled={activeIdea.status !== "approved"}
                    onClick={sendToBuffer}
                    title={activeIdea.status !== "approved" ? "Approve the draft before sending to Buffer" : "Save as Buffer draft"}
                  >
                    Send to Buffer
                  </button>
                </>
              ) : (
                <Link href="/buffer" className="ghost">
                  Connect Buffer (optional)
                </Link>
              )}
            </div>
          </section>

          <aside className="stack">
            <section className="card stack">
              <h2>Content Brief</h2>
              <div>
                <label htmlFor="brief-message">Main message</label>
                <textarea id="brief-message" value={coreMessage} onChange={(e) => setCoreMessage(e.target.value)} style={{ minHeight: 70 }} />
              </div>
              <div>
                <label htmlFor="brief-angle">Recommended angle</label>
                <input id="brief-angle" value={angle} onChange={(e) => setAngle(e.target.value)} />
              </div>
              <div>
                <label htmlFor="brief-cta">Call to action</label>
                <input id="brief-cta" value={cta} onChange={(e) => setCta(e.target.value)} />
              </div>
              {activeIdea.talking_points.length > 0 ? (
                <div>
                  <label>Key talking points</label>
                  <ol style={{ margin: 0, paddingLeft: 18 }}>
                    {activeIdea.talking_points.map((pt, idx) => <li key={idx}>{pt}</li>)}
                  </ol>
                </div>
              ) : null}
            </section>

            <section className="card stack">
              <h2>Source Evidence Panel</h2>
              <p className="muted" style={{ margin: 0, fontSize: "0.9rem" }}>
                Inspect original sources or insert a verified hyperlink into your draft without losing edits.
              </p>
              <SourceReferenceList
                sources={activeIdea.sources || []}
                onInsertLink={(url, label) => editorRef.current?.insertLink(url, label)}
              />
            </section>
          </aside>
        </div>
      )}
    </Shell>
  );
}
