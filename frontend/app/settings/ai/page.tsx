"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type ProviderConn = {
  id: string;
  provider: string;
  label: string;
  selected_model: string;
  is_default: boolean;
  status: string;
  has_key: boolean;
  last_tested_at: string | null;
  last_error: string | null;
};

type CatalogProvider = {
  id: string;
  name: string;
  default_models: string[];
  billing_note: string;
};

export default function AiSettingsPage() {
  const [connections, setConnections] = useState<ProviderConn[]>([]);
  const [catalog, setCatalog] = useState<CatalogProvider[]>([]);
  const [provider, setProvider] = useState("openai");
  const [apiKey, setApiKey] = useState("");
  const [label, setLabel] = useState("");
  const [selectedModel, setSelectedModel] = useState("");
  const [isDefault, setIsDefault] = useState(true);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function load() {
    const data = await api<{ connections: ProviderConn[]; catalog: CatalogProvider[] }>("/api/v1/ai/providers");
    setConnections(data.connections);
    setCatalog(data.catalog);
  }

  useEffect(() => {
    load().catch((err: Error) => setError(err.message));
  }, []);

  async function addProvider(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const res = await api<{ connection: ProviderConn }>("/api/v1/ai/providers", {
        method: "POST",
        body: JSON.stringify({
          provider,
          api_key: apiKey.trim(),
          selected_model: selectedModel.trim(),
          label: label.trim(),
          is_default: isDefault,
        }),
      });
      setApiKey("");
      setLabel("");
      setSelectedModel("");
      setMessage(`Connected ${res.connection.label} (${res.connection.selected_model}).`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not validate or save API key.");
    } finally {
      setBusy(false);
    }
  }

  async function testConn(id: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const res = await api<{ ok: boolean; connection: ProviderConn }>(`/api/v1/ai/providers/${id}/test`, { method: "POST" });
      setMessage(`${res.connection.label} connection is active.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connection test failed.");
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function makeDefault(id: string) {
    await api(`/api/v1/ai/providers/${id}`, { method: "PATCH", body: JSON.stringify({ is_default: true }) });
    await load();
  }

  async function revokeConn(id: string) {
    if (!confirm("Revoke and delete this API key from Content Radar?")) return;
    await api(`/api/v1/ai/providers/${id}`, { method: "DELETE" });
    setMessage("API key revoked and deleted.");
    await load();
  }

  const currentCatalog = catalog.find((c) => c.id === provider);

  return (
    <Shell title="AI Provider Settings (BYOK)">
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="ok" role="status">{message}</p> : null}

      <div className="grid two">
        <section className="card stack">
          <h2>Connect Your AI Provider</h2>
          <p className="muted" style={{ margin: 0 }}>
            Add your own OpenAI or Anthropic API key to chat with your research, opportunities, and brand context
            directly inside Content Radar. Keys are encrypted server-side and never exposed to the browser.
          </p>
          {currentCatalog ? (
            <p className="field-hint" style={{ margin: 0 }}>{currentCatalog.billing_note}</p>
          ) : null}

          <form onSubmit={addProvider} className="stack">
            <label htmlFor="ai-prov">AI Provider</label>
            <select id="ai-prov" value={provider} onChange={(e) => setProvider(e.target.value)}>
              <option value="openai">OpenAI (GPT-4.1 / GPT-4o / o4-mini)</option>
              <option value="anthropic">Anthropic (Claude Sonnet / Haiku)</option>
            </select>

            <label htmlFor="ai-key">API Key</label>
            <input
              id="ai-key"
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={provider === "openai" ? "sk-..." : "sk-ant-..."}
              required
            />

            <label htmlFor="ai-model">Default Model (optional — auto-detected if blank)</label>
            <input
              id="ai-model"
              value={selectedModel}
              onChange={(e) => setSelectedModel(e.target.value)}
              placeholder={currentCatalog?.default_models[0] || "gpt-4.1-mini"}
            />

            <label htmlFor="ai-label">Connection Label (optional)</label>
            <input
              id="ai-label"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="Work OpenAI Key"
            />

            <label className="checkbox-label">
              <input type="checkbox" checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} />
              <span>Use as my default AI connection</span>
            </label>

            <button type="submit" className="primary" disabled={busy || !apiKey.trim()}>
              {busy ? "Validating key…" : "Validate & Save Key"}
            </button>
          </form>
        </section>

        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>Connected Providers</h2>
            <Link href="/assistant" className="primary">Open AI Assistant</Link>
          </div>

          {connections.length === 0 ? (
            <p className="muted">No BYOK AI keys connected yet. Add an OpenAI or Anthropic key on the left.</p>
          ) : (
            connections.map((c) => (
              <article key={c.id} className="pillar-card stack">
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <div>
                    <strong>{c.label}</strong>
                    <span className="pill" style={{ marginLeft: 8 }}>{c.provider}</span>
                    <span className="pill">{c.status}</span>
                    {c.is_default ? <span className="pill">Default</span> : null}
                  </div>
                </div>
                <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>
                  Model: <code>{c.selected_model}</code> · Stored securely (key hidden)
                </p>
                {c.last_error ? <p className="error" style={{ margin: 0, fontSize: "0.85rem" }}>{c.last_error}</p> : null}
                <div className="actions" style={{ marginTop: 4 }}>
                  <button type="button" className="ghost" disabled={busy} onClick={() => testConn(c.id)}>Test</button>
                  {!c.is_default ? (
                    <button type="button" className="ghost" disabled={busy} onClick={() => makeDefault(c.id)}>Set default</button>
                  ) : null}
                  <button type="button" className="warn" disabled={busy} onClick={() => revokeConn(c.id)}>Revoke</button>
                </div>
              </article>
            ))
          )}
        </section>
      </div>
    </Shell>
  );
}
