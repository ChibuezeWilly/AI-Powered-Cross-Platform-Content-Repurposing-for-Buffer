"use client";

import { FormEvent, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import SourceReferenceList, { EvidenceSource } from "@/components/SourceReferenceList";
import { api, API_URL, token, workspaceId } from "@/lib/api";

type Brand = { id: string; name: string };
type FirstParty = {
  id: string;
  title: string;
  source_kind: string;
  filename: string;
  entry_count: number;
  entries: { id: string; text: string }[];
  created_at: string | null;
};
type BrandContent = {
  id: string;
  title: string;
  url: string;
  source_kind: string;
  platform: string;
  excerpt: string;
  is_demo: boolean;
  created_at: string | null;
};

export default function SourcesPage() {
  const [brands, setBrands] = useState<Brand[]>([]);
  const [brandId, setBrandId] = useState("");
  const [publicSources, setPublicSources] = useState<EvidenceSource[]>([]);
  const [firstParty, setFirstParty] = useState<FirstParty[]>([]);
  const [brandContent, setBrandContent] = useState<BrandContent[]>([]);

  const [fpTitle, setFpTitle] = useState("");
  const [fpKind, setFpKind] = useState("csv_feedback");
  const [fpText, setFpText] = useState("");
  const [fpFile, setFpFile] = useState<File | null>(null);

  const [bcTitle, setBcTitle] = useState("");
  const [bcUrl, setBcUrl] = useState("");
  const [bcPlatform, setBcPlatform] = useState("website");
  const [bcText, setBcText] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function loadSources(id: string) {
    if (!id) return;
    const data = await api<{
      public_sources: EvidenceSource[];
      first_party_sources: FirstParty[];
      brand_content: BrandContent[];
    }>(`/api/v1/sources?brand_id=${encodeURIComponent(id)}`);
    setPublicSources(data.public_sources);
    setFirstParty(data.first_party_sources);
    setBrandContent(data.brand_content);
  }

  useEffect(() => {
    api<{ brands: Brand[] }>("/api/v1/brands")
      .then(async (data) => {
        setBrands(data.brands);
        const id = data.brands[0]?.id || "";
        setBrandId(id);
        await loadSources(id);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  async function uploadFirstParty(e: FormEvent) {
    e.preventDefault();
    if (!brandId) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (fpFile) {
        const form = new FormData();
        form.append("brand_id", brandId);
        form.append("title", fpTitle || fpFile.name);
        form.append("source_kind", fpKind);
        form.append("file", fpFile);
        const res = await fetch(`${API_URL}/api/v1/sources/upload`, {
          method: "POST",
          headers: {
            Authorization: `Bearer ${token() || ""}`,
            ...(workspaceId() ? { "X-Workspace-Id": workspaceId()! } : {}),
          },
          body: form,
        });
        if (!res.ok) throw new Error("Could not upload file.");
      } else {
        await api("/api/v1/sources/first-party", {
          method: "POST",
          body: JSON.stringify({ brand_id: brandId, title: fpTitle, source_kind: fpKind, content: fpText }),
        });
      }
      setFpTitle("");
      setFpText("");
      setFpFile(null);
      setMessage("First-party audience evidence saved privately to this workspace.");
      await loadSources(brandId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  }

  async function addBrandContent(e: FormEvent) {
    e.preventDefault();
    if (!brandId) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await api("/api/v1/sources/brand-content", {
        method: "POST",
        body: JSON.stringify({
          brand_id: brandId,
          title: bcTitle,
          url: bcUrl,
          platform: bcPlatform,
          content_text: bcText,
        }),
      });
      setBcTitle("");
      setBcUrl("");
      setBcText("");
      setMessage("Existing brand content added for coverage comparison.");
      await loadSources(brandId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add brand content.");
    } finally {
      setBusy(false);
    }
  }

  async function removeFirstParty(id: string) {
    if (!confirm("Delete this private first-party source?")) return;
    await api(`/api/v1/sources/first-party/${id}`, { method: "DELETE" });
    await loadSources(brandId);
  }

  async function removeBrandContent(id: string) {
    if (!confirm("Remove this existing brand content item?")) return;
    await api(`/api/v1/sources/brand-content/${id}`, { method: "DELETE" });
    await loadSources(brandId);
  }

  return (
    <Shell title="Sources & Evidence">
      <div className="page-explainer">
        Sources give research and draft recommendations evidence to rely on. Add audience feedback as private evidence,
        import existing posts so coverage checks know what you have already published, and review public sources collected
        during research below. Long source lists stay within their section and can be scrolled.
      </div>
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="ok" role="status">{message}</p> : null}

      <div className="row" style={{ marginBottom: 16 }}>
        <select
          aria-label="Select brand"
          value={brandId}
          onChange={(e) => {
            setBrandId(e.target.value);
            void loadSources(e.target.value);
          }}
          style={{ maxWidth: 320 }}
        >
          {brands.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select>
      </div>

      <div className="grid two">
        <section className="card stack">
          <h2>First-Party Audience Evidence (Private)</h2>
          <p className="muted" style={{ margin: 0 }}>
            Upload CSV customer feedback, reviews, support logs, survey responses, or transcripts. Private to this workspace.
          </p>
          <form onSubmit={uploadFirstParty} className="stack">
            <label htmlFor="fp-title">Source title</label>
            <input id="fp-title" value={fpTitle} onChange={(e) => setFpTitle(e.target.value)} placeholder="Q4 Support Questions CSV" required />
            <label htmlFor="fp-kind">Source type</label>
            <select id="fp-kind" value={fpKind} onChange={(e) => setFpKind(e.target.value)}>
              <option value="csv_feedback">CSV customer feedback</option>
              <option value="reviews">Customer reviews</option>
              <option value="questions">Customer questions</option>
              <option value="support">Support conversations</option>
              <option value="survey">Survey responses</option>
              <option value="transcript">Transcript / notes</option>
            </select>
            <label htmlFor="fp-file">Upload CSV or TXT file (optional)</label>
            <input id="fp-file" type="file" accept=".csv,.txt,.md" onChange={(e) => setFpFile(e.target.files?.[0] || null)} />
            {!fpFile ? (
              <>
                <label htmlFor="fp-text">Or paste feedback / questions</label>
                <textarea id="fp-text" value={fpText} onChange={(e) => setFpText(e.target.value)} placeholder="One question or feedback item per line…" required={!fpFile} />
              </>
            ) : null}
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "Saving…" : "Save First-Party Source"}
            </button>
          </form>

          <div className="source-collection">
          {firstParty.map((fp) => (
            <article key={fp.id} className="pillar-card stack">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong>{fp.title}</strong>
                <button type="button" className="text-button" onClick={() => removeFirstParty(fp.id)}>Remove</button>
              </div>
              <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                {fp.source_kind} · {fp.entry_count} entries {fp.filename ? `· ${fp.filename}` : ""}
              </p>
            </article>
          ))}
          </div>
        </section>

        <section className="card stack">
          <h2>Existing Brand Content (Coverage Baseline)</h2>
          <p className="muted" style={{ margin: 0 }}>
            Import your published blog posts, website pages, or social posts so Content Radar can check what you have already addressed.
          </p>
          <form onSubmit={addBrandContent} className="stack">
            <label htmlFor="bc-title">Title</label>
            <input id="bc-title" value={bcTitle} onChange={(e) => setBcTitle(e.target.value)} placeholder="How we approach creator growth" required />
            <div className="row">
              <div style={{ flex: 2 }}>
                <label htmlFor="bc-url">URL (optional)</label>
                <input id="bc-url" value={bcUrl} onChange={(e) => setBcUrl(e.target.value)} placeholder="https://yourbrand.com/blog/post" />
              </div>
              <div style={{ flex: 1 }}>
                <label htmlFor="bc-plat">Platform</label>
                <select id="bc-plat" value={bcPlatform} onChange={(e) => setBcPlatform(e.target.value)}>
                  <option value="website">Website / Blog</option>
                  <option value="linkedin">LinkedIn</option>
                  <option value="x">X</option>
                  <option value="youtube">YouTube</option>
                  <option value="newsletter">Newsletter</option>
                </select>
              </div>
            </div>
            <label htmlFor="bc-text">Summary or full text</label>
            <textarea id="bc-text" value={bcText} onChange={(e) => setBcText(e.target.value)} placeholder="Paste the published post or key takeaways…" required />
            <button type="submit" className="primary" disabled={busy}>
              Add Existing Brand Content
            </button>
          </form>

          <div className="source-collection">
          {brandContent.map((bc) => (
            <article key={bc.id} className="pillar-card stack">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div>
                  {bc.url ? <a href={bc.url} target="_blank" rel="noreferrer"><strong>{bc.title}</strong></a> : <strong>{bc.title}</strong>}
                  <span className="pill" style={{ marginLeft: 8 }}>{bc.platform}</span>
                  {bc.is_demo ? <span className="pill">Demo</span> : null}
                </div>
                <button type="button" className="text-button" onClick={() => removeBrandContent(bc.id)}>Remove</button>
              </div>
              <p className="muted" style={{ margin: 0, fontSize: "0.88rem" }}>{bc.excerpt}</p>
            </article>
          ))}
          </div>
        </section>
      </div>

      <section className="card stack" style={{ marginTop: 16 }}>
        <h2>Public Research Sources ({publicSources.length})</h2>
        <SourceReferenceList sources={publicSources} emptyText="No public research sources retrieved for this brand yet." />
      </section>
    </Shell>
  );
}
