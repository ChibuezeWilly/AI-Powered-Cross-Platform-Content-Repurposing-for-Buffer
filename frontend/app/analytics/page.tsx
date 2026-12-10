"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type AnalyticsPost = {
  id: string;
  text: string;
  status: string;
  sent_at: string | null;
  channel_name: string;
  platform: string;
};

export default function AnalyticsPage() {
  const [connected, setConnected] = useState(false);
  const [posts, setPosts] = useState<AnalyticsPost[]>([]);
  const [byPlatform, setByPlatform] = useState<Record<string, number>>({});
  const [metricsAvailable, setMetricsAvailable] = useState(false);
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api<{
      connected: boolean;
      posts: AnalyticsPost[];
      by_platform: Record<string, number>;
      metrics_available: boolean;
      note: string;
    }>("/api/v1/integrations/buffer/analytics")
      .then((data) => {
        setConnected(data.connected);
        setPosts(data.posts);
        setByPlatform(data.by_platform);
        setMetricsAvailable(data.metrics_available);
        setNote(data.note);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  return (
    <Shell title="Analytics">
      {error ? <p className="error" role="alert">{error}</p> : null}

      <section className="card stack">
        <h2>Publishing &amp; Performance Overview</h2>
        {loading ? <p className="muted">Loading analytics…</p> : null}
        {note ? <p className="muted" style={{ margin: 0 }}>{note}</p> : null}

        {!loading && !connected ? (
          <div className="actions">
            <Link href="/integrations" className="primary">Connect Buffer in Integrations</Link>
          </div>
        ) : null}

        {connected ? (
          <div className="pillar-grid">
            <div className="pillar-card stack">
              <h3>Published Posts Retrieved</h3>
              <p style={{ fontSize: "1.6rem", margin: 0 }}>{posts.length}</p>
            </div>
            <div className="pillar-card stack">
              <h3>Engagement Metrics</h3>
              <p className="muted" style={{ margin: 0 }}>
                {metricsAvailable ? "Available" : "Unavailable from Buffer API (not shown as 0)"}
              </p>
            </div>
            <div className="pillar-card stack">
              <h3>Platforms</h3>
              <p className="muted" style={{ margin: 0 }}>
                {Object.entries(byPlatform).map(([k, v]) => `${k}: ${v}`).join(" · ") || "No sent posts yet"}
              </p>
            </div>
          </div>
        ) : null}
      </section>

      {posts.length > 0 ? (
        <section className="card stack" style={{ marginTop: 16 }}>
          <h2>Recent Published Posts</h2>
          {posts.map((p) => (
            <article key={p.id} className="pillar-card stack">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <span className="pill">{p.platform} · {p.channel_name}</span>
                <span className="muted">{p.sent_at ? new Date(p.sent_at).toLocaleDateString() : "Sent"}</span>
              </div>
              <p style={{ margin: 0 }}>{p.text}</p>
            </article>
          ))}
        </section>
      ) : null}
    </Shell>
  );
}
