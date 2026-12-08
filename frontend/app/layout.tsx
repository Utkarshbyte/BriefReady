import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./base.css";
import "./visual.css";

export const metadata: Metadata = {
  title: "BriefReady — Scope review",
  description: "Trace requirements to the client's words and see what changed between versions.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en" suppressHydrationWarning><body>{children}</body></html>;
}
