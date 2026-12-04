"use client";

import { FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import Shell from "@/components/Shell";
import LoadingScreen from "@/components/LoadingScreen";
import { api } from "@/lib/api";

type Status = {
  connected: boolean;
  status: string;
  auth_kind: string | null;
  account_email: string | null;
  last_error: string | null;
  has_api_key: boolean;
  api_key_preview: string | null;
  oauth_enabled: boolean;
  organizations: { id: string; name: string }[];
  channels: { id: string; display_name: string; service: string; brand_id: string | null }[];
};
type Brand = { id: string; name: string };
type Idea = { id: string; title: string; status: string; platform: string };
type Gap = { id: string; slot_at: string; platform: string; reason: string; idea_title: string | null; opportunity_topic: string | null };

function BufferScreen() {
  const params = useSearchParams();
  const [status, setStatus] = useState<Status | null>(null);
  const [brands, setBrands] = useState<Brand[]>([]);
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [gaps, setGaps] = useState<Gap[]>([]);
  const [gapNote, setGapNote] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [keyCopied, setKeyCopied] = useState(false);
  const [editingKey, setEditingKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ideaId, setIdeaId] = useState("");
  const [organizationId, setOrganizationId] = useState("");
  const [channelId, setChannelId] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function refresh() {
    const [buffer, brandData] = await Promise.all([
      api<Status>("/api/v1/buffer/status"),
      api<{ brands: Brand[] }>("/api/v1/brands"),
    ]);
    setStatus(buffer);
    setBrands(brandData.brands);
    setOrganizationId((current) => current || buffer.organizations[0]?.id || "");
    setChannelId((current) => current || buffer.channels[0]?.id || "");
    const brandId = brandData.brands[0]?.id;
    if (!brandId) return;
    const ideaData = await api<{ ideas: Idea[] }>(`/api/v1/ideas?brand_id=${brandId}&status=approved`);
    setIdeas(ideaData.ideas);
    setIdeaId((current) => current || ideaData.ideas[0]?.id || "");
    try {
      const gapData = await api<{ recommendations: Gap[]; note: string | null }>(`/api/v1/buffer/gaps?brand_id=${brandId}`);
      setGaps(gapData.recommendations);
      setGapNote(gapData.note || "");
    } catch (err) {
      setGapNote(err instanceof Error ? err.message : "");
    }
  }

  useEffect(() => {
    if (params.get("connected")) setMessage("Buffer account connected.");
    if (params.get("error")) setError(params.get("error") || "");
    refresh().catch((err: Error) => setError(err.message));
  }, [params]);

  async function saveKey(event: FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const method = editingKey ? "PATCH" : "POST";
      await api("/api/v1/buffer/api-key", { method, body: JSON.stringify({ api_key: apiKey }) });
      setApiKey("");
      setEditingKey(false);
      setMessage(editingKey ? "API key updated in database." : "API key saved to database.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save API key.");
    } finally {
      setBusy(false);
    }
  }

  async function deleteKey() {
    setError("");
    setMessage("");
    setBusy(true);
    try {
      await api("/api/v1/buffer/api-key", { method: "DELETE" });
      setApiKey("");
      setEditingKey(false);
      setMessage("API key deleted.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete API key.");
    } finally {
      setBusy(false);
    }
  }

  async function connectBuffer() {
    setError("");
    setMessage("");
    setBusy(true);
    try {
      await api("/api/v1/buffer/connect", { method: "POST" });
      setMessage("Connected to Buffer and channels synced.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Buffer rejected the key.");
      await refresh().catch(() => {});
    } finally {
      setBusy(false);
    }
  }

  async function disconnectBuffer() {
    setError("");
    setMessage("");
    setBusy(true);
    try {
      await api("/api/v1/buffer/disconnect", { method: "POST" });
      setMessage("Disconnected from Buffer.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not disconnect.");
    } finally {
      setBusy(false);
    }
  }

  async function oauth() {
    setError("");
    try {
      const data = await api<{ url: string }>("/api/v1/buffer/oauth/start", { method: "POST" });
      window.location.href = data.url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "OAuth is not configured.");
    }
  }

  async function assign(channel: string, brandId: string) {
    await api(`/api/v1/buffer/channels/${channel}`, { method: "PATCH", body: JSON.stringify({ brand_id: brandId || null }) });
    await refresh();
  }

  async function send(action: "idea" | "draft" | "schedule") {
    setError("");
    setMessage("");
    try {
      await api(`/api/v1/buffer/ideas/${ideaId}/send`, {
        method: "POST",
        body: JSON.stringify({
          action,
          organization_id: organizationId || null,
          channel_id: action === "idea" ? null : channelId,
          confirm_schedule: action === "schedule",
        }),
      });
      setMessage(action === "schedule" ? "Buffer queued the post." : "Sent to Buffer.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Buffer send failed.");
    }
  }

  return (
    <Shell title="Buffer">
      {error ? <p className="error">{error}</p> : null}
      {message ? <p className="ok">{message}</p> : null}
      <div className="grid two">
        <section className="card stack">
          <h2>{status?.connected ? "Connected" : "Not connected"}</h2>
          <p className="muted">
            {status?.account_email || "Tokens stay on the server."}
            {status?.auth_kind ? ` · ${status.auth_kind}` : ""}
          </p>
          {status?.last_error ? <p className="error">{status.last_error}</p> : null}
          {!status?.has_api_key || editingKey ? (
            <form onSubmit={saveKey}>
              {keyCopied ? <p className="ok key-copied" role="status">Copied</p> : null}
              <label htmlFor="key">Personal API key</label>
              <div className="key-input-row">
                <input
                  id="key"
                  type="password"
                  placeholder={editingKey ? "Enter new Buffer API key" : "Paste your Buffer API key"}
                  value={apiKey}
                  onChange={(event) => { setApiKey(event.target.value); setKeyCopied(false); }}
                  required
                />
                <button className="ghost copy-key" type="button" aria-label="Copy Buffer API key" title="Copy key" disabled={!apiKey} onClick={async () => {
                  try { await navigator.clipboard.writeText(apiKey); setKeyCopied(true); }
                  catch { setError("Could not copy the key. Check clipboard permissions."); }
                }}>▢</button>
              </div>
              <div className="actions">
                <button className="primary" type="submit" disabled={busy || !apiKey.trim()}>
                  {editingKey ? "Save changes" : "Save"}
                </button>
                {editingKey ? (
                  <button
                    className="ghost"
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setEditingKey(false);
                      setApiKey("");
                    }}
                  >
                    Cancel
                  </button>
                ) : null}
              </div>
            </form>
          ) : (
            <div className="stack">
              <div>
                <label>Personal API key</label>
                <p className="muted">{status.api_key_preview || "Saved"}</p>
              </div>
              <div className="actions">
                <button
                  className="ghost"
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setEditingKey(true);
                    setApiKey("");
                  }}
                >
                  Edit API key
                </button>
                <button className="warn" type="button" disabled={busy} onClick={deleteKey}>
                  Delete API key
                </button>
              </div>
            </div>
          )}
          <div className="actions">
            <button
              className="primary"
              type="button"
              onClick={connectBuffer}
              disabled={!status?.has_api_key || busy}
            >
              Connect
            </button>
            <button
              className="warn"
              type="button"
              onClick={disconnectBuffer}
              disabled={!status?.has_api_key || busy}
            >
              Disconnect
            </button>
            {status?.oauth_enabled ? (
              <button className="ghost" type="button" onClick={oauth} disabled={busy}>
                Connect with OAuth
              </button>
            ) : null}
          </div>
        </section>
        <section className="card stack">
          <h2>Send an approved idea</h2>
          <p className="muted">Scheduling asks Buffer to queue the post. Nothing publishes immediately.</p>
          <label htmlFor="idea">Approved idea</label>
          <select id="idea" value={ideaId} onChange={(event) => setIdeaId(event.target.value)}>
            {ideas.map((idea) => <option key={idea.id} value={idea.id}>{idea.title}</option>)}
          </select>
          <label htmlFor="org">Organization</label>
          <select id="org" value={organizationId} onChange={(event) => setOrganizationId(event.target.value)}>
            {status?.organizations.map((org) => <option key={org.id} value={org.id}>{org.name}</option>)}
          </select>
          <label htmlFor="channel">Channel</label>
          <select id="channel" value={channelId} onChange={(event) => setChannelId(event.target.value)}>
            {status?.channels.map((channel) => (
              <option key={channel.id} value={channel.id}>{channel.display_name} · {channel.service}</option>
            ))}
          </select>
          <div className="actions">
            <button className="ghost" type="button" disabled={!ideaId} onClick={() => send("idea")}>Save as idea</button>
            <button className="ghost" type="button" disabled={!ideaId || !channelId} onClick={() => send("draft")}>Save draft</button>
            <button className="primary" type="button" disabled={!ideaId || !channelId} onClick={() => send("schedule")}>Queue in Buffer</button>
          </div>
        </section>
      </div>
      <section className="card stack" style={{ marginTop: 16 }}>
        <h2>Channels</h2>
        {status?.channels.map((channel) => (
          <div key={channel.id} className="row">
            <strong>{channel.display_name}</strong>
            <span className="muted">{channel.service}</span>
            <select value={channel.brand_id || ""} onChange={(event) => assign(channel.id, event.target.value)}>
              <option value="">Unassigned</option>
              {brands.map((brand) => <option key={brand.id} value={brand.id}>{brand.name}</option>)}
            </select>
          </div>
        ))}
      </section>
      <section className="card stack" style={{ marginTop: 16 }}>
        <h2>Open cadence days</h2>
        {gapNote ? <p className="muted">{gapNote}</p> : null}
        {gaps.map((gap) => (
          <article key={gap.id}>
            <strong>{gap.platform}</strong> · {new Date(gap.slot_at).toLocaleString()}
            <p>{gap.reason}</p>
            {gap.idea_title ? <p className="muted">Draft: {gap.idea_title}</p> : null}
            {gap.opportunity_topic ? <p className="muted">Topic: {gap.opportunity_topic}</p> : null}
          </article>
        ))}
      </section>
    </Shell>
  );
}

export default function BufferPage() {
  return (
    <Suspense fallback={<LoadingScreen />}>
      <BufferScreen />
    </Suspense>
  );
}
