import type { Metadata } from "next";
import Link from "next/link";
import styles from "@/components/docs/Docs.module.css";
import { SearchButton } from "@/components/docs/Search";
import { GROUPS } from "@/lib/docs";

export const metadata: Metadata = {
  title: "Docs",
  description: "Guides for testing an AI agent with ForkOdds, from the first test to every setting.",
};

const PATHS = [
  { want: "I want to see what this does", slug: "quickstart", go: "Run a free test" },
  { want: "I have an agent that moves money or books things", slug: "agents", go: "Connect it" },
  { want: "My agent already paid somebody twice", slug: "fixes", go: "Fix it" },
  { want: "I'm deciding whether to trust these numbers", slug: "method", go: "Check the method" },
];

export default function Docs() {
  return (
    <main id="content" className={`${styles.page} ${styles.start}`}>
      <h1>Docs</h1>
      <SearchButton wide />
      <ul className={styles.paths}>
        {PATHS.map(({ want, slug, go }) => (
          <li key={slug}>
            <Link href={`/docs/${slug}/`}>
              <span>{want}</span>
              <b>{go}</b>
            </Link>
          </li>
        ))}
      </ul>
      {GROUPS.map(({ name, guides }) => (
        <section key={name} className={styles.shelf}>
          <h2>{name}</h2>
          <ul>
            {guides.map((guide) => (
              <li key={guide.slug}>
                <Link href={`/docs/${guide.slug}/`}>{guide.name}</Link>
                <p>{guide.about}</p>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </main>
  );
}
