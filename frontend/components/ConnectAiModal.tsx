"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import SourceReferenceList, { EvidenceSource } from "@/components/SourceReferenceList";
import { api, API_URL, workspaceId } from "@/lib/api";

export type McpStatus = {
  mcp_endpoint: string;
  oauth_authorization_server: string;
  buffer_mcp_endpoint: string;
  buffer_api_connected: boolean;
  active_connections_count: number;
  supported_scopes: string[];
};

type ProviderTab = "instant" | "claude" | "chatgpt";
type ConnectionRoute = "hosted" | "tunnel";

type AssistantResponse = {
  answer: string;
  sources: EvidenceSource[];
  draft: { title: string; platform: string; body: string; source_ids: string[] } | null;
  brand_id: string | null;
  note: string | null;
};

const BUFFER_MCP_URL = "https://mcp.buffer.com/mcp";

function bufferConfirmedKey() {
  return `contentradar_buffer_mcp_confirmed:${workspaceId() || "default"}`;
}

export default function ConnectAiModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const [provider, setProvider] = useState<ProviderTab>("instant");
  const [connectionRoute, setConnectionRoute] = useState<ConnectionRoute>("hosted");
  const [status, setStatus] = useState<McpStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [copiedTarget, setCopiedTarget] = useState<string>("");
  const [bufferMcpConfirmed, setBufferMcpConfirmed] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [customHttpsUrl, setCustomHttpsUrl] = useState("");
  const [urlSavedMsg, setUrlSavedMsg] = useState("");

  // Instant AI (no-setup) state
  const [prompt, setPrompt] = useState("");
  const [asking, setAsking] = useState(false);
  const [aiError, setAiError] = useState("");
  const [aiResult, setAiResult] = useState<AssistantResponse | null>(null);
  const [savedMsg, setSavedMsg] = useState("");

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setLoadError("");
    if (typeof window !== "undefined") {
      setBufferMcpConfirmed(localStorage.getItem(bufferConfirmedKey()) === "true");
    }
    api<McpStatus>("/api/v1/mcp/status")
      .then((data) => setStatus(data))
      .catch((err: Error) => setLoadError(err.message))
      .finally(() => setLoading(false));
  }, [open]);

  if (!open) return null;

  const mcpEndpoint = status?.mcp_endpoint || `${API_URL.replace(/\/$/, "")}/mcp`;
  const bufferEndpoint = status?.buffer_mcp_endpoint || BUFFER_MCP_URL;
  const contentRadarStatus = loadError
    ? "Unknown"
    : status && status.active_connections_count > 0
      ? `Connected (${status.active_connections_count})`
      : "Not connected";

  async function copyText(value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedTarget(label);
      setTimeout(() => setCopiedTarget(""), 2500);
    } catch {
      setCopiedTarget("");
    }
  }

  function toggleBufferConfirmed(next: boolean) {
    setBufferMcpConfirmed(next);
    if (typeof window !== "undefined") {
      localStorage.setItem(bufferConfirmedKey(), next ? "true" : "false");
    }
  }

  async function askAssistant(question: string) {
    const q = question.trim();
    if (!q) return;
    setAsking(true);
    setAiError("");
    setSavedMsg("");
    try {
      const res = await api<AssistantResponse>("/api/v1/mcp/assistant", {
        method: "POST",
        body: JSON.stringify({ message: q }),
      });
      setAiResult(res);
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Could not reach AI assistant.");
    } finally {
      setAsking(false);
    }
  }

  async function handleAskSubmit(e: FormEvent) {
    e.preventDefault();
    await askAssistant(prompt);
  }

  async function saveDraftToStudio() {
    if (!aiResult?.draft) return;
    setAiError("");
    try {
      await api("/api/v1/mcp/assistant/save-draft", {
        method: "POST",
        body: JSON.stringify({
          brand_id: aiResult.brand_id,
          title: aiResult.draft.title,
          platform: aiResult.draft.platform,
          body: aiResult.draft.body,
          source_ids: aiResult.draft.source_ids,
        }),
      });
      setSavedMsg("Saved! Open Content Studio to edit or approve this draft.");
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "Could not save draft.");
    }
  }

  async function savePublicHttpsUrl(e: FormEvent) {
    e.preventDefault();
    setLoadError("");
    setUrlSavedMsg("");
    try {
      const res = await api<{ mcp_endpoint: string; note: string }>("/api/v1/mcp/public-url", {
        method: "POST",
        body: JSON.stringify({ public_api_url: customHttpsUrl.trim() }),
      });
      setStatus((prev) => (prev ? { ...prev, mcp_endpoint: res.mcp_endpoint } : prev));
      setUrlSavedMsg(res.note);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Could not save public HTTPS URL.");
    }
  }

  async function copyTunnelCommand() {
    await copyText("cloudflared tunnel --url http://localhost:8000", "tunnel-command");
  }

  return (
    <div
      className="brand-dialog-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="connect-ai-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="card brand-dialog" style={{ maxWidth: "48rem" }}>
        <button type="button" className="preview-close" aria-label="Close Connect AI modal" onClick={onClose}>
          ×
        </button>

        <div className="stack">
          <div>
            <div className="brand-mark">AI Workspace Assistant</div>
            <h2 id="connect-ai-title" style={{ marginTop: 4 }}>Bring your own AI</h2>
            <p className="muted" style={{ margin: 0 }}>
              Use Content Radar&apos;s built-in AI right away with zero setup, or connect your own Claude or ChatGPT account.
            </p>
          </div>

          <div className="brand-entry-tabs" style={{ marginBottom: 0 }}>
            <button
              type="button"
              className="ghost"
              aria-pressed={provider === "instant"}
              onClick={() => setProvider("instant")}
            >
              Instant AI (No Setup)
            </button>
            <button
              type="button"
              className="ghost"
              aria-pressed={provider === "claude"}
              onClick={() => setProvider("claude")}
            >
              Use in Claude
            </button>
            <button
              type="button"
              className="ghost"
              aria-pressed={provider === "chatgpt"}
              onClick={() => setProvider("chatgpt")}
            >
              Use in ChatGPT
            </button>
          </div>

          <div className="brand-dialog-content stack" style={{ marginTop: 0 }}>
            {provider === "instant" ? (
              <div className="card stack" style={{ background: "white" }}>
                <strong>Ask Content Radar AI (Ready immediately)</strong>
                <p className="muted" style={{ margin: 0 }}>
                  No external connectors or developer settings needed. Ask about your brand, audience conversations,
                  or draft a post grounded in your workspace&apos;s research.
                </p>

                <div className="row" style={{ gap: 6 }}>
                  <button
                    type="button"
                    className="ghost"
                    style={{ padding: "4px 10px", fontSize: "0.82rem" }}
                    disabled={asking}
                    onClick={() => {
                      const q = "What missing conversations should we cover next, and why?";
                      setPrompt(q);
                      void askAssistant(q);
                    }}
                  >
                    Top missing conversations
                  </button>
                  <button
                    type="button"
                    className="ghost"
                    style={{ padding: "4px 10px", fontSize: "0.82rem" }}
                    disabled={asking}
                    onClick={() => {
                      const q = "Draft a LinkedIn post from our top opportunity in our brand voice.";
                      setPrompt(q);
                      void askAssistant(q);
                    }}
                  >
                    Draft LinkedIn post
                  </button>
                  <button
                    type="button"
                    className="ghost"
                    style={{ padding: "4px 10px", fontSize: "0.82rem" }}
                    disabled={asking}
                    onClick={() => {
                      const q = "Summarize our target audience, main problems, and brand voice.";
                      setPrompt(q);
                      void askAssistant(q);
                    }}
                  >
                    Brand &amp; audience summary
                  </button>
                </div>

                <form onSubmit={handleAskSubmit} className="stack">
                  <textarea
                    value={prompt}
                    onChange={(e) => setPrompt(e.target.value)}
                    placeholder="Ask anything about your brand, research, or ask for a draft…"
                    style={{ minHeight: 80 }}
                  />
                  <div className="actions" style={{ marginTop: 0 }}>
                    <button type="submit" className="primary" disabled={asking || !prompt.trim()}>
                      {asking ? "Thinking…" : "Ask AI"}
                    </button>
                  </div>
                </form>

                {aiError ? <p className="error" role="alert">{aiError}</p> : null}
                {savedMsg ? (
                  <p className="ok" role="status">
                    {savedMsg}{" "}
                    <Link href="/content" onClick={onClose}><strong>Open Content Studio →</strong></Link>
                  </p>
                ) : null}

                {aiResult ? (
                  <div className="setup-preview stack">
                    <p style={{ whiteSpace: "pre-wrap", color: "var(--color-ink)" }}>{aiResult.answer}</p>
                    {aiResult.draft ? (
                      <div className="pillar-card stack">
                        <div className="row" style={{ justifyContent: "space-between" }}>
                          <strong>Suggested Draft: {aiResult.draft.title}</strong>
                          <span className="pill">{aiResult.draft.platform}</span>
                        </div>
                        <p style={{ whiteSpace: "pre-wrap" }}>{aiResult.draft.body}</p>
                        <div className="actions">
                          <button type="button" className="primary" onClick={saveDraftToStudio}>
                            Save to Content Studio
                          </button>
                        </div>
                      </div>
                    ) : null}
                    {aiResult.sources.length > 0 ? (
                      <div>
                        <label style={{ marginTop: 0 }}>Sources used</label>
                        <SourceReferenceList sources={aiResult.sources} />
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ) : null}

            {provider !== "instant" ? (
              <section className="card stack" style={{ background: "white" }}>
                <strong>Choose how to connect</strong>
                <div className="brand-entry-tabs" style={{ margin: 0 }}>
                  <button type="button" className="ghost" aria-pressed={connectionRoute === "hosted"} onClick={() => setConnectionRoute("hosted")}>Hosted MCP website</button>
                  <button type="button" className="ghost" aria-pressed={connectionRoute === "tunnel"} onClick={() => setConnectionRoute("tunnel")}>Cloudflare Tunnel</button>
                </div>
                {connectionRoute === "hosted" ? (
                  <p className="muted" style={{ margin: 0 }}>Use the hosted Content Radar MCP address: <code>{mcpEndpoint}</code></p>
                ) : (
                  <div className="stack">
                    <p className="muted" style={{ margin: 0 }}>Run this command on your computer to create a temporary HTTPS tunnel for your local Content Radar server. Each run creates a new tunnel address.</p>
                    <div className="key-input-row"><input readOnly value="cloudflared tunnel --url http://localhost:8000" aria-label="Cloudflare Tunnel command" /><button type="button" className="ghost" onClick={copyTunnelCommand}>{copiedTarget === "tunnel-command" ? "Copied" : "Copy command"}</button></div>
                    <p className="field-hint" style={{ margin: 0 }}>Paste the generated https:// address here to use it for this connector.</p>
                    <form onSubmit={savePublicHttpsUrl} className="key-input-row">
                      <input type="url" value={customHttpsUrl} onChange={(e) => setCustomHttpsUrl(e.target.value)} placeholder="https://your-tunnel.trycloudflare.com" aria-label="Generated tunnel URL" />
                      <button type="submit" className="ghost" disabled={!customHttpsUrl.trim()}>Use tunnel URL</button>
                    </form>
                    {urlSavedMsg ? <p className="ok" style={{ margin: 0, fontSize: "0.85rem" }}>{urlSavedMsg}</p> : null}
                  </div>
                )}
              </section>
            ) : null}

            {provider === "claude" ? (
              <div className="card stack" style={{ background: "white" }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>Connect to Claude (3 simple steps)</strong>
                  <span className="pill">Status: {contentRadarStatus}</span>
                </div>
                <ol style={{ margin: 0, paddingLeft: 20 }}>
                  <li>
                    Copy your Content Radar link:{" "}
                    <button
                      type="button"
                      className="ghost"
                      style={{ padding: "2px 10px", fontSize: "0.82rem" }}
                      onClick={() => copyText(mcpEndpoint, "claude-cr")}
                    >
                      {copiedTarget === "claude-cr" ? "Copied ✓" : "Copy link"}
                    </button>
                  </li>
                  <li>
                    Open{" "}
                    <a href="https://claude.ai/settings/connectors" target="_blank" rel="noreferrer">
                      <strong>Claude Connectors</strong>
                    </a>{" "}
                    and click <strong>Add custom connector</strong>.
                  </li>
                  <li>Paste the link and click <strong>Approve</strong> when Content Radar asks you to sign in.</li>
                </ol>
                <div className="actions">
                  <button type="button" className="primary" onClick={() => copyText(mcpEndpoint, "claude-cr-btn")}>
                    {copiedTarget === "claude-cr-btn" ? "Copied ✓" : "1. Copy Content Radar Link"}
                  </button>
                  <a className="ghost" href="https://claude.ai/settings/connectors" target="_blank" rel="noreferrer">
                    2. Open Claude
                  </a>
                </div>
              </div>
            ) : null}

            {provider === "chatgpt" ? (
              <div className="card stack" style={{ background: "white" }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>Connect to ChatGPT</strong>
                  <span className="pill">Status: {contentRadarStatus}</span>
                </div>
                <p className="muted" style={{ margin: 0 }}>
                  If you don&apos;t want to configure a custom connector in ChatGPT, use the{" "}
                  <strong>Instant AI (No Setup)</strong> tab right here instead.
                </p>
                <ol style={{ margin: 0, paddingLeft: 20 }}>
                  <li>
                    Copy your Content Radar link:{" "}
                    <button
                      type="button"
                      className="ghost"
                      style={{ padding: "2px 10px", fontSize: "0.82rem" }}
                      onClick={() => copyText(mcpEndpoint, "chatgpt-cr")}
                    >
                      {copiedTarget === "chatgpt-cr" ? "Copied ✓" : "Copy link"}
                    </button>
                  </li>
                  <li>
                    In ChatGPT, open <strong>Settings → Apps and Connectors</strong> (enable Developer Mode if available on your plan).
                  </li>
                  <li>Create a new app, paste the link, and approve access in Content Radar.</li>
                </ol>
                <div className="actions">
                  <button type="button" className="primary" onClick={() => copyText(mcpEndpoint, "chatgpt-cr-btn")}>
                    {copiedTarget === "chatgpt-cr-btn" ? "Copied ✓" : "1. Copy Content Radar Link"}
                  </button>
                  <a className="ghost" href="https://chatgpt.com/#settings/Connectors" target="_blank" rel="noreferrer">
                    2. Open ChatGPT
                  </a>
                </div>
              </div>
            ) : null}

            {provider !== "instant" ? (
              <div className="card stack" style={{ background: "white", borderColor: "var(--color-accent)" }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>Optional: Connect Buffer to your AI assistant</strong>
                  <span className="pill">{bufferMcpConfirmed ? "User-confirmed" : "Not verified"}</span>
                </div>
                <p className="muted" style={{ margin: 0 }}>
                  To let Claude or ChatGPT create Buffer drafts directly, add Buffer&apos;s official link in your AI app too:
                </p>
                <div className="key-input-row">
                  <input readOnly value={bufferEndpoint} aria-label="Official Buffer MCP link" />
                  <button type="button" className="ghost" onClick={() => copyText(bufferEndpoint, "buffer")}>
                    {copiedTarget === "buffer" ? "Copied ✓" : "Copy Buffer link"}
                  </button>
                </div>
                <label className="checkbox-label" style={{ marginTop: 4 }}>
                  <input
                    type="checkbox"
                    checked={bufferMcpConfirmed}
                    onChange={(e) => toggleBufferConfirmed(e.target.checked)}
                  />
                  <span>I&apos;ve added Buffer inside my AI assistant</span>
                </label>
              </div>
            ) : null}

            <div>
              <button
                type="button"
                className="ghost"
                style={{ fontSize: "0.85rem" }}
                onClick={() => setShowAdvanced((v) => !v)}
              >
                {showAdvanced ? "Hide technical details" : "Show technical / developer details"}
              </button>
              {showAdvanced ? (
                <div className="setup-preview stack" style={{ marginTop: 8 }}>
                  <dl>
                    <dt>MCP Endpoint</dt>
                    <dd><code>{mcpEndpoint}</code></dd>
                    <dt>Transport &amp; Auth</dt>
                    <dd>Streamable HTTP + OAuth 2.0 + PKCE</dd>
                    <dt>Content Radar MCP</dt>
                    <dd>{loading ? "Checking…" : contentRadarStatus}</dd>
                    <dt>Buffer API (in app)</dt>
                    <dd>{status?.buffer_api_connected ? "Connected" : "Not connected"}</dd>
                  </dl>
                  <div className="actions" style={{ marginTop: 4 }}>
                    <a className="ghost" href="https://developers.buffer.com/guides/integrations/mcp.html" target="_blank" rel="noreferrer">
                      Buffer MCP Docs
                    </a>
                    <a className="ghost" href="https://modelcontextprotocol.io/specification" target="_blank" rel="noreferrer">
                      MCP Spec
                    </a>
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        </div>

        <div className="brand-actions" style={{ justifyContent: "space-between" }}>
          <Link className="ghost" href="/integrations" onClick={onClose}>
            Manage Connections
          </Link>
          <button type="button" className="primary" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
