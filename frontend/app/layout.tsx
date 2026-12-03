import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Content Radar",
  description: "Research topics and send approved drafts to Buffer.",
  icons: { icon: "/buffer-logo.png" },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
