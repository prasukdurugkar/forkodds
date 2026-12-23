"use client";

import { useEffect, useState } from "react";
import type { Heading } from "@/lib/markdown";
import styles from "./Docs.module.css";

/** The headings of the page, with the one being read marked. */
export function Contents({ headings }: { headings: Heading[] }) {
  const [reading, setReading] = useState(headings[0]?.id);

  useEffect(() => {
    const seen = new Set<string>();
    const watcher = new IntersectionObserver(
      (entries) => {
        for (const { target, isIntersecting } of entries) {
          if (isIntersecting) seen.add(target.id);
          else seen.delete(target.id);
        }
        const first = headings.find(({ id }) => seen.has(id));
        if (first) setReading(first.id);
      },
      { rootMargin: "-70px 0px -60% 0px" },
    );
    for (const { id } of headings) {
      const element = document.getElementById(id);
      if (element) watcher.observe(element);
    }
    return () => watcher.disconnect();
  }, [headings]);

  if (headings.length < 2) return null;
  return (
    <nav className={styles.contents} aria-labelledby="on-this-page">
      <p id="on-this-page">On this page</p>
      {headings.map(({ id, text, depth }) => (
        <a key={id} href={`#${id}`} data-depth={depth} aria-current={reading === id ? "location" : undefined}>
          {text}
        </a>
      ))}
    </nav>
  );
}
