import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Page not found", alternates: { canonical: null }, openGraph: null };

export default function NotFound() {
  return (
    <main id="content" className="wrap section">
      <h1 className="title">This page doesn’t exist</h1>
      <p className="lead">The address may be old, or have a typing mistake. The guides are all listed in the docs.</p>
      <p style={{ marginTop: "2rem" }}>
        <Link className="button" href="/docs/">
          Go to the docs
        </Link>
      </p>
    </main>
  );
}
