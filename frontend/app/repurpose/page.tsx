"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type BufferChannel = { id: string; display_name: string; service: string };
type BufferStatus = { connected: boolean; channels: BufferChannel[] };

type BufferPost = {
  id: string;
  text: string;
  status: string;
  channel_id: string | null;
  channel_name: string;
  platform: string;
  published_at: string | null;
  media: { id?: string; mime_type?: string; source?: string; thumbnail?: string }[];
  engagement: Record<string, unknown> | null;
};

type VoiceProfile = {
  id: string;
  profile_description: string;
  tone_characteristics: Record<string, string>;
  writing_patterns: Record<string, string>;
  vocabulary_preferences: Record<string, unknown>;
  sample_references: string[];
  sample_count: number;
  confidence_level: string;
  profile_version: number;
};

type Variant = {
  id: string;
  platform: "linkedin" | "x" | "threads" | "bluesky";
  channel_id: string | null;
  generated_content: string;
  edited_content: string | null;
  effective_content: string;
  character_count: number;
  thread_posts: string[];
  evaluation: {
    dimensions?: Record<string, string>;
    cliches_found?: string[];
    unsupported_numbers?: string[];
    within_character_limit?: boolean;
    character_limit?: number;
    suggestions?: string[];
    note?: string;
  };
  tone_override: string | null;
  version: number;
  approval_status: string;
  buffer_submission_id: string | null;
  submission_status: string;
  submission_error: string | null;
};

type RepurposeSession = {
  id: string;
  source_type: string;
  source_platform: string;
  source_channel_name: string;
  source_published_at: string | null;
  original_content: string;
  source_media: { id?: string; mime_type?: string; source?: string; thumbnail?: string }[];
  source_engagement: Record<string, unknown> | null;
  selected_platforms: string[];
  analysis: {
    main_topic?: string;
    central_message?: string;
    intended_audience?: string;
    main_takeaway?: string;
    supporting_points?: string[];
    cta?: string;
    writing_tone?: string;
    content_structure?: string;
    facts_and_claims?: string[];
    analysis_note?: string | null;
  };
  status: string;
  variants: Variant[];
  created_at: string;
};

const ALL_PLATFORMS: ("linkedin" | "x" | "threads" | "bluesky")[] = ["linkedin", "x", "threads", "bluesky"];
const LIMITS: Record<string, number> = { linkedin: 3000, x: 280, threads: 500, bluesky: 300 };

function normalizeService(service: string): string {
  const s = service.toLowerCase();
  return s === "twitter" ? "x" : s;
}

export default function RepurposePage() {
  const [bufferStatus, setBufferStatus] = useState<BufferStatus | null>(null);
  const [posts, setPosts] = useState<BufferPost[]>([]);
  const [sessions, setSessions] = useState<RepurposeSession[]>([]);
  const [activeSession, setActiveSession] = useState<RepurposeSession | null>(null);
  const [voice, setVoice] = useState<VoiceProfile | null>(null);

  const [sourceMode, setSourceMode] = useState<"buffer" | "manual">("buffer");
  const [statusFilter, setStatusFilter] = useState("sent,scheduled,draft");
  const [platformFilter, setPlatformFilter] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedPost, setSelectedPost] = useState<BufferPost | null>(null);
  const [manualText, setManualText] = useState("");
  const [manualPlatform, setManualPlatform] = useState("linkedin");

  const [selectedPlatforms, setSelectedPlatforms] = useState<string[]>(["linkedin", "x"]);
  const [voiceSamplesText, setVoiceSamplesText] = useState("");
  const [showVoiceEditor, setShowVoiceEditor] = useState(false);

  const [draftEdits, setDraftEdits] = useState<Record<string, string>>({});
  const [toneOverrides, setToneOverrides] = useState<Record<string, string>>({});
  const [submitAction, setSubmitAction] = useState<"schedule" | "draft">("schedule");

  const [busy, setBusy] = useState(false);
  const [loadingPosts, setLoadingPosts] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const connectedPlatforms = useMemo(() => {
    const set = new Set<string>();
    for (const ch of bufferStatus?.channels || []) {
      const p = normalizeService(ch.service);
      if (ALL_PLATFORMS.includes(p as "linkedin")) set.add(p);
    }
    return ALL_PLATFORMS.filter((p) => set.size === 0 || set.has(p));
  }, [bufferStatus]);

  async function loadInitial() {
    const [buf, sessData, voiceData] = await Promise.all([
      api<BufferStatus>("/api/v1/buffer/status"),
      api<{ sessions: RepurposeSession[] }>("/api/v1/repurpose/sessions"),
      api<VoiceProfile>("/api/v1/repurpose/voice-profile"),
    ]);
    setBufferStatus(buf);
    setSessions(sessData.sessions);
    setVoice(voiceData);
    if (sessData.sessions[0]) {
      setActiveSession(sessData.sessions[0]);
      syncDraftEdits(sessData.sessions[0]);
    }
    if (buf.connected) {
      await loadBufferPosts(statusFilter, platformFilter, searchQuery);
    } else {
      setSourceMode("manual");
    }
  }

  function syncDraftEdits(session: RepurposeSession) {
    const next: Record<string, string> = {};
    for (const v of session.variants) {
      next[v.id] = v.effective_content;
    }
    setDraftEdits(next);
  }

  async function loadBufferPosts(statusVal = statusFilter, platVal = platformFilter, searchVal = searchQuery) {
    setLoadingPosts(true);
    try {
      const qs = new URLSearchParams({ status: statusVal, limit: "40" });
      if (platVal) qs.set("platform", platVal);
      if (searchVal.trim()) qs.set("search", searchVal.trim());
      const data = await api<{ posts: BufferPost[] }>(`/api/v1/repurpose/buffer-posts?${qs.toString()}`);
      setPosts(data.posts);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load Buffer posts.");
    } finally {
      setLoadingPosts(false);
    }
  }

  useEffect(() => {
    loadInitial().catch((err: Error) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function togglePlatform(platform: string) {
    setSelectedPlatforms((prev) =>
      prev.includes(platform) ? prev.filter((p) => p !== platform) : [...prev, platform]
    );
  }

  async function startAnalysis(event: FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    const content = sourceMode === "buffer" ? selectedPost?.text || "" : manualText.trim();
    if (!content) {
      setError("Select a Buffer post or paste content to repurpose.");
      return;
    }
    if (selectedPlatforms.length === 0) {
      setError("Select at least one destination platform.");
      return;
    }
    setBusy(true);
    try {
      const created = await api<RepurposeSession>("/api/v1/repurpose/sessions", {
        method: "POST",
        body: JSON.stringify({
          source_type: sourceMode,
          source_buffer_post_id: sourceMode === "buffer" ? selectedPost?.id : null,
          source_channel_id: sourceMode === "buffer" ? selectedPost?.channel_id : null,
          source_platform: sourceMode === "buffer" ? selectedPost?.platform || "" : manualPlatform,
          source_channel_name: sourceMode === "buffer" ? selectedPost?.channel_name || "" : "Manual input",
          source_published_at: sourceMode === "buffer" ? selectedPost?.published_at : null,
          original_content: content,
          source_media: sourceMode === "buffer" ? selectedPost?.media || [] : [],
          source_engagement: sourceMode === "buffer" ? selectedPost?.engagement || null : null,
          selected_platforms: selectedPlatforms,
        }),
      });
      setActiveSession(created);
      setSessions((prev) => [created, ...prev]);
      setMessage("Source post analysed. Review the structured breakdown and generate platform versions.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Analysis failed.");
    } finally {
      setBusy(false);
    }
  }

  async function generateVariants() {
    if (!activeSession) return;
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const updated = await api<RepurposeSession>(`/api/v1/repurpose/sessions/${activeSession.id}/generate`, {
        method: "POST",
        body: JSON.stringify({ selected_platforms: selectedPlatforms.length ? selectedPlatforms : activeSession.selected_platforms }),
      });
      setActiveSession(updated);
      syncDraftEdits(updated);
      setMessage("Platform-native versions generated and evaluated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Generation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function saveVariantEdit(variant: Variant) {
    if (!activeSession) return;
    setError("");
    setBusy(true);
    try {
      const updated = await api<Variant>(`/api/v1/repurpose/sessions/${activeSession.id}/variants/${variant.id}`, {
        method: "PATCH",
        body: JSON.stringify({ content: draftEdits[variant.id] ?? variant.effective_content }),
      });
      setActiveSession((prev) =>
        prev ? { ...prev, variants: prev.variants.map((v) => (v.id === updated.id ? updated : v)) } : prev
      );
      setMessage(`Saved edits for ${variant.platform}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save edit.");
    } finally {
      setBusy(false);
    }
  }

  async function regenerateVariant(variant: Variant) {
    if (!activeSession) return;
    setError("");
    setBusy(true);
    try {
      const updated = await api<Variant>(
        `/api/v1/repurpose/sessions/${activeSession.id}/variants/${variant.id}/regenerate`,
        {
          method: "POST",
          body: JSON.stringify({ tone_override: toneOverrides[variant.id] || null }),
        }
      );
      setActiveSession((prev) =>
        prev ? { ...prev, variants: prev.variants.map((v) => (v.id === updated.id ? updated : v)) } : prev
      );
      setDraftEdits((prev) => ({ ...prev, [updated.id]: updated.effective_content }));
      setMessage(`Regenerated ${variant.platform} version.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Regeneration failed.");
    } finally {
      setBusy(false);
    }
  }

  async function toggleApprove(variant: Variant) {
    if (!activeSession) return;
    setError("");
    const nextApproved = variant.approval_status !== "approved";
    const updated = await api<Variant>(
      `/api/v1/repurpose/sessions/${activeSession.id}/variants/${variant.id}/approve`,
      { method: "POST", body: JSON.stringify({ approved: nextApproved }) }
    );
    setActiveSession((prev) =>
      prev
        ? {
            ...prev,
            status: nextApproved ? "approved" : prev.status,
            variants: prev.variants.map((v) => (v.id === updated.id ? updated : v)),
          }
        : prev
    );
  }

  async function approveAll() {
    if (!activeSession) return;
    setError("");
    const updated = await api<RepurposeSession>(`/api/v1/repurpose/sessions/${activeSession.id}/approve-all`, {
      method: "POST",
    });
    setActiveSession(updated);
    setMessage("All platform versions approved.");
  }

  async function submitToBuffer(variantIds?: string[]) {
    if (!activeSession) return;
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const updated = await api<RepurposeSession>(`/api/v1/repurpose/sessions/${activeSession.id}/submit`, {
        method: "POST",
        body: JSON.stringify({
          variant_ids: variantIds || null,
          action: submitAction,
          confirm_schedule: submitAction === "schedule",
        }),
      });
      setActiveSession(updated);
      setMessage(
        updated.status === "completed"
          ? "Approved versions sent to Buffer."
          : updated.status === "partial_failure"
          ? "Some platforms succeeded and others failed. Review errors and retry failed items."
          : "Buffer submission failed. Check errors below."
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Buffer submission failed.");
    } finally {
      setBusy(false);
    }
  }

  async function rebuildVoice() {
    setError("");
    setBusy(true);
    try {
      const samples = voiceSamplesText
        .split("\n---\n")
        .map((s) => s.trim())
        .filter(Boolean);
      const updated = await api<VoiceProfile>("/api/v1/repurpose/voice-profile/rebuild", {
        method: "POST",
        body: JSON.stringify({ samples, use_buffer_history: true }),
      });
      setVoice(updated);
      setShowVoiceEditor(false);
      setMessage("Writing voice profile updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update voice profile.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Shell title="Repurpose Content">
      {error ? <p className="error">{error}</p> : null}
      {message ? <p className="ok">{message}</p> : null}

      <div className="grid two">
        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>1. Choose source post</h2>
            <div className="row">
              <button
                type="button"
                className={sourceMode === "buffer" ? "primary" : "ghost"}
                onClick={() => setSourceMode("buffer")}
                disabled={!bufferStatus?.connected}
              >
                From Buffer
              </button>
              <button
                type="button"
                className={sourceMode === "manual" ? "primary" : "ghost"}
                onClick={() => setSourceMode("manual")}
              >
                Manual input
              </button>
            </div>
          </div>

          {sourceMode === "buffer" && bufferStatus?.connected ? (
            <div className="stack">
              <div className="row">
                <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} style={{ flex: 1 }}>
                  <option value="sent,scheduled,draft">All (Published, Scheduled, Drafts)</option>
                  <option value="sent">Published</option>
                  <option value="scheduled">Scheduled</option>
                  <option value="draft">Drafts</option>
                </select>
                <select value={platformFilter} onChange={(e) => setPlatformFilter(e.target.value)} style={{ flex: 1 }}>
                  <option value="">All platforms</option>
                  {ALL_PLATFORMS.map((p) => (
                    <option key={p} value={p}>{p}</option>
                  ))}
                </select>
              </div>
              <div className="row">
                <input
                  placeholder="Search posts…"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  style={{ flex: 1 }}
                />
                <button
                  type="button"
                  className="ghost"
                  disabled={loadingPosts}
                  onClick={() => loadBufferPosts(statusFilter, platformFilter, searchQuery)}
                >
                  {loadingPosts ? "Loading…" : "Filter"}
                </button>
              </div>
              <div className="stack" style={{ maxHeight: 280, overflowY: "auto" }}>
                {posts.length === 0 ? (
                  <p className="muted">No Buffer posts matched. Try another filter or switch to Manual input.</p>
                ) : null}
                {posts.map((post) => (
                  <button
                    key={post.id}
                    type="button"
                    onClick={() => setSelectedPost(post)}
                    className="card"
                    style={{
                      textAlign: "left",
                      borderColor: selectedPost?.id === post.id ? "var(--color-accent)" : undefined,
                    }}
                  >
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <span className="pill">{post.platform} · {post.channel_name}</span>
                      <span className="muted">{post.status}{post.published_at ? ` · ${new Date(post.published_at).toLocaleDateString()}` : ""}</span>
                    </div>
                    <p style={{ marginTop: 6 }}>{post.text.slice(0, 180)}{post.text.length > 180 ? "…" : ""}</p>
                    {post.media.length > 0 ? <p className="muted">Media attachments: {post.media.length}</p> : null}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="stack">
              <label htmlFor="manual-platform">Original platform</label>
              <select id="manual-platform" value={manualPlatform} onChange={(e) => setManualPlatform(e.target.value)}>
                {ALL_PLATFORMS.map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
              <label htmlFor="manual-text">Original post text</label>
              <textarea
                id="manual-text"
                placeholder="Paste your existing post here to repurpose it across platforms…"
                value={manualText}
                onChange={(e) => setManualText(e.target.value)}
              />
            </div>
          )}

          <form onSubmit={startAnalysis} className="stack">
            <label>Destination platforms</label>
            <div className="row">
              {connectedPlatforms.map((platform) => (
                <label key={platform} className="row" style={{ margin: 0, textTransform: "none" }}>
                  <input
                    type="checkbox"
                    checked={selectedPlatforms.includes(platform)}
                    onChange={() => togglePlatform(platform)}
                  />
                  <span>{platform}</span>
                </label>
              ))}
            </div>
            <div className="actions">
              <button className="primary" type="submit" disabled={busy}>
                {busy ? "Analysing…" : "Analyse post"}
              </button>
            </div>
          </form>
        </section>

        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>Writing Voice Profile</h2>
            <span className="pill">
              {voice?.confidence_level || "insufficient"} · {voice?.sample_count || 0} samples
            </span>
          </div>
          <p className="muted">{voice?.profile_description}</p>
          {voice?.tone_characteristics ? (
            <p className="muted">
              Tone: {voice.tone_characteristics.primary_tone || "conversational"} · Sentence length:{" "}
              {voice.writing_patterns?.sentence_length || "medium"}
            </p>
          ) : null}
          <div className="actions">
            <button type="button" className="ghost" onClick={() => setShowVoiceEditor((v) => !v)}>
              {showVoiceEditor ? "Close samples" : "Add writing samples / Rebuild"}
            </button>
          </div>
          {showVoiceEditor ? (
            <div className="stack">
              <label htmlFor="voice-samples">Writing samples (separate multiple samples with --- on its own line)</label>
              <textarea
                id="voice-samples"
                placeholder={"First sample post...\n---\nSecond sample post..."}
                value={voiceSamplesText}
                onChange={(e) => setVoiceSamplesText(e.target.value)}
              />
              <button type="button" className="primary" onClick={rebuildVoice} disabled={busy}>
                Rebuild voice profile
              </button>
            </div>
          ) : null}

          {sessions.length > 0 ? (
            <div className="stack" style={{ marginTop: 12 }}>
              <label>Recent repurposing sessions</label>
              <div className="row">
                {sessions.slice(0, 5).map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    className={activeSession?.id === s.id ? "primary" : "ghost"}
                    onClick={() => {
                      setActiveSession(s);
                      syncDraftEdits(s);
                    }}
                  >
                    {s.analysis?.main_topic?.slice(0, 24) || s.original_content.slice(0, 24)} · {s.status}
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      </div>

      {activeSession ? (
        <section className="card stack" style={{ marginTop: 16 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>2. AI Content Analysis</h2>
            <span className="pill">Status: {activeSession.status}</span>
          </div>
          <div className="grid two">
            <div>
              <p><strong>Topic:</strong> {activeSession.analysis?.main_topic}</p>
              <p><strong>Central message:</strong> {activeSession.analysis?.central_message}</p>
              <p><strong>Audience:</strong> {activeSession.analysis?.intended_audience}</p>
              <p><strong>Main takeaway:</strong> {activeSession.analysis?.main_takeaway}</p>
            </div>
            <div>
              <p><strong>Tone:</strong> {activeSession.analysis?.writing_tone}</p>
              <p><strong>Structure:</strong> {activeSession.analysis?.content_structure}</p>
              <p><strong>CTA:</strong> {activeSession.analysis?.cta || "None"}</p>
              {(activeSession.analysis?.facts_and_claims || []).length > 0 ? (
                <p><strong>Source facts & claims:</strong> {activeSession.analysis.facts_and_claims?.join(" | ")}</p>
              ) : null}
            </div>
          </div>
          <div className="actions">
            <button type="button" className="primary" onClick={generateVariants} disabled={busy}>
              {busy ? "Generating…" : "Generate platform versions"}
            </button>
          </div>
        </section>
      ) : null}

      {activeSession && activeSession.variants.length > 0 ? (
        <section className="stack" style={{ marginTop: 16 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>3. Review & Editing Workspace</h2>
            <div className="row">
              <button type="button" className="ghost" onClick={approveAll} disabled={busy}>
                Approve all
              </button>
              <select
                value={submitAction}
                onChange={(e) => setSubmitAction(e.target.value as "schedule" | "draft")}
                style={{ width: "auto" }}
              >
                <option value="schedule">Add to Buffer queue</option>
                <option value="draft">Save as Buffer draft</option>
              </select>
              <button
                type="button"
                className="primary"
                disabled={busy || !activeSession.variants.some((v) => v.approval_status === "approved")}
                onClick={() => submitToBuffer()}
              >
                Send approved to Buffer
              </button>
            </div>
          </div>

          <div className="card">
            <label>Original post ({activeSession.source_platform || "source"})</label>
            <p style={{ whiteSpace: "pre-wrap" }}>{activeSession.original_content}</p>
          </div>

          <div className="grid two">
            {activeSession.variants.map((variant) => {
              const currentText = draftEdits[variant.id] ?? variant.effective_content;
              const limit = LIMITS[variant.platform] || 3000;
              const overLimit = currentText.length > limit && !(variant.platform === "x" && variant.thread_posts.length > 1);
              return (
                <article key={variant.id} className="card stack">
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <div>
                      <strong style={{ textTransform: "uppercase" }}>{variant.platform}</strong>
                      <span className="pill" style={{ marginLeft: 8 }}>{variant.approval_status}</span>
                      <span className="pill">{variant.submission_status}</span>
                    </div>
                    <span className={overLimit ? "error" : "muted"}>
                      {currentText.length} / {limit} chars
                    </span>
                  </div>

                  <textarea
                    value={currentText}
                    onChange={(e) => setDraftEdits((prev) => ({ ...prev, [variant.id]: e.target.value }))}
                  />

                  {variant.platform === "x" && variant.thread_posts.length > 1 ? (
                    <div className="stack">
                      <label>X Thread Preview ({variant.thread_posts.length} posts)</label>
                      {variant.thread_posts.map((post, idx) => (
                        <p key={idx} className="muted" style={{ borderLeft: "2px solid var(--color-line)", paddingLeft: 8 }}>
                          {post} ({post.length}/280)
                        </p>
                      ))}
                    </div>
                  ) : null}

                  <div className="row">
                    <select
                      value={toneOverrides[variant.id] || ""}
                      onChange={(e) => setToneOverrides((prev) => ({ ...prev, [variant.id]: e.target.value }))}
                      style={{ flex: 1 }}
                    >
                      <option value="">Default voice</option>
                      <option value="concise">More concise</option>
                      <option value="conversational">More conversational</option>
                      <option value="bold">More direct / bold</option>
                      <option value="analytical">More analytical</option>
                    </select>
                    <button type="button" className="ghost" onClick={() => saveVariantEdit(variant)} disabled={busy}>
                      Save edit
                    </button>
                    <button type="button" className="ghost" onClick={() => regenerateVariant(variant)} disabled={busy}>
                      Regenerate
                    </button>
                    <button
                      type="button"
                      className={variant.approval_status === "approved" ? "primary" : "ghost"}
                      onClick={() => toggleApprove(variant)}
                      disabled={busy}
                    >
                      {variant.approval_status === "approved" ? "Approved ✓" : "Approve"}
                    </button>
                  </div>

                  {variant.evaluation?.suggestions && variant.evaluation.suggestions.length > 0 ? (
                    <div className="muted">
                      <strong>Quality checks:</strong> {variant.evaluation.suggestions.join(" · ")}
                    </div>
                  ) : (
                    <div className="ok">Quality checks passed (factual & platform fit).</div>
                  )}

                  {variant.submission_error ? (
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <p className="error">{variant.submission_error}</p>
                      <button
                        type="button"
                        className="warn"
                        disabled={busy || variant.approval_status !== "approved"}
                        onClick={() => submitToBuffer([variant.id])}
                      >
                        Retry
                      </button>
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        </section>
      ) : null}
    </Shell>
  );
}
