"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, clearSession, saveSession, token, workspaceId, Workspace } from "@/lib/api";
import ConnectAiModal from "@/components/ConnectAiModal";
import LoadingScreen from "@/components/LoadingScreen";
import Image from "next/image";

const links = [
  { href: "/", label: "Overview" },
  { href: "/research", label: "Research" },
  { href: "/opportunities", label: "Opportunities" },
  { href: "/assistant", label: "Assistant" },
  { href: "/content", label: "Content" },
  { href: "/sources", label: "Sources" },
  { href: "/publishing", label: "Publishing" },
  { href: "/analytics", label: "Analytics" },
  { href: "/brand", label: "Brand" },
  { href: "/repurpose", label: "Repurpose" },
  { href: "/integrations", label: "Integrations" },
  { href: "/settings/ai", label: "AI Settings" },
];

export default function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const [connectAiOpen, setConnectAiOpen] = useState(false);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [activeWs, setActiveWs] = useState<string>("");
  const [sidebarOpen, setSidebarOpen] = useState(false);

  useEffect(() => {
    if (!token()) {
      router.replace("/login");
      return;
    }
    setActiveWs(workspaceId() || "");
    api<{ workspaces: Workspace[] }>("/api/v1/workspaces")
      .then((data) => {
        setWorkspaces(data.workspaces || []);
        if (!workspaceId() && data.workspaces?.[0]) {
          saveSession(token()!, data.workspaces[0].id);
          setActiveWs(data.workspaces[0].id);
        }
      })
      .catch(() => {});
    setReady(true);
  }, [router]);

  function switchWorkspace(nextId: string) {
    const t = token();
    if (!t || !nextId) return;
    saveSession(t, nextId);
    setActiveWs(nextId);
    window.location.reload();
  }

  if (!ready) return <LoadingScreen />;

  return (
    <main className="shell">
      <aside className={`app-sidebar${sidebarOpen ? " sidebar-open" : ""}`}>
        <div className="nav-brand">
          <Image className="navbar-logo" src="/buffer-logo.png" alt="Buffer" width={28} height={28} />
          <div className="brand-mark">Content Radar</div>
        </div>
        <nav id="primary-navigation" className={sidebarOpen ? "sidebar-open" : ""}>
          {links.map((link) => <Link key={link.href} href={link.href} className={pathname === link.href ? "active" : ""} onClick={() => setSidebarOpen(false)}>{link.label}</Link>)}
        </nav>
        <div className="sidebar-footer">
          {workspaces.length > 0 ? <select aria-label="Switch workspace" value={activeWs} onChange={(e) => switchWorkspace(e.target.value)}>{workspaces.map((ws) => <option key={ws.id} value={ws.id} title={ws.name}>{ws.name.trim().split(/\s+/).slice(0, 2).join(" ")}</option>)}</select> : null}
        </div>
      </aside>
      <section className="shell-main">
        <header className="top">
          <div className="top-heading">
            <button type="button" className="sidebar-toggle mobile-sidebar-toggle" aria-label={sidebarOpen ? "Close navigation" : "Open navigation"} aria-expanded={sidebarOpen} aria-controls="primary-navigation" onClick={() => setSidebarOpen((open) => !open)}>
              <svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <path d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            </button>
            <h1>{title}</h1>
          </div>
          <div className="row top-actions" style={{ gap: 12 }}>
            <button type="button" className="primary" onClick={() => setConnectAiOpen(true)}>Ask AI</button>
            <a className="top-signout" href="/login" onClick={(event) => { event.preventDefault(); clearSession(); router.push("/login"); }}>Sign out</a>
          </div>
        </header>
        {sidebarOpen ? <button className="sidebar-backdrop" aria-label="Close navigation" onClick={() => setSidebarOpen(false)} /> : null}
        {children}
      </section>
      <ConnectAiModal open={connectAiOpen} onClose={() => setConnectAiOpen(false)} />
    </main>
  );
}
