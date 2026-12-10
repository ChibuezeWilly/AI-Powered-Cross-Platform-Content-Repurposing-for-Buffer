"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";
import Shell from "@/components/Shell";
import SourceReferenceList, { EvidenceSource } from "@/components/SourceReferenceList";
import { api, API_URL, token, workspaceId } from "@/lib/api";

type ProviderConn = { id: string; provider: string; label: string; selected_model: string; is_default: boolean };
type Conversation = {
  id: string;
  title: string;
  context_type: string;
  context_id: string | null;
  provider_connection_id: string | null;
  model: string;
};
type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: EvidenceSource[];
  provider?: string;
  model?: string;
};

export default function AssistantPage() {
  const abortRef = useRef<AbortController | null>(null);

  const [providers, setProviders] = useState<ProviderConn[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConv, setActiveConv] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streamingText, setStreamingText] = useState("");
  const [streamingCitations, setStreamingCitations] = useState<EvidenceSource[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function loadAll(selectId?: string) {
    const [provData, convData] = await Promise.all([
      api<{ connections: ProviderConn[] }>("/api/v1/ai/providers"),
      api<{ conversations: Conversation[] }>("/api/v1/ai/conversations"),
    ]);
    setProviders(provData.connections);
    setConversations(convData.conversations);
    const target = selectId
      ? convData.conversations.find((c) => c.id === selectId)
      : convData.conversations[0];
    if (target) {
      await openConversation(target.id);
    }
  }

  async function openConversation(id: string) {
    const data = await api<{ conversation: Conversation; messages: ChatMessage[] }>(`/api/v1/ai/conversations/${id}`);
    setActiveConv(data.conversation);
    setMessages(data.messages);
  }

  async function startNewConversation(contextType = "general", contextId: string | null = null, title = "New research chat") {
    const defProv = providers.find((p) => p.is_default) || providers[0];
    const created = await api<{ conversation: Conversation }>("/api/v1/ai/conversations", {
      method: "POST",
      body: JSON.stringify({
        title,
        context_type: contextType,
        context_id: contextId,
        provider_connection_id: defProv?.id || null,
        model: defProv?.selected_model || "",
      }),
    });
    setConversations((prev) => [created.conversation, ...prev]);
    setActiveConv(created.conversation);
    setMessages([]);
    return created.conversation;
  }

  useEffect(() => {
    const params = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
    const ctxType = params?.get("context_type") || "";
    const ctxId = params?.get("context_id") || null;
    const ctxTitle = params?.get("title") || "Research Investigation";

    loadAll()
      .then(async () => {
        if (ctxType && ctxId) {
          await startNewConversation(ctxType, ctxId, ctxTitle);
        }
      })
      .catch((err: Error) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function sendPrompt(textToSend: string) {
    const trimmed = textToSend.trim();
    if (!trimmed) return;
    setError("");
    let conv = activeConv;
    if (!conv) {
      conv = await startNewConversation();
    }

    const tempUser: ChatMessage = { id: `tmp-${Date.now()}`, role: "user", content: trimmed, citations: [] };
    setMessages((prev) => [...prev, tempUser]);
    setInput("");
    setBusy(true);
    setStreamingText("");
    setStreamingCitations([]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const response = await fetch(`${API_URL}/api/v1/ai/conversations/${conv.id}/messages`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token() || ""}`,
          ...(workspaceId() ? { "X-Workspace-Id": workspaceId()! } : {}),
        },
        body: JSON.stringify({ content: trimmed, stream: true }),
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        const errJson = await response.json().catch(() => ({}));
        throw new Error(errJson.detail || "AI request failed.");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (line.startsWith("event:")) {
            currentEvent = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            const payload = JSON.parse(line.slice(5).trim());
            if (currentEvent === "meta") {
              setStreamingCitations(payload.citations || []);
            } else if (currentEvent === "token") {
              setStreamingText((prev) => prev + (payload.text || ""));
            } else if (currentEvent === "error") {
              throw new Error(payload.detail || "Streaming error.");
            }
          }
        }
      }

      setStreamingText("");
      await openConversation(conv.id);
      const convList = await api<{ conversations: Conversation[] }>("/api/v1/ai/conversations");
      setConversations(convList.conversations);
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError(err instanceof Error ? err.message : "Could not send message.");
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    await sendPrompt(input);
  }

  return (
    <Shell title="AI Research Assistant">
      {error ? <p className="error" role="alert">{error}</p> : null}

      {providers.length === 0 ? (
        <section className="card stack" style={{ marginBottom: 16 }}>
          <h2>Connect an AI provider before using Research Chat</h2>
          <p className="muted" style={{ margin: 0 }}>
            Add your own OpenAI or Anthropic API key in AI Settings first. This connection powers the chat and is separate from your Buffer connection.
          </p>
          <div className="actions">
            <Link href="/settings/ai" className="primary">Connect AI in Settings</Link>
          </div>
        </section>
      ) : null}

      <div className="grid assistant-layout">
        <aside className="card stack" style={{ alignSelf: "start" }}>
          <button type="button" className="primary" onClick={() => startNewConversation()}>
            + New conversation
          </button>
          <div className="stack">
            {conversations.map((c) => (
              <div key={c.id} className="row" style={{ justifyContent: "space-between", gap: 4 }}>
                <button
                  type="button"
                  className={activeConv?.id === c.id ? "primary" : "ghost"}
                  style={{ flex: 1, textAlign: "left", padding: "6px 10px", fontSize: "0.86rem" }}
                  onClick={() => openConversation(c.id)}
                >
                  {c.title.slice(0, 28)}
                </button>
                <button
                  type="button"
                  className="text-button"
                  onClick={async () => {
                    await api(`/api/v1/ai/conversations/${c.id}`, { method: "DELETE" });
                    setConversations((prev) => prev.filter((x) => x.id !== c.id));
                    if (activeConv?.id === c.id) {
                      setActiveConv(null);
                      setMessages([]);
                    }
                  }}
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        </aside>

        <section className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div>
              <strong>{activeConv?.title || "Research Chat"}</strong>
              {activeConv && activeConv.context_type !== "general" ? (
                <span className="pill" style={{ marginLeft: 8 }}>
                  Context: {activeConv.context_type}
                </span>
              ) : null}
            </div>
            {providers.length > 0 && activeConv ? (
              <select
                value={activeConv.provider_connection_id || ""}
                onChange={async (e) => {
                  const chosen = providers.find((p) => p.id === e.target.value);
                  const updated = await api<{ conversation: Conversation }>(`/api/v1/ai/conversations/${activeConv.id}`, {
                    method: "PATCH",
                    body: JSON.stringify({
                      provider_connection_id: chosen?.id || null,
                      model: chosen?.selected_model || "",
                    }),
                  });
                  setActiveConv(updated.conversation);
                }}
                style={{ width: "auto", fontSize: "0.86rem" }}
              >
                {providers.map((p) => (
                  <option key={p.id} value={p.id}>{p.label} ({p.selected_model})</option>
                ))}
              </select>
            ) : null}
          </div>

          <div className="row" style={{ gap: 6 }}>
            {[
              "Why is this an opportunity?",
              "Show me the evidence and sources behind our top findings.",
              "What is the strongest content angle for my audience?",
              "Turn this finding into a LinkedIn post draft.",
            ].map((q) => (
              <button
                key={q}
                type="button"
                className="ghost"
                style={{ padding: "4px 10px", fontSize: "0.82rem" }}
                disabled={busy || providers.length === 0}
                onClick={() => sendPrompt(q)}
              >
                {q}
              </button>
            ))}
          </div>

          <div className="stack" style={{ maxHeight: "52vh", overflowY: "auto", paddingRight: 4 }}>
            {messages.length === 0 && !streamingText ? (
              <p className="muted">
                Ask anything about your brand, researched opportunities, audience questions, or ask the AI to draft content grounded in sources.
              </p>
            ) : null}

            {messages.map((m) => (
              <article
                key={m.id}
                className="pillar-card stack"
                style={{ background: m.role === "user" ? "var(--color-paper)" : "white" }}
              >
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>{m.role === "user" ? "You" : `${m.provider || "AI"} (${m.model || "model"})`}</strong>
                  {m.role === "assistant" ? (
                    <button
                      type="button"
                      className="ghost"
                      style={{ padding: "2px 8px", fontSize: "0.78rem" }}
                      onClick={() => navigator.clipboard.writeText(m.content)}
                    >
                      Copy
                    </button>
                  ) : null}
                </div>
                <p style={{ margin: 0, whiteSpace: "pre-wrap", lineHeight: 1.6 }}>{m.content}</p>
                {m.citations && m.citations.length > 0 ? (
                  <div className="setup-preview">
                    <label style={{ marginTop: 0 }}>Supporting Sources</label>
                    <SourceReferenceList sources={m.citations} />
                  </div>
                ) : null}
              </article>
            ))}

            {streamingText ? (
              <article className="pillar-card stack" style={{ background: "white" }}>
                <strong>Streaming response…</strong>
                <p style={{ margin: 0, whiteSpace: "pre-wrap", lineHeight: 1.6 }}>{streamingText}</p>
                {streamingCitations.length > 0 ? <SourceReferenceList sources={streamingCitations} /> : null}
              </article>
            ) : null}
          </div>

          <form onSubmit={handleSubmit} className="stack">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about your research, challenge an opportunity, or request a draft…"
              style={{ minHeight: 80 }}
              disabled={providers.length === 0}
            />
            <div className="actions" style={{ marginTop: 0 }}>
              <button type="submit" className="primary" disabled={busy || !input.trim() || providers.length === 0}>
                {busy ? "Generating…" : "Send"}
              </button>
              {busy ? (
                <button type="button" className="warn" onClick={() => abortRef.current?.abort()}>
                  Stop
                </button>
              ) : null}
            </div>
          </form>
        </section>
      </div>
    </Shell>
  );
}
