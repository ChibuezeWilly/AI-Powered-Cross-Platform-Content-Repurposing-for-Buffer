"use client";

import { FormEvent, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";

type Brand = {
  id: string;
  name: string;
  website: string;
  industry: string;
  business_description: string;
  product_description: string;
  target_audience: string;
  problems: string;
  questions: string;
  topics: string[];
  pillars: { name: string; description: string }[];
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

const empty = {
  name: "",
  website: "",
  industry: "",
  business_description: "",
  product_description: "",
  target_audience: "",
  problems: "",
  questions: "",
  topics: "",
  pillar_name: "",
  pillar_description: "",
  goal: "education",
  platform: "linkedin",
  tone: "educational",
  words_to_use: "",
  words_to_avoid: "",
  time_window_hours: 72,
  rss_feeds: "",
  enable_hacker_news: true,
  timezone: "UTC",
  weekday: 1,
  hour: 9,
};

export default function BrandPage() {
  const [form, setForm] = useState(empty);
  const [brandId, setBrandId] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ brands: Brand[] }>("/api/v1/brands")
      .then((data) => {
        const brand = data.brands[0];
        if (!brand) return;
        setBrandId(brand.id);
        setForm({
          ...empty,
          name: brand.name,
          website: brand.website,
          industry: brand.industry,
          business_description: brand.business_description,
          product_description: brand.product_description,
          target_audience: brand.target_audience,
          problems: brand.problems,
          questions: brand.questions,
          topics: (brand.topics || []).join(", "),
          pillar_name: brand.pillars[0]?.name || "",
          pillar_description: brand.pillars[0]?.description || "",
          goal: brand.goals[0] || "education",
          platform: brand.platforms[0] || "linkedin",
          tone: brand.tones[0] || "educational",
          words_to_use: (brand.words_to_use || []).join(", "),
          words_to_avoid: (brand.words_to_avoid || []).join(", "),
          time_window_hours: brand.time_window_hours,
          rss_feeds: (brand.rss_feeds || []).join("\n"),
          enable_hacker_news: brand.enable_hacker_news,
          timezone: brand.timezone,
          weekday: brand.cadence[0]?.weekday ?? 1,
          hour: brand.cadence[0]?.hour ?? 9,
        });
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  function set<K extends keyof typeof empty>(key: K, value: (typeof empty)[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    const payload = {
      name: form.name,
      website: form.website,
      industry: form.industry,
      business_description: form.business_description,
      product_description: form.product_description,
      target_audience: form.target_audience,
      problems: form.problems,
      questions: form.questions,
      topics: split(form.topics),
      pillars: [{ name: form.pillar_name, description: form.pillar_description }],
      goals: [form.goal],
      platforms: [form.platform],
      tones: [form.tone],
      words_to_use: split(form.words_to_use),
      words_to_avoid: split(form.words_to_avoid),
      time_window_hours: Number(form.time_window_hours),
      rss_feeds: form.rss_feeds.split(/\n+/).map((item) => item.trim()).filter(Boolean),
      enable_hacker_news: form.enable_hacker_news,
      enable_reddit: false,
      timezone: form.timezone,
      cadence: [{ platform: form.platform, weekday: Number(form.weekday), hour: Number(form.hour), minute: 0 }],
    };
    try {
      const path = brandId ? `/api/v1/brands/${brandId}` : "/api/v1/brands";
      const saved = await api<Brand>(path, { method: brandId ? "PUT" : "POST", body: JSON.stringify(payload) });
      setBrandId(saved.id);
      setMessage("Brand profile saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the brand.");
    }
  }

  return (
    <Shell title="Brand profile">
      <form className="card" onSubmit={onSubmit}>
        <p className="muted">This profile is the only brand context research and drafts are allowed to use.</p>
        <label htmlFor="name">Brand name</label>
        <input id="name" value={form.name} onChange={(event) => set("name", event.target.value)} required />
        <label htmlFor="website">Website</label>
        <input id="website" value={form.website} onChange={(event) => set("website", event.target.value)} placeholder="https://" />
        <label htmlFor="industry">Industry</label>
        <input id="industry" value={form.industry} onChange={(event) => set("industry", event.target.value)} required />
        <label htmlFor="business">What the business does</label>
        <textarea id="business" value={form.business_description} onChange={(event) => set("business_description", event.target.value)} required />
        <label htmlFor="product">Product</label>
        <textarea id="product" value={form.product_description} onChange={(event) => set("product_description", event.target.value)} required />
        <label htmlFor="audience">Audience</label>
        <input id="audience" value={form.target_audience} onChange={(event) => set("target_audience", event.target.value)} required />
        <label htmlFor="problems">Audience problems</label>
        <textarea id="problems" value={form.problems} onChange={(event) => set("problems", event.target.value)} />
        <label htmlFor="questions">Questions they ask</label>
        <textarea id="questions" value={form.questions} onChange={(event) => set("questions", event.target.value)} />
        <label htmlFor="topics">Topics, comma separated</label>
        <input id="topics" value={form.topics} onChange={(event) => set("topics", event.target.value)} />
        <label htmlFor="pillar">Content pillar</label>
        <input id="pillar" value={form.pillar_name} onChange={(event) => set("pillar_name", event.target.value)} required />
        <label htmlFor="pillar-desc">Pillar description</label>
        <input id="pillar-desc" value={form.pillar_description} onChange={(event) => set("pillar_description", event.target.value)} />
        <div className="grid two">
          <div>
            <label htmlFor="goal">Goal</label>
            <select id="goal" value={form.goal} onChange={(event) => set("goal", event.target.value)}>
              {["awareness", "engagement", "education", "lead_generation", "authority", "sales"].map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="platform">Platform</label>
            <select id="platform" value={form.platform} onChange={(event) => set("platform", event.target.value)}>
              {["linkedin", "x", "instagram", "facebook", "threads", "tiktok", "youtube", "bluesky", "mastodon", "pinterest"].map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </div>
        </div>
        <label htmlFor="tone">Tone</label>
        <select id="tone" value={form.tone} onChange={(event) => set("tone", event.target.value)}>
          {["professional", "conversational", "educational", "entertaining", "technical", "authoritative", "friendly", "bold"].map((item) => (
            <option key={item}>{item}</option>
          ))}
        </select>
        <label htmlFor="use">Words to use</label>
        <input id="use" value={form.words_to_use} onChange={(event) => set("words_to_use", event.target.value)} />
        <label htmlFor="avoid">Words to avoid</label>
        <input id="avoid" value={form.words_to_avoid} onChange={(event) => set("words_to_avoid", event.target.value)} />
        <label htmlFor="feeds">RSS feeds, one URL per line</label>
        <textarea id="feeds" value={form.rss_feeds} onChange={(event) => set("rss_feeds", event.target.value)} />
        <label htmlFor="window">Research window, hours</label>
        <input id="window" type="number" min={1} max={720} value={form.time_window_hours} onChange={(event) => set("time_window_hours", Number(event.target.value))} />
        <label>
          <input type="checkbox" checked={form.enable_hacker_news} onChange={(event) => set("enable_hacker_news", event.target.checked)} /> Hacker News
        </label>
        <div className="grid two">
          <div>
            <label htmlFor="weekday">Cadence weekday (0 Monday)</label>
            <input id="weekday" type="number" min={0} max={6} value={form.weekday} onChange={(event) => set("weekday", Number(event.target.value))} />
          </div>
          <div>
            <label htmlFor="hour">Hour</label>
            <input id="hour" type="number" min={0} max={23} value={form.hour} onChange={(event) => set("hour", Number(event.target.value))} />
          </div>
        </div>
        <label htmlFor="tz">Timezone</label>
        <input id="tz" value={form.timezone} onChange={(event) => set("timezone", event.target.value)} />
        {error ? <p className="error">{error}</p> : null}
        {message ? <p className="ok">{message}</p> : null}
        <div className="actions">
          <button className="primary" type="submit">{brandId ? "Update brand" : "Save brand"}</button>
        </div>
      </form>
    </Shell>
  );
}

function split(value: string) {
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}
