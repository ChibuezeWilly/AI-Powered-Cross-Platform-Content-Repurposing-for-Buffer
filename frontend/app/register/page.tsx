"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { FormEvent, useState } from "react";
import { api, saveSession, Workspace } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const data = await api<{ access_token: string }>("/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({ name, email, password }),
      });
      saveSession(data.access_token);
      const me = await api<{ workspaces: Workspace[] }>("/api/v1/auth/me");
      if (me.workspaces[0]) saveSession(data.access_token, me.workspaces[0].id);
      router.push("/brand");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the account.");
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-100 px-4 py-8 font-sans sm:px-6">
      <div className="grid w-full max-w-5xl overflow-hidden rounded-3xl bg-white shadow-xl shadow-slate-900/10 md:grid-cols-2">
        <aside className="relative flex min-h-64 flex-col justify-between overflow-hidden bg-teal-950 p-8 text-white sm:p-10 md:min-h-[600px]">
          <div className="absolute -right-24 -top-24 h-72 w-72 rounded-full border border-white/10" />
          <div className="absolute -right-12 -top-12 h-48 w-48 rounded-full border border-white/10" />
          <div className="relative">
            <div className="flex items-center gap-3">
              <Image src="/buffer-logo.png" alt="Buffer" width={40} height={40} className="h-10 w-10 object-contain" priority />
              <span className="text-sm font-semibold tracking-wide text-teal-50">Content Radar</span>
            </div>
            <div className="mt-12 max-w-sm md:mt-24">
              <p className="text-xs font-semibold uppercase tracking-[0.2em] text-teal-300">A clearer content workflow</p>
              <h2 className="mt-4 text-3xl font-semibold leading-tight tracking-tight text-white sm:text-4xl">Start with what matters to your audience.</h2>
              <p className="mt-5 text-base leading-7 text-teal-100/75">Build your brand context, discover relevant research, and turn the strongest ideas into drafts.</p>
            </div>
          </div>
          <p className="relative mt-10 text-sm text-teal-100/60">Thoughtful research. Content you can stand behind.</p>
        </aside>

        <section className="flex items-center px-6 py-10 sm:px-12 md:px-14">
          <form className="w-full max-w-md" onSubmit={onSubmit}>
            <p className="text-sm font-medium text-teal-800">Get started</p>
            <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-950">Create your account</h1>
            <p className="mt-3 text-sm leading-6 text-slate-500">Set up your workspace and start shaping better content.</p>

            <div className="mt-8 space-y-5">
              <div>
                <label className="mb-2 mt-0 block normal-case text-sm font-medium tracking-normal text-slate-700" htmlFor="name">Your name</label>
                <input className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-700 focus:outline-none focus:ring-4 focus:ring-teal-700/10" id="name" autoComplete="name" placeholder="Jane Smith" value={name} onChange={(event) => setName(event.target.value)} required />
              </div>
              <div>
                <label className="mb-2 mt-0 block normal-case text-sm font-medium tracking-normal text-slate-700" htmlFor="email">Email address</label>
                <input className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-700 focus:outline-none focus:ring-4 focus:ring-teal-700/10" id="email" type="email" autoComplete="email" placeholder="you@company.com" value={email} onChange={(event) => setEmail(event.target.value)} required />
              </div>
              <div>
                <label className="mb-2 mt-0 block normal-case text-sm font-medium tracking-normal text-slate-700" htmlFor="password">Password</label>
                <input className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-700 focus:outline-none focus:ring-4 focus:ring-teal-700/10" id="password" type="password" autoComplete="new-password" minLength={8} placeholder="At least 8 characters" value={password} onChange={(event) => setPassword(event.target.value)} required />
              </div>
            </div>
            {error ? <p className="mt-4 rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">{error}</p> : null}
            <button className="mt-7 flex w-full items-center justify-center rounded-xl bg-teal-800 px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-teal-900 focus:outline-none focus:ring-4 focus:ring-teal-700/20" type="submit">Create account</button>
            <p className="mt-6 text-center text-sm text-slate-500">Already have an account? <Link className="font-semibold text-teal-800 hover:text-teal-950" href="/login">Sign in</Link></p>
          </form>
        </section>
      </div>
    </main>
  );
}
