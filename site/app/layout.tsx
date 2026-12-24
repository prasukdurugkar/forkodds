import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { Footer } from "@/components/Footer";
import { Header } from "@/components/Header";
import { Search } from "@/components/docs/Search";
import { THEME_SCRIPT } from "@/components/Theme";
import { file, HOME } from "@/lib/site";
import "./globals.css";

const about =
  "ForkOdds crash-tests your AI agent in a pretend world, finds the rare run that pays somebody twice, and tells you how often it would happen.";

export const metadata: Metadata = {
  metadataBase: new URL(`${HOME}/`),
  title: { default: "ForkOdds: crash tests for AI agents", template: "%s | ForkOdds" },
  description: about,
  // Each page names its own address on GitHub Pages, because there is a copy of this site elsewhere.
  alternates: { canonical: "./" },
  icons: { icon: file("/icon.svg") },
  openGraph: {
    type: "website",
    url: "./",
    siteName: "ForkOdds",
    images: [{ url: `${HOME}/card.png`, width: 1200, height: 630, alt: "ForkOdds: how often will your AI agent pay someone twice?" }],
  },
  twitter: { card: "summary_large_image" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f5f7fa" },
    { media: "(prefers-color-scheme: dark)", color: "#090c12" },
  ],
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        <a className="skip" href="#content">
          Skip to the content
        </a>
        <Header />
        {children}
        <Footer />
        <Search />
      </body>
    </html>
  );
}
