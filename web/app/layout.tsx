import type { Metadata } from "next";
import "@fontsource-variable/manrope";
import "@fontsource/instrument-serif/latin-400-italic.css";
import "./globals.css";
import { SessionProvider } from "../components/auth";
import { Workspace } from "../components/workspace";

export const metadata: Metadata = {
  title: "M-PHISH X · Know before you trust.",
  description:
    "Investigate website origins, review observed evidence, and manage private phishing assessments.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <SessionProvider>
          <Workspace>{children}</Workspace>
        </SessionProvider>
      </body>
    </html>
  );
}
