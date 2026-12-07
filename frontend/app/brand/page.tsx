"use client";

import { FormEvent, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, workspaceId } from "@/lib/api";

type Pillar = { name: string; description: string };
type BrandForm = {
  name: string;
  website: string;
  industry: string;
  business_description: string;
  product_description: string;
  target_audience: string;
  problems: string;
  questions: string;
  topics: string;
  pillars: Pillar[];
  goal: string;
  platforms: string[];
  tones: string[];
  words_to_use: string;
  words_to_avoid: string;
  time_window_hours: number;
  rss_feeds: string;
  enable_hacker_news: boolean;
  timezone: string;
  weekday: number;
  hour: number;
};
type Brand = {
  id: string;
  name: string;
  website: string;
  industry: string;
  business_description: string;
  product_description: string;
  target_audience: string[];
  problems: string;
  questions: string;
  topics: string[];
  pillars: (Pillar & { id?: string })[];
  goals: string[];
  platforms: string[];
  tones: string[];
  words_to_use: string[];
  words_to_avoid: string[];
  time_window_hours: number;
  rss_feeds: string[];
  enable_hacker_news: boolean;
  timezone: string;
  cadence: { platform: string; weekday: number; hour: number; minute: number }[];
};
type View = "form" | "preview";
type ImportSource = "manual" | "text" | "website";
type DraftState = {
  brandId: string | null;
  form: BrandForm;
  view: View;
  importSource: ImportSource;
  profileText: string;
  profileUrl: string;
  websiteAudience: string;
  websiteOffer: string;
  websiteResearchFocus: string;
};

const platformOptions = ["linkedin", "x", "instagram", "facebook", "threads", "tiktok", "youtube", "bluesky", "mastodon", "pinterest"];
const toneOptions = ["professional", "conversational", "educational", "entertaining", "technical", "authoritative", "friendly", "bold"];
const goalOptions = ["awareness", "engagement", "education", "lead_generation", "authority", "sales"];

function emptyForm(): BrandForm {
  return {
    name: "", website: "", industry: "", business_description: "", product_description: "",
    target_audience: "", problems: "", questions: "", topics: "",
    pillars: [{ name: "", description: "" }], goal: "education", platforms: ["linkedin"], tones: ["educational"],
    words_to_use: "", words_to_avoid: "", time_window_hours: 72, rss_feeds: "", enable_hacker_news: true,
    timezone: "UTC", weekday: 1, hour: 9,
  };
}

function draftKey() {
  return `brand-profile-draft:${workspaceId() || "default"}`;
}

function clean(value: string) {
  return value.replace(/[\u200B-\u200D\uFEFF]/g, "").replace(/\u00a0/g, " ").replace(/[\t ]+/g, " ").trim();
}

function splitCommaList(value: string) {
  return value.split(",").map(clean).filter(Boolean);
}

function splitLines(value: string) {
  return value.split(/\r?\n/).map(clean).filter(Boolean);
}

function listValue(value: unknown, fallback: string[]) {
  return Array.isArray(value) ? value.map((item) => String(item).trim()).filter(Boolean) : fallback;
}

function listText(value: unknown, fallback: string) {
  return Array.isArray(value) ? value.map((item) => String(item).trim()).filter(Boolean).join(", ") : fallback;
}

function listLines(value: unknown, fallback: string) {
  return Array.isArray(value) ? value.map((item) => String(item).trim()).filter(Boolean).join("\n") : fallback;
}

function formFromBrand(brand: Brand): BrandForm {
  const audiences = Array.isArray(brand.target_audience) ? brand.target_audience : [String(brand.target_audience || "")];
  return {
    ...emptyForm(),
    name: brand.name || "",
    website: brand.website || "",
    industry: brand.industry || "",
    business_description: brand.business_description || "",
    product_description: brand.product_description || "",
    target_audience: audiences.join(", "),
    problems: brand.problems || "",
    questions: brand.questions || "",
    topics: (brand.topics || []).join(", "),
    pillars: brand.pillars?.length ? brand.pillars.map(({ name, description }) => ({ name, description })) : [{ name: "", description: "" }],
    goal: brand.goals?.[0] || "education",
    platforms: brand.platforms || [],
    tones: brand.tones || [],
    words_to_use: (brand.words_to_use || []).join(", "),
    words_to_avoid: (brand.words_to_avoid || []).join(", "),
    time_window_hours: brand.time_window_hours || 72,
    rss_feeds: (brand.rss_feeds || []).join("\n"),
    enable_hacker_news: brand.enable_hacker_news,
    timezone: brand.timezone || "UTC",
    weekday: brand.cadence?.[0]?.weekday ?? 1,
    hour: brand.cadence?.[0]?.hour ?? 9,
  };
}

function parseDraft(raw: string): DraftState | null {
  try {
    const value = JSON.parse(raw) as Partial<DraftState>;
    if (!value.form || typeof value.form !== "object") return null;
    return {
      brandId: typeof value.brandId === "string" ? value.brandId : null,
      form: { ...emptyForm(), ...value.form },
      view: value.view === "preview" ? "preview" : "form",
      importSource: value.importSource === "text" || value.importSource === "website" ? value.importSource : "manual",
      profileText: typeof value.profileText === "string" ? value.profileText : "",
      profileUrl: typeof value.profileUrl === "string" ? value.profileUrl : "",
      websiteAudience: typeof value.websiteAudience === "string" ? value.websiteAudience : "",
      websiteOffer: typeof value.websiteOffer === "string" ? value.websiteOffer : "",
      websiteResearchFocus: typeof value.websiteResearchFocus === "string" ? value.websiteResearchFocus : "",
    };
  } catch {
    return null;
  }
}

export default function BrandPage() {
  const [form, setForm] = useState<BrandForm>(emptyForm);
  const [brandId, setBrandId] = useState<string | null>(null);
  const [view, setView] = useState<View>("form");
  const [ready, setReady] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [importSource, setImportSource] = useState<ImportSource>("manual");
  const [profileText, setProfileText] = useState("");
  const [expandPastePreview, setExpandPastePreview] = useState(false);
  const [profileUrl, setProfileUrl] = useState("");
  const [websiteAudience, setWebsiteAudience] = useState("");
  const [websiteOffer, setWebsiteOffer] = useState("");
  const [websiteResearchFocus, setWebsiteResearchFocus] = useState("");
  const [importing, setImporting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function loadProfileForEdit() {
      const editingBrandId = new URLSearchParams(window.location.search).get("id");
      if (editingBrandId) {
        try {
          const brand = await api<Brand>(`/api/v1/brands/${encodeURIComponent(editingBrandId)}`);
          if (cancelled) return;
          setBrandId(brand.id);
          setForm(formFromBrand(brand));
          setView("form");
          setDirty(false);
        } catch (err) {
          if (!cancelled) setError(err instanceof Error ? err.message : "Could not load this brand.");
        } finally {
          if (!cancelled) setReady(true);
        }
        return;
      }

      const key = draftKey();
      const savedDraft = parseDraft(localStorage.getItem(key) || "");
      if (savedDraft && !savedDraft.brandId) {
        setForm(savedDraft.form);
        setView(savedDraft.view);
        setImportSource(savedDraft.importSource);
        setProfileText(savedDraft.profileText);
        setProfileUrl(savedDraft.profileUrl);
        setWebsiteAudience(savedDraft.websiteAudience);
        setWebsiteOffer(savedDraft.websiteOffer);
        setWebsiteResearchFocus(savedDraft.websiteResearchFocus);
        setDirty(true);
      } else {
        // Saved profiles remain available to research, but never repopulate this create form.
        localStorage.removeItem(key);
      }
      setReady(true);
    }
    void loadProfileForEdit();
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!ready || !dirty) return;
    try {
      localStorage.setItem(draftKey(), JSON.stringify({
        brandId, form, view, importSource, profileText, profileUrl, websiteAudience, websiteOffer, websiteResearchFocus,
      } satisfies DraftState));
    } catch {
      setError("This browser could not store the profile draft. Save the brand before leaving this page.");
    }
  }, [brandId, dirty, form, importSource, profileText, profileUrl, ready, view, websiteAudience, websiteOffer, websiteResearchFocus]);

  function selectImportSource(source: ImportSource) {
    setImportSource(source);
    setDirty(true);
  }

  function update<K extends keyof BrandForm>(key: K, value: BrandForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
    setDirty(true);
    setMessage("");
  }

  function toggleChoice(key: "platforms" | "tones", choice: string) {
    const current = form[key];
    update(key, current.includes(choice) ? current.filter((item) => item !== choice) : [...current, choice]);
  }

  async function importProfile() {
    setImporting(true);
    setError("");
    setMessage("");
    try {
      const result = await api<{ profile: Record<string, unknown> }>("/api/v1/brands/import-profile", {
        method: "POST",
        body: JSON.stringify(importSource === "website" ? { website_url: profileUrl, context: [websiteAudience && `Target audience: ${websiteAudience}`, websiteOffer && `Product or service: ${websiteOffer}`, websiteResearchFocus && `Research focus: ${websiteResearchFocus}`].filter(Boolean).join("\n") } : { profile_text: profileText }),
      });
      const extracted = result.profile;
      setForm((current) => ({
        ...current,
        name: String(extracted.name || current.name),
        website: String(extracted.website || current.website),
        industry: String(extracted.industry || current.industry),
        business_description: String(extracted.business_description || current.business_description),
        product_description: String(extracted.product_description || current.product_description),
        target_audience: listText(extracted.target_audience, current.target_audience),
        problems: String(extracted.problems || current.problems),
        questions: String(extracted.questions || current.questions),
        topics: listText(extracted.topics, current.topics),
        pillars: Array.isArray(extracted.pillars) && extracted.pillars.length
          ? (extracted.pillars as Pillar[]).map((pillar) => ({ name: String(pillar.name || ""), description: String(pillar.description || "") }))
          : current.pillars,
        goal: String(extracted.goal || current.goal),
        platforms: listValue(extracted.platforms, current.platforms),
        tones: listValue(extracted.tones, current.tones),
        words_to_use: listText(extracted.words_to_use, current.words_to_use),
        words_to_avoid: listText(extracted.words_to_avoid, current.words_to_avoid),
        time_window_hours: Number(extracted.time_window_hours || current.time_window_hours),
        rss_feeds: listLines(extracted.rss_feeds, current.rss_feeds),
        enable_hacker_news: typeof extracted.enable_hacker_news === "boolean" ? extracted.enable_hacker_news : current.enable_hacker_news,
        timezone: String(extracted.timezone || current.timezone),
        weekday: Number(extracted.weekday ?? current.weekday),
        hour: Number(extracted.hour ?? current.hour),
      }));
      setDirty(true);
      setView("preview");
      setMessage("Review the profile preview, then save it or edit the details.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not read the profile.");
    } finally {
      setImporting(false);
    }
  }

  function review(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (!splitCommaList(form.target_audience).length) return setError("Add at least one audience.");
    if (!form.pillars.some((pillar) => clean(pillar.name).length >= 2)) return setError("Add at least one content pillar with a name.");
    if (!form.platforms.length) return setError("Choose at least one preferred platform.");
    if (!form.tones.length) return setError("Choose at least one tone.");
    setView("preview");
  }

  async function saveBrand() {
    setSaving(true);
    setError("");
    setMessage("");
    const audiences = splitCommaList(form.target_audience);
    const pillars = form.pillars
      .map((pillar) => ({ name: clean(pillar.name), description: clean(pillar.description) }))
      .filter((pillar) => pillar.name);
    const payload = {
      name: clean(form.name),
      website: clean(form.website),
      industry: clean(form.industry),
      business_description: clean(form.business_description),
      product_description: clean(form.product_description),
      target_audience: audiences,
      problems: clean(form.problems),
      questions: clean(form.questions),
      topics: splitCommaList(form.topics),
      pillars,
      goals: [form.goal],
      platforms: form.platforms,
      tones: form.tones,
      words_to_use: splitCommaList(form.words_to_use),
      words_to_avoid: splitCommaList(form.words_to_avoid),
      time_window_hours: Number(form.time_window_hours),
      rss_feeds: splitLines(form.rss_feeds),
      enable_hacker_news: form.enable_hacker_news,
      timezone: clean(form.timezone),
      cadence: form.platforms.map((platform) => ({ platform, weekday: Number(form.weekday), hour: Number(form.hour), minute: 0 })),
    };
    try {
      const path = brandId ? `/api/v1/brands/${brandId}` : "/api/v1/brands";
      const saved = await api<Brand>(path, { method: brandId ? "PUT" : "POST", body: JSON.stringify(payload) });
      setBrandId(saved.id);
      setForm(formFromBrand(saved));
      setDirty(false);
      setView("preview");
      setConfirmDelete(false);
      setMessage("Brand saved.");
      localStorage.removeItem(draftKey());
      if (!brandId) {
        setBrandId(null);
        setForm(emptyForm());
        setImportSource("manual");
        setProfileText("");
        setProfileUrl("");
        setWebsiteAudience("");
        setWebsiteOffer("");
        setWebsiteResearchFocus("");
        setDirty(false);
        setView("form");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the brand.");
    } finally {
      setSaving(false);
    }
  }

  async function deleteBrand() {
    if (!brandId) return;
    setDeleting(true);
    setError("");
    try {
      await api(`/api/v1/brands/${brandId}`, { method: "DELETE" });
      localStorage.removeItem(draftKey());
      setBrandId(null);
      setForm(emptyForm());
      setView("form");
      setDirty(false);
      setConfirmDelete(false);
      setMessage("Brand deleted.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete the brand.");
    } finally {
      setDeleting(false);
    }
  }

  if (!ready) return <Shell title="Brand profile"><p className="muted">Loading brand profile...</p></Shell>;

  return (
    <Shell title="Brand profile">
      {error ? (
        <div className="brand-error-overlay">
          <section className="brand-error-popup" role="alertdialog" aria-modal="true" aria-labelledby="brand-error-title" aria-describedby="brand-error-message">
            <button className="brand-error-close" type="button" aria-label="Close error message" onClick={() => setError("")}>&times;</button>
            <h2 id="brand-error-title">Brand profile issue</h2>
            <p id="brand-error-message">{error}</p>
          </section>
        </div>
      ) : null}
      {message ? <p className="ok">{message}</p> : null}
      {view === "preview" ? (
        <BrandPreview
          form={form}
          brandId={brandId}
          confirmDelete={confirmDelete}
          deleting={deleting}
          saving={saving}
          onClose={() => { setView("form"); setMessage(""); }}
          onEdit={() => { setImportSource("manual"); setView("form"); setMessage(""); }}
          onSave={saveBrand}
          onDeletePrompt={() => setConfirmDelete(true)}
          onCancelDelete={() => setConfirmDelete(false)}
          onDelete={deleteBrand}
        />
      ) : (
        <form className="card brand-form" onSubmit={review}>
          <p className="muted">This profile guides research and drafts. Your edits are saved as a local draft until you review and save the brand.</p>

          <section className="brand-section">
            <div className="brand-section-heading">
              <div>
                <label className="section-label">How would you like to set up the profile?</label>
                <FieldHint id="profile-entry-hint">Fill the fields in yourself, paste a complete brand brief, or let AI read a website and suggest profile details.</FieldHint>
              </div>
            </div>
            <div className="brand-entry-tabs" role="group" aria-describedby="profile-entry-hint">
              <button className="ghost" type="button" aria-pressed={importSource === "manual"} onClick={() => selectImportSource("manual")}>Fill in manually</button>
              <button className="ghost" type="button" aria-pressed={importSource === "text"} onClick={() => selectImportSource("text")}>Paste a brand profile</button>
              <button className="ghost" type="button" aria-pressed={importSource === "website"} onClick={() => selectImportSource("website")}>Read a website with AI</button>
            </div>
            {importSource === "text" ? (
              <>
                <label htmlFor="profile-import">Paste your brand profile (optional)</label>
                <FieldHint id="profile-import-hint">Paste a structured brief like the First Signal example. AI will map it into the fields below; you can still edit everything.</FieldHint>
                <textarea id="profile-import" aria-describedby="profile-import-hint" value={profileText} onChange={(event) => { setProfileText(event.target.value); setDirty(true); }} placeholder="Paste your brand name, business description, audiences, content pillars, voice, and research preferences..." rows={8} />
                <div className="setup-preview" aria-live="polite">
                  <div className="setup-preview-heading">
                    <h3>Paste preview</h3>
                    <button className="ghost setup-preview-toggle" type="button" aria-expanded={expandPastePreview} onClick={() => setExpandPastePreview((expanded) => !expanded)}>
                      {expandPastePreview ? "Show less" : "Expand preview"}
                    </button>
                  </div>
                  <div className={`setup-preview-content${expandPastePreview ? " is-expanded" : ""}`}>
                    <p>{profileText.trim() || "Your pasted brand profile will appear here."}</p>
                  </div>
                </div>
                <div className="actions setup-actions">
                  <button className="primary" type="button" onClick={importProfile} disabled={importing || !profileText.trim()}>{importing ? "Building preview..." : "Preview brand"}</button>
                </div>
              </>
            ) : importSource === "website" ? (
              <>
                <label htmlFor="profile-url">Website URL</label>
                <FieldHint id="profile-url-hint">AI will read the public page and suggest profile details. Review every suggestion before saving.</FieldHint>
                <input id="profile-url" aria-describedby="profile-url-hint" type="url" value={profileUrl} onChange={(event) => { setProfileUrl(event.target.value); setDirty(true); }} placeholder="https://example.com" />
                <label htmlFor="website-audience">Target audience (optional)</label>
                <input id="website-audience" value={websiteAudience} onChange={(event) => { setWebsiteAudience(event.target.value); setDirty(true); }} placeholder="e.g. independent financial advisers" />
                <label htmlFor="website-offer">Product or service (optional)</label>
                <input id="website-offer" value={websiteOffer} onChange={(event) => { setWebsiteOffer(event.target.value); setDirty(true); }} placeholder="What you offer" />
                <label htmlFor="website-research">Research focus (optional)</label>
                <textarea id="website-research" value={websiteResearchFocus} onChange={(event) => { setWebsiteResearchFocus(event.target.value); setDirty(true); }} placeholder="Topics, market changes, or questions to research" rows={3} />
                <div className="setup-preview" aria-live="polite">
                  <h3>Website research preview</h3>
                  <dl>
                    <dt>Website</dt><dd>{profileUrl.trim() || "No website entered yet."}</dd>
                    {websiteAudience.trim() ? <><dt>Target audience</dt><dd>{websiteAudience}</dd></> : null}
                    {websiteOffer.trim() ? <><dt>Product or service</dt><dd>{websiteOffer}</dd></> : null}
                    {websiteResearchFocus.trim() ? <><dt>Research focus</dt><dd>{websiteResearchFocus}</dd></> : null}
                  </dl>
                </div>
                <div className="actions setup-actions">
                  <button className="primary" type="button" onClick={importProfile} disabled={importing || !profileUrl.trim()}>{importing ? "Building preview..." : "Preview brand"}</button>
                </div>
              </>
            ) : null}
          </section>

          {importSource === "manual" ? <>
          <label htmlFor="name">Brand name</label>
          <FieldHint id="name-hint">Enter the name as you want it displayed.</FieldHint>
          <input id="name" aria-describedby="name-hint" value={form.name} onChange={(event) => update("name", event.target.value)} required minLength={2} />

          <label htmlFor="website">Website</label>
          <FieldHint id="website-hint">Enter one full URL, such as https://example.com. Leave blank if you do not have a website.</FieldHint>
          <input id="website" aria-describedby="website-hint" value={form.website} onChange={(event) => update("website", event.target.value)} placeholder="https://" />

          <label htmlFor="industry">Industry</label>
          <FieldHint id="industry-hint">Use one short phrase, such as healthcare software.</FieldHint>
          <input id="industry" aria-describedby="industry-hint" value={form.industry} onChange={(event) => update("industry", event.target.value)} required minLength={2} />

          <label htmlFor="business">What the business does</label>
          <FieldHint id="business-hint">Write a few complete sentences. Use periods between sentences; commas belong inside a sentence.</FieldHint>
          <textarea id="business" aria-describedby="business-hint" value={form.business_description} onChange={(event) => update("business_description", event.target.value)} required minLength={10} />

          <label htmlFor="product">Product or service</label>
          <FieldHint id="product-hint">Describe what customers get and how it helps them. Use complete sentences.</FieldHint>
          <textarea id="product" aria-describedby="product-hint" value={form.product_description} onChange={(event) => update("product_description", event.target.value)} required minLength={10} />

          <label htmlFor="audience">Audience(s)</label>
          <FieldHint id="audience-hint">Enter one or more audiences separated by commas. Example: startup founders, small business owners, operations managers.</FieldHint>
          <input id="audience" aria-describedby="audience-hint" value={form.target_audience} onChange={(event) => update("target_audience", event.target.value)} required />

          <label htmlFor="problems">Audience problems</label>
          <FieldHint id="problems-hint">Put each problem on a separate line. Write each as a sentence ending in a period.</FieldHint>
          <textarea id="problems" aria-describedby="problems-hint" value={form.problems} onChange={(event) => update("problems", event.target.value)} />

          <label htmlFor="questions">Questions your audience asks</label>
          <FieldHint id="questions-hint">Put each question on a separate line and end it with a question mark.</FieldHint>
          <textarea id="questions" aria-describedby="questions-hint" value={form.questions} onChange={(event) => update("questions", event.target.value)} />

          <label htmlFor="topics">Topics of interest</label>
          <FieldHint id="topics-hint">Separate topics with commas. Example: onboarding, workflow automation, customer support.</FieldHint>
          <input id="topics" aria-describedby="topics-hint" value={form.topics} onChange={(event) => update("topics", event.target.value)} />

          <section className="brand-section">
            <div className="brand-section-heading">
              <div>
                <label className="section-label">Content pillars</label>
                <FieldHint id="pillars-hint">Add the main themes your brand wants to post about. Give each pillar a name and a short description.</FieldHint>
              </div>
              <button className="ghost" type="button" onClick={() => update("pillars", [...form.pillars, { name: "", description: "" }])}>Add pillar</button>
            </div>
            <div className="pillar-grid">
              {form.pillars.map((pillar, index) => (
                <article className="pillar-card" key={index}>
                  <div className="row spread">
                    <h3>Content pillar {index + 1}</h3>
                    {form.pillars.length > 1 ? <button className="text-button" type="button" onClick={() => update("pillars", form.pillars.filter((_, i) => i !== index))}>Remove</button> : null}
                  </div>
                  <label htmlFor={`pillar-${index}`}>Pillar name</label>
                  <FieldHint id={`pillar-${index}-hint`}>Use a short name, such as Customer education.</FieldHint>
                  <input id={`pillar-${index}`} aria-describedby={`pillar-${index}-hint`} value={pillar.name} onChange={(event) => update("pillars", form.pillars.map((item, i) => i === index ? { ...item, name: event.target.value } : item))} required minLength={2} />
                  <label htmlFor={`pillar-description-${index}`}>Description</label>
                  <FieldHint id={`pillar-description-${index}-hint`}>Explain what belongs in this topic.</FieldHint>
                  <textarea id={`pillar-description-${index}`} aria-describedby={`pillar-description-${index}-hint`} value={pillar.description} onChange={(event) => update("pillars", form.pillars.map((item, i) => i === index ? { ...item, description: event.target.value } : item))} />
                </article>
              ))}
            </div>
          </section>

          <label htmlFor="goal">Primary goal</label>
          <FieldHint id="goal-hint">Choose the main result you want your content to support.</FieldHint>
          <select id="goal" aria-describedby="goal-hint" value={form.goal} onChange={(event) => update("goal", event.target.value)}>
            {goalOptions.map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}
          </select>

          <ChoiceField label="Preferred platforms" hint="Select every platform you plan to use." options={platformOptions} selected={form.platforms} onToggle={(value) => toggleChoice("platforms", value)} />
          <ChoiceField label="Tone(s)" hint="Select all tones that fit your brand voice." options={toneOptions} selected={form.tones} onToggle={(value) => toggleChoice("tones", value)} />

          <label htmlFor="use">Words or phrases to use</label>
          <FieldHint id="use-hint">Separate entries with commas. Example: practical, clear explanations.</FieldHint>
          <input id="use" aria-describedby="use-hint" value={form.words_to_use} onChange={(event) => update("words_to_use", event.target.value)} />

          <label htmlFor="avoid">Words or phrases to avoid</label>
          <FieldHint id="avoid-hint">Separate entries with commas. Example: synergy, game-changing.</FieldHint>
          <input id="avoid" aria-describedby="avoid-hint" value={form.words_to_avoid} onChange={(event) => update("words_to_avoid", event.target.value)} />

          <label htmlFor="feeds">RSS feeds</label>
          <FieldHint id="feeds-hint">An RSS feed is a URL that lists new articles from a website. Paste one feed URL per line (not the website homepage); leave blank if you do not have feed URLs.</FieldHint>
          <textarea id="feeds" aria-describedby="feeds-hint" value={form.rss_feeds} onChange={(event) => update("rss_feeds", event.target.value)} placeholder="https://example.com/feed.xml" />

          <label htmlFor="window">Research window (hours)</label>
          <FieldHint id="window-hint">How far back to look for sources. Enter a whole number from 1 to 720.</FieldHint>
          <input id="window" aria-describedby="window-hint" type="number" min={1} max={720} value={form.time_window_hours} onChange={(event) => update("time_window_hours", Number(event.target.value))} />

          <label className="checkbox-label">
            <input type="checkbox" checked={form.enable_hacker_news} onChange={(event) => update("enable_hacker_news", event.target.checked)} /> Include Hacker News in research
          </label>

          <div className="grid two">
            <div>
              <label htmlFor="weekday">Posting weekday (0 = Monday)</label>
              <FieldHint id="weekday-hint">Choose a number from 0 (Monday) to 6 (Sunday).</FieldHint>
              <input id="weekday" aria-describedby="weekday-hint" type="number" min={0} max={6} value={form.weekday} onChange={(event) => update("weekday", Number(event.target.value))} />
            </div>
            <div>
              <label htmlFor="hour">Posting hour</label>
              <FieldHint id="hour-hint">Use 24-hour time: 0 is midnight, 13 is 1 PM, and 23 is 11 PM.</FieldHint>
              <input id="hour" aria-describedby="hour-hint" type="number" min={0} max={23} value={form.hour} onChange={(event) => update("hour", Number(event.target.value))} />
            </div>
          </div>
          <label htmlFor="timezone">Timezone</label>
          <FieldHint id="timezone-hint">Enter one timezone, such as Africa/Lagos or America/New_York.</FieldHint>
          <input id="timezone" aria-describedby="timezone-hint" value={form.timezone} onChange={(event) => update("timezone", event.target.value)} />

          <div className="actions">
            <button className="primary" type="submit">Preview brand</button>
            {brandId ? <button className="ghost" type="button" onClick={() => { setForm(emptyForm()); setBrandId(null); setDirty(true); setError(""); }}>Start a new brand</button> : null}
          </div>
          </> : null}
        </form>
      )}
    </Shell>
  );
}

function BrandPreview({
  form,
  brandId,
  confirmDelete,
  deleting,
  saving,
  onClose,
  onEdit,
  onSave,
  onDeletePrompt,
  onCancelDelete,
  onDelete,
}: {
  form: BrandForm;
  brandId: string | null;
  confirmDelete: boolean;
  deleting: boolean;
  saving: boolean;
  onClose: () => void;
  onEdit: () => void;
  onSave: () => void;
  onDeletePrompt: () => void;
  onCancelDelete: () => void;
  onDelete: () => void;
}) {
  return (
    <section className="card brand-preview">
      <button className="preview-close" type="button" aria-label="Close preview and return to editing" onClick={onClose}>&#215;</button>
      <p className="brand-mark">Brand preview</p>
      <h2>{form.name || "Untitled brand"}</h2>
      {form.website ? <p><a href={form.website} target="_blank" rel="noreferrer">{form.website}</a></p> : null}
      <PreviewField label="Industry">{form.industry}</PreviewField>
      <PreviewField label="What the business does">{form.business_description}</PreviewField>
      <PreviewField label="Product or service">{form.product_description}</PreviewField>
      <PreviewList label="Audience(s)" items={splitCommaList(form.target_audience)} numbered />
      <PreviewList label="Audience problems" items={splitLines(form.problems)} />
      <PreviewList label="Questions your audience asks" items={splitLines(form.questions)} />
      <PreviewList label="Topics of interest" items={splitCommaList(form.topics)} numbered />
      <section className="preview-field">
        <h3>Content pillars</h3>
        <div className="pillar-grid">
          {form.pillars.filter((pillar) => clean(pillar.name)).map((pillar, index) => (
            <article className="pillar-card" key={`${pillar.name}-${index}`}>
              <h4>{index + 1}. {pillar.name}</h4>
              {pillar.description ? <p>{pillar.description}</p> : <p className="muted">No description provided.</p>}
            </article>
          ))}
        </div>
      </section>
      <PreviewField label="Primary goal">{form.goal.replaceAll("_", " ")}</PreviewField>
      <PreviewList label="Preferred platforms" items={form.platforms} />
      <PreviewList label="Tone(s)" items={form.tones} />
      <PreviewList label="Words or phrases to use" items={splitCommaList(form.words_to_use)} />
      <PreviewList label="Words or phrases to avoid" items={splitCommaList(form.words_to_avoid)} />
      <PreviewList label="RSS feeds" items={splitLines(form.rss_feeds)} />
      <PreviewField label="Research window">{form.time_window_hours} hours</PreviewField>
      <PreviewField label="Hacker News">{form.enable_hacker_news ? "Included in research" : "Not included"}</PreviewField>
      <PreviewField label="Posting cadence">{`Every ${["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][form.weekday] || "Monday"} at ${String(form.hour).padStart(2, "0")}:00 (${form.timezone})`}</PreviewField>

      {confirmDelete ? (
        <div className="delete-confirm" role="alert">
          <p>Delete this brand and its saved profile? This cannot be undone.</p>
          <div className="brand-actions">
            <button className="ghost" type="button" onClick={onCancelDelete} disabled={deleting}>Cancel</button>
            <button className="warn" type="button" onClick={onDelete} disabled={deleting}>{deleting ? "Deleting..." : "Confirm delete"}</button>
          </div>
        </div>
      ) : null}

      <div className="brand-actions">
        <button className="ghost" type="button" onClick={onEdit}>Edit</button>
        <button className="primary" type="button" onClick={onSave} disabled={saving}>{saving ? "Saving..." : brandId ? "Save changes" : "Save brand"}</button>
        {brandId ? <button className="warn" type="button" onClick={onDeletePrompt}>Delete brand</button> : null}
      </div>
    </section>
  );
}

function ChoiceField({ label, hint, options, selected, onToggle }: {
  label: string;
  hint: string;
  options: string[];
  selected: string[];
  onToggle: (value: string) => void;
}) {
  const id = label.toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return (
    <fieldset className="choice-field" aria-describedby={`${id}-hint`}>
      <legend>{label}</legend>
      <FieldHint id={`${id}-hint`}>{hint}</FieldHint>
      <div className="choice-grid">
        {options.map((option) => (
          <label className="choice-option" key={option}>
            <input type="checkbox" checked={selected.includes(option)} onChange={() => onToggle(option)} />
            <span>{option.replaceAll("_", " ")}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function FieldHint({ id, children }: { id: string; children: React.ReactNode }) {
  return <p id={id} className="field-hint">{children}</p>;
}

function PreviewField({ label, children }: { label: string; children: React.ReactNode }) {
  return <section className="preview-field"><h3>{label}</h3><p>{children || <span className="muted">Not provided</span>}</p></section>;
}

function PreviewList({ label, items, numbered = false }: { label: string; items: string[]; numbered?: boolean }) {
  const List = numbered ? "ol" : "ul";
  return (
    <section className="preview-field">
      <h3>{label}</h3>
      {items.length ? <List>{items.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</List> : <p className="muted">Not provided</p>}
    </section>
  );
}
