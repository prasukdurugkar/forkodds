"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import styles from "./Docs.module.css";

export interface Group {
  name: string;
  guides: { slug: string; name: string }[];
}

/** The list of guides: beside the page when there is room, in a drawer when there isn't. */
export function Guides({ groups }: { groups: Group[] }) {
  const path = usePathname();
  const drawer = useRef<HTMLDetailsElement>(null);
  const current = groups.flatMap((group) => group.guides).find(({ slug }) => path === `/docs/${slug}/`);

  const close = () => {
    if (drawer.current) drawer.current.open = false;
  };
  useEffect(close, [path]);

  const list = groups.map(({ name, guides }) => (
    <section key={name}>
      <h2>{name}</h2>
      <ul>
        {guides.map((guide) => (
          <li key={guide.slug}>
            <Link
              href={`/docs/${guide.slug}/`}
              aria-current={guide === current ? "page" : undefined}
              onClick={close}
            >
              {guide.name}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  ));

  return (
    <>
      <nav className={styles.guides} aria-label="Guides">
        {list}
      </nav>
      <details ref={drawer} className={styles.drawer}>
        <summary>
          All guides<span>{current?.name}</span>
        </summary>
        <nav aria-label="Guides, small screens">{list}</nav>
      </details>
    </>
  );
}
