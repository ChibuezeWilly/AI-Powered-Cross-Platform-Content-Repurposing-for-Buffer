"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, token } from "@/lib/api";

type OAuthRequestDetails = {
  request_id: string;
  client_id: string;
  client_name: string;
  redirect_uri: string;
  scopes: string[];
  workspace_id: string;
  workspace_name: string;
  user_email: string;
};

const SCOPE_LABELS: Record<string, string> = {
  "brand:read": "Read brand profile, voice, pillars, and audience insights",
  "brand:write": "Update permitted brand fields (requires explicit confirmation)",
  "research:read": "Search industry research, sources, and content opportunities",
  "research:write": "Trigger new industry research runs",
  "ideas:read": "Read content ideas and drafts",
  "ideas:write": "Generate ideas and create drafts in Content Radar",
  "repurpose:write": "Repurpose content into platform-specific variants",
  "analytics:read": "Analyze available Buffer post performance in Content Radar",
};

export default function McpAuthorizePage() {
  const router = useRouter();
  const [requestId, setRequestId] = useState("");
  const [details, setDetails] = useState<OAuthRequestDetails | null>(null);
  const [selectedScopes, setSelectedScopes] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const id = params.get("request_id") || "";
    setRequestId(id);

    if (!token()) {
      const next = `/mcp/authorize${window.location.search}`;
      router.replace(`/login?next=${encodeURIComponent(next)}`);
      return;
    }
    if (!id) {
      setError("Missing authorization request_id.");
      setLoading(false);
      return;
    }

    api<OAuthRequestDetails>(`/api/v1/mcp/oauth/request/${encodeURIComponent(id)}`)
      .then((data) => {
        setDetails(data);
        setSelectedScopes(data.scopes || []);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, [router]);

  function toggleScope(scope: string) {
    setSelectedScopes((prev) =>
      prev.includes(scope) ? prev.filter((s) => s !== scope) : [...prev, scope]
    );
  }

  async function decide(approve: boolean) {
    if (!requestId) return;
    setBusy(true);
    setError("");
    try {
      const path = approve ? "/api/v1/mcp/oauth/approve" : "/api/v1/mcp/oauth/deny";
      const res = await api<{ redirect_to: string }>(path, {
        method: "POST",
        body: JSON.stringify({
          request_id: requestId,
          scopes: approve ? selectedScopes : undefined,
        }),
      });
      if (approve && details) {
        sessionStorage.setItem(
          "contentradar_pending_mcp_connection",
          JSON.stringify({ client_id: details.client_id, client_name: details.client_name, approved_at: Date.now() })
        );
      }
      window.location.href = res.redirect_to;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authorization decision failed.");
      setBusy(false);
    }
  }

  return (
    <Shell title="Authorize AI Assistant">
      <section className="card stack" style={{ maxWidth: "42rem" }}>
        <div className="brand-mark">Content Radar MCP OAuth 2.0</div>
        <h2>{details ? `${details.client_name} wants to connect` : "Authorize AI Connection"}</h2>

        {loading ? <p className="muted">Loading authorization request…</p> : null}
        {error ? <p className="error" role="alert">{error}</p> : null}

        {details ? (
          <>
            <p className="muted" style={{ margin: 0 }}>
              Signed in as <strong>{details.user_email}</strong> · Workspace: <strong>{details.workspace_name}</strong>
            </p>
            <p className="muted" style={{ margin: 0 }}>
              Buffer API keys and Buffer OAuth tokens are never shared with external AI assistants. To manage Buffer
              drafts directly from your AI assistant, also connect Buffer&apos;s official MCP server inside your AI client.
            </p>

            <div className="setup-preview stack">
              <label style={{ marginTop: 0 }}>Requested permissions</label>
              {details.scopes.map((scope) => (
                <label key={scope} className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={selectedScopes.includes(scope)}
                    onChange={() => toggleScope(scope)}
                  />
                  <span>
                    <strong>{scope}</strong> — {SCOPE_LABELS[scope] || scope}
                  </span>
                </label>
              ))}
            </div>

            <div className="actions">
              <button
                type="button"
                className="primary"
                disabled={busy || selectedScopes.length === 0}
                onClick={() => decide(true)}
              >
                {busy ? "Authorizing…" : "Approve access"}
              </button>
              <button type="button" className="warn" disabled={busy} onClick={() => decide(false)}>
                Deny
              </button>
            </div>
          </>
        ) : null}
      </section>
    </Shell>
  );
}
