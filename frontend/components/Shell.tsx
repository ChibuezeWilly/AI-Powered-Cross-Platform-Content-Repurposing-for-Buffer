"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { clearSession, token } from "@/lib/api";
import LoadingScreen from "@/components/LoadingScreen";
import Image from "next/image";

const links = [
  { href: "/", label: "Home" },
  { href: "/brand", label: "Brand" },
  { href: "/research", label: "Research" },
  { href: "/ideas", label: "Ideas" },
  { href: "/repurpose", label: "Repurpose" },
  { href: "/buffer", label: "Buffer" },
];

export default function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!token()) {
      router.replace("/login");
      return;
    }
    setReady(true);
  }, [router]);

  if (!ready) return <LoadingScreen />;

  return (
    <main className="shell">
      <header className="top">
        <div>
          <div className="nav-brand">
            <Image className="navbar-logo" src="/buffer-logo.png" alt="Buffer" width={28} height={28} />
            <div className="brand-mark">Content Radar</div>
          </div>
          <h1>{title}</h1>
        </div>
        <div>
          <nav>
            {links.map((link) => (
              <Link key={link.href} href={link.href} className={pathname === link.href ? "active" : ""}>
                {link.label}
              </Link>
            ))}
            <a
              href="/login"
              onClick={(event) => {
                event.preventDefault();
                clearSession();
                router.push("/login");
              }}
            >
              Sign out
            </a>
          </nav>
        </div>
      </header>
      {children}
    </main>
  );
}
