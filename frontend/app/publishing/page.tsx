"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type Channel = { id: string; display_name: string; service: string; is_queue_paused?: boolean };
type BufferPost = {
  id: string;
  text: string;
  status: string;
  due_at: string | null;
  channel_name: string;
  platform: string;
};
type PubJob = {
  id: string;
  provider: string;
  idea_id: string | null;
  action: string;
  status: string;
  provider_post_id: string | null;
  scheduled_at: string | null;
  error: string | null;
  created_at: string | null;
};
type ApprovedIdea = { id: string; title: string; platform: string; body: string; status: string };

export default function PublishingPage() {
  const [connected, setConnected] = useState(false);
  const [channels, setChannels] = useState<Channel[]>([]);
  const [posts, setPosts] = useState<BufferPost[]>([]);
  const [jobs, setJobs] = useState<PubJob[]>([]);
  const [approvedIdeas, setApprovedIdeas] = useState<ApprovedIdea[]>([]);

  const [ideaId, setIdeaId] = useState("");
  const [channelId, setChannelId] = useState("");
  const [action, setAction] = useState<"draft" | "schedule">("draft");
  const [dueAt, setDueAt] = useState("");
  const [confirmPublish, setConfirmPublish] = useState(false);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [pub, ideasData] = await Promise.all([
        api<{
          connected: boolean;
          channels: Channel[];
          posts: BufferPost[];
          posts_error: string | null;
          jobs: PubJob[];
        }>("/api/v1/integrations/buffer/publishing"),
        api<{ ideas: ApprovedIdea[] }>("/api/v1/ideas?status=approved"),
      ]);
      setConnected(pub.connected);
      setChannels(pub.channels);
      setPosts(pub.posts);
      setJobs(pub.jobs);
      if (pub.posts_error) setError(pub.posts_error);
      setApprovedIdeas(ideasData.ideas);
      if (!ideaId && ideasData.ideas[0]) setIdeaId(ideasData.ideas[0].id);
      if (!channelId && pub.channels[0]) setChannelId(pub.channels[0].id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load publishing data.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function submitSchedule(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const res = await api<{ status: string; provider_post_id: string }>("/api/v1/integrations/buffer/schedule", {
        method: "POST",
        body: JSON.stringify({
          idea_id: ideaId,
          channel_id: channelId,
          action,
          due_at: dueAt ? new Date(dueAt).toISOString() : null,
          confirm_publish: confirmPublish,
        }),
      });
      setMessage(`Buffer confirmed ${res.status} (post ID: ${res.provider_post_id}).`);
      setConfirmPublish(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send to Buffer.");
    } finally {
      setBusy(false);
    }
  }

  async function cancelPost(postId: string) {
    if (!confirm("Cancel this scheduled post in Buffer?")) return;
    setBusy(true);
    setError("");
    try {
      await api(`/api/v1/integrations/buffer/cancel/${encodeURIComponent(postId)}`, { method: "POST" });
      setMessage("Post cancelled in Buffer.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cancel post.");
    } finally {
      setBusy(false);
    }
  }

  const selectedChannel = channels.find((c) => c.id === channelId);

  return (
    <Shell title="Publishing">
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="ok" role="status">{message}</p> : null}

      {!loading && !connected ? (
        <section className="card stack">
          <h2>Connect a publishing platform</h2>
          <p className="muted">
            Buffer is not connected in this workspace yet. Connect Buffer on the Integrations page to view channels,
            queues, and schedule approved drafts.
          </p>
          <div className="actions">
            <Link href="/integrations" className="primary">Go to Integrations</Link>
          </div>
        </section>
      ) : (
        <div className="grid two">
          <section className="card stack">
            <h2>Send Approved Draft to Buffer</h2>
            {approvedIdeas.length === 0 ? (
              <p className="muted">
                No approved drafts yet. Approve a draft in <Link href="/content"><strong>Content Studio</strong></Link> first.
              </p>
            ) : (
              <form onSubmit={submitSchedule} className="stack">
                <label htmlFor="pub-idea">Approved draft</label>
                <select id="pub-idea" value={ideaId} onChange={(e) => setIdeaId(e.target.value)}>
                  {approvedIdeas.map((i) => (
                    <option key={i.id} value={i.id}>{i.title} ({i.platform})</option>
                  ))}
                </select>

                <label htmlFor="pub-channel">Destination channel</label>
                <select id="pub-channel" value={channelId} onChange={(e) => setChannelId(e.target.value)}>
                  {channels.map((c) => (
                    <option key={c.id} value={c.id}>{c.display_name} ({c.service})</option>
                  ))}
                </select>

                <label htmlFor="pub-action">Action</label>
                <select id="pub-action" value={action} onChange={(e) => setAction(e.target.value as "draft" | "schedule")}>
                  <option value="draft">Save as Buffer Draft</option>
                  <option value="schedule">Schedule / Add to Buffer Queue</option>
                </select>

                {action === "schedule" ? (
                  <>
                    <label htmlFor="pub-due">Schedule time (optional — leave empty for next queue slot)</label>
                    <input id="pub-due" type="datetime-local" value={dueAt} onChange={(e) => setDueAt(e.target.value)} />
                    <label className="checkbox-label">
                      <input
                        type="checkbox"
                        checked={confirmPublish}
                        onChange={(e) => setConfirmPublish(e.target.checked)}
                      />
                      <span>
                        Confirm scheduling to <strong>{selectedChannel?.display_name || "selected channel"}</strong>
                        {dueAt ? ` at ${new Date(dueAt).toLocaleString()}` : " in the Buffer queue"}
                      </span>
                    </label>
                  </>
                ) : null}

                <button
                  type="submit"
                  className="primary"
                  disabled={busy || !ideaId || !channelId || (action === "schedule" && !confirmPublish)}
                >
                  {busy ? "Sending…" : action === "draft" ? "Save as Buffer Draft" : "Schedule in Buffer"}
                </button>
              </form>
            )}

            <div className="setup-preview stack">
              <label style={{ marginTop: 0 }}>Connected Channels ({channels.length})</label>
              {channels.map((c) => (
                <div key={c.id} className="row" style={{ justifyContent: "space-between" }}>
                  <span><strong>{c.display_name}</strong> ({c.service})</span>
                  <span className="pill">{c.is_queue_paused ? "Paused" : "Active"}</span>
                </div>
              ))}
            </div>
          </section>

          <section className="card stack">
            <h2>Queue, Scheduled Posts &amp; History</h2>
            {posts.length === 0 ? (
              <p className="muted">No scheduled or draft posts returned from Buffer.</p>
            ) : (
              posts.map((p) => (
                <article key={p.id} className="pillar-card stack">
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span className="pill">{p.platform} · {p.channel_name} · {p.status}</span>
                    {p.status === "scheduled" ? (
                      <button type="button" className="warn" style={{ padding: "2px 10px", fontSize: "0.82rem" }} onClick={() => cancelPost(p.id)}>
                        Cancel
                      </button>
                    ) : null}
                  </div>
                  <p style={{ margin: 0 }}>{p.text.slice(0, 180)}{p.text.length > 180 ? "…" : ""}</p>
                  {p.due_at ? <span className="muted" style={{ fontSize: "0.82rem" }}>Scheduled: {new Date(p.due_at).toLocaleString()}</span> : null}
                </article>
              ))
            )}

            {jobs.length > 0 ? (
              <div className="setup-preview stack">
                <label style={{ marginTop: 0 }}>Publishing Audit Log</label>
                {jobs.slice(0, 8).map((j) => (
                  <p key={j.id} className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                    {j.action} → <strong>{j.status}</strong>
                    {j.provider_post_id ? ` (ID: ${j.provider_post_id})` : ""}
                    {j.error ? ` · Error: ${j.error}` : ""}
                  </p>
                ))}
              </div>
            ) : null}
          </section>
        </div>
      )}
    </Shell>
  );
}
