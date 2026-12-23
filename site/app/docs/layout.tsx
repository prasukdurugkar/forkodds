import type { ReactNode } from "react";
import styles from "@/components/docs/Docs.module.css";
import { Guides } from "@/components/docs/Guides";
import { GROUPS } from "@/lib/docs";

export default function DocsLayout({ children }: { children: ReactNode }) {
  const groups = GROUPS.map(({ name, guides }) => ({
    name,
    guides: guides.map(({ slug, name }) => ({ slug, name })),
  }));
  return (
    <div className={`wrap ${styles.frame}`}>
      <Guides groups={groups} />
      {children}
    </div>
  );
}
