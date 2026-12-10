"use client";

import Image from "next/image";
import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import ConnectAiModal from "@/components/ConnectAiModal";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type BufferChannel = { id: string; display_name: string; service: string };
type IntegrationItem = {
  id: string;
  name: string;
  category: string;
  logo: string;
  description: string;
  permissions_explanation: string;
  connected: boolean;
  status: string;
  mcp_endpoint: string;
  mcp_tools: string[];
  mcp_tool_count: number;
  last_synced_at: string | null;
  organizations: { id: string; name: string }[];
  channels: BufferChannel[];
};

type McpToolSummary = { name: string; description: string };
type ToolExecution = {
  id: string;
  tool_name: string;
  status: string;
  duration_ms: number;
  created_at: string | null;
};
type McpConnection = { id: string; client_id: string; client_name: string; status: string; created_at: string | null; last_used_at: string | null };

export default function IntegrationsPage() {
  const [integrations, setIntegrations] = useState<IntegrationItem[]>([]);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "connected" | "available">("all");
  const [apiKey, setApiKey] = useState("");
  const [showKeyForm, setShowKeyForm] = useState(false);

  const [tools, setTools] = useState<McpToolSummary[]>([]);
  const [executions, setExecutions] = useState<ToolExecution[]>([]);
  const [connections, setConnections] = useState<McpConnection[]>([]);
  const [showTools, setShowTools] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [intData, toolData, execData, connectionData] = await Promise.all([
        api<{ integrations: IntegrationItem[] }>("/api/v1/integrations"),
        api<{ tools: McpToolSummary[] }>("/api/v1/mcp/tools"),
        api<{ executions: ToolExecution[] }>("/api/v1/mcp/executions"),
        api<{ connections: McpConnection[] }>("/api/v1/mcp/connections"),
      ]);
      setIntegrations(intData.integrations);
      setTools(toolData.tools);
      setExecutions(execData.executions);
      setConnections(connectionData.connections);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load integrations.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    const interval = window.setInterval(async () => {
      const pending = sessionStorage.getItem("contentradar_pending_mcp_connection");
      if (!pending) return;
      try {
        const { client_id, client_name, approved_at } = JSON.parse(pending) as {
          client_id: string;
          client_name: string;
          approved_at: number;
        };
        const data = await api<{ connections: McpConnection[] }>("/api/v1/mcp/connections");
        setConnections(data.connections);
        const connected = data.connections.some((connection) =>
          connection.client_id === client_id &&
          connection.status === "active" &&
          connection.created_at &&
          Date.parse(connection.created_at) >= approved_at
        );
        if (connected) {
          sessionStorage.removeItem("contentradar_pending_mcp_connection");
          setMessage(`${client_name || "AI app"} connected successfully.`);
        }
      } catch {
        // Keep checking while the authorization code is still being exchanged.
      }
    }, 3000);
    return () => window.clearInterval(interval);
  }, []);

  async function connectBuffer(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await api("/api/v1/integrations/buffer/connect", {
        method: "POST",
        body: JSON.stringify({ api_key: apiKey.trim() }),
      });
      setApiKey("");
      setShowKeyForm(false);
      setMessage("Buffer connected! Channels and available Buffer MCP tools have been synced.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not connect Buffer.");
    } finally {
      setBusy(false);
    }
  }

  async function disconnectBuffer() {
    if (!confirm("Disconnect Buffer and delete stored Buffer credentials for this workspace?")) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await api("/api/v1/integrations/buffer/disconnect", { method: "POST" });
      setMessage("Buffer disconnected and stored credentials removed.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not disconnect Buffer.");
    } finally {
      setBusy(false);
    }
  }

  const filtered = integrations.filter((item) => {
    if (filter === "connected" && !item.connected) return false;
    if (filter === "available" && item.connected) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      return item.name.toLowerCase().includes(q) || item.description.toLowerCase().includes(q);
    }
    return true;
  });

  return (
    <Shell title="Integrations">
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="ok" role="status">{message}</p> : null}

      <section className="card stack">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h2>Integration Directory</h2>
            <p className="muted" style={{ margin: 0 }}>
              Connect publishing platforms directly inside Content Radar. No external AI assistant or developer setup required.
            </p>
          </div>
          <div className="row">
            <input
              placeholder="Search integrations…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ width: 200 }}
            />
            <select value={filter} onChange={(e) => setFilter(e.target.value as "all" | "connected" | "available")} style={{ width: "auto" }}>
              <option value="all">All</option>
              <option value="connected">Connected</option>
              <option value="available">Available</option>
            </select>
          </div>
        </div>

        {loading ? <p className="muted">Loading integrations…</p> : null}

        {filtered.map((item) => (
          <article key={item.id} className="pillar-card stack" style={{ background: "white" }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div className="row">
                <Image src={item.logo} alt={item.name} width={36} height={36} className="rounded-md" />
                <div>
                  <strong style={{ fontSize: "1.1rem" }}>{item.name}</strong>
                  <span className="pill" style={{ marginLeft: 8 }}>{item.category}</span>
                  <span className="pill">{item.connected ? "Connected" : "Not connected"}</span>
                </div>
              </div>
              <div className="row">
                {item.connected ? (
                  <>
                    <Link href="/publishing" className="primary">Open Publishing</Link>
                    <button type="button" className="ghost" onClick={() => setShowKeyForm((v) => !v)}>
                      {showKeyForm ? "Cancel" : "Update Key"}
                    </button>
                    <button type="button" className="warn" disabled={busy} onClick={disconnectBuffer}>
                      Disconnect
                    </button>
                  </>
                ) : (
                  <button type="button" className="primary" onClick={() => setShowKeyForm((v) => !v)}>
                    {showKeyForm ? "Close" : "Connect Buffer"}
                  </button>
                )}
              </div>
            </div>

            <p style={{ margin: 0 }}>{item.description}</p>
            <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
              <strong>Permissions:</strong> {item.permissions_explanation}
            </p>

            {showKeyForm ? (
              <form onSubmit={connectBuffer} className="setup-preview stack">
                <label htmlFor="buffer-api-key" style={{ marginTop: 0 }}>Buffer API Key (encrypted at rest)</label>
                <div className="key-input-row">
                  <input
                    id="buffer-api-key"
                    type="password"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder="Paste your Buffer API key…"
                    required
                  />
                  <button type="submit" className="primary" disabled={busy || !apiKey.trim()}>
                    {busy ? "Validating…" : "Validate & Connect"}
                  </button>
                </div>
              </form>
            ) : null}

            {item.connected ? (
              <div className="setup-preview stack">
                <dl>
                  <dt>Organizations</dt>
                  <dd>{item.organizations.map((o) => o.name).join(", ") || "Synced"}</dd>
                  <dt>Connected Channels</dt>
                  <dd>
                    {item.channels.length > 0
                      ? item.channels.map((c) => `${c.display_name} (${c.service})`).join(", ")
                      : "None synced yet"}
                  </dd>
                  <dt>Buffer MCP Tools</dt>
                  <dd>{item.mcp_tool_count > 0 ? `${item.mcp_tool_count} discovered` : "Using Buffer GraphQL API"}</dd>
                  <dt>Last Synced</dt>
                  <dd>{item.last_synced_at ? new Date(item.last_synced_at).toLocaleString() : "—"}</dd>
                </dl>
              </div>
            ) : null}
          </article>
        ))}
      </section>

      <section className="card stack" style={{ marginTop: 16 }}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h2>Content Radar Native MCP Infrastructure</h2>
            <p className="muted" style={{ margin: 0 }}>
              {tools.length} native MCP tools power Content Radar&apos;s research, content, publishing, and analytics workflows.
            </p>
          </div>
          <div className="row">
            <button type="button" className="ghost" onClick={() => setShowTools((v) => !v)}>
              {showTools ? "Hide Tools" : `Inspect Tools (${tools.length})`}
            </button>
            <button type="button" className="ghost" onClick={() => setModalOpen(true)}>
              Optional: External AI (Claude / ChatGPT)
            </button>
          </div>
        </div>

        <div className="setup-preview stack">
          <strong>External AI connections</strong>
          <p className="muted" style={{ margin: 0 }}>Claude and ChatGPT appear here after they authorize a connection to your Content Radar MCP server. They can use your MCP tools from their assistant; this connection does not change the model used by in-app research or Ask AI.</p>
          {connections.length === 0 ? <p className="muted" style={{ margin: 0 }}>No assistant connections yet.</p> : (
            <div className="pillar-grid">
              {connections.map((connection) => (
                <article className="pillar-card stack" key={connection.id}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <strong>{connection.client_name}</strong>
                    <span className="pill">{connection.status}</span>
                  </div>
                  <span className="muted">Connected {connection.created_at ? new Date(connection.created_at).toLocaleString() : "date unavailable"}</span>
                  {connection.last_used_at ? <span className="muted">Last used {new Date(connection.last_used_at).toLocaleString()}</span> : null}
                </article>
              ))}
            </div>
          )}
        </div>

        {showTools ? (
          <div className="pillar-grid">
            {tools.map((t) => (
              <div key={t.name} className="pillar-card">
                <code style={{ fontWeight: 600 }}>{t.name}</code>
                <p className="muted" style={{ margin: "4px 0 0", fontSize: "0.84rem" }}>{t.description}</p>
              </div>
            ))}
          </div>
        ) : null}

        {executions.length > 0 ? (
          <div className="setup-preview stack">
            <label style={{ marginTop: 0 }}>Recent Internal Tool Executions</label>
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {executions.slice(0, 6).map((ex) => (
                <li key={ex.id} style={{ fontSize: "0.88rem" }}>
                  <code>{ex.tool_name}</code> — {ex.status} ({ex.duration_ms}ms)
                  {ex.created_at ? ` · ${new Date(ex.created_at).toLocaleString()}` : ""}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </section>

      <ConnectAiModal open={modalOpen} onClose={() => setModalOpen(false)} />
    </Shell>
  );
}
