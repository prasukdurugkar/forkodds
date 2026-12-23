import { ArrowLeftIcon, ArrowRightIcon } from "@phosphor-icons/react/ssr";
import { toJsxRuntime } from "hast-util-to-jsx-runtime";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ViewTransition, type ComponentProps } from "react";
import { Fragment, jsx, jsxs } from "react/jsx-runtime";
import { Contents } from "@/components/docs/Contents";
import { Copy } from "@/components/docs/Copy";
import styles from "@/components/docs/Docs.module.css";
import { GROUPS, GUIDES, read, titleOf } from "@/lib/docs";
import { render } from "@/lib/markdown";
import { GITHUB } from "@/lib/site";

interface Props {
  params: Promise<{ slug: string }>;
}

export const dynamicParams = false;

export function generateStaticParams() {
  return GUIDES.map(({ slug }) => ({ slug }));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const guide = GUIDES.find((other) => other.slug === slug);
  return guide ? { title: titleOf(guide), description: guide.about } : {};
}

const components = {
  a: ({ href = "", ...rest }: ComponentProps<"a">) =>
    href.startsWith("/") ? <Link href={href} {...rest} /> : <a href={href} {...rest} />,
  table: (props: ComponentProps<"table">) => (
    <div className={styles.table} tabIndex={0} role="region" aria-label="Table">
      <table {...props} />
    </div>
  ),
  pre: ({ tabIndex: _, ...rest }: ComponentProps<"pre">) => (
    <div className={styles.code} data-code>
      <pre tabIndex={0} {...rest} />
      <Copy className={styles.copy} />
    </div>
  ),
  // The pictures are screenshots whose size isn't known here.
  img: ({ alt = "", ...rest }: ComponentProps<"img">) => <img alt={alt} loading="lazy" {...rest} />,
};

export default async function Page({ params }: Props) {
  const { slug } = await params;
  const place = GUIDES.findIndex((other) => other.slug === slug);
  const guide = GUIDES[place];
  if (!guide) notFound();
  const { page, headings } = await render(guide);
  const group = GROUPS.find(({ guides }) => guides.includes(guide));
  const before = GUIDES[place - 1];
  const after = GUIDES[place + 1];

  return (
    <>
      <main id="content" className={styles.page}>
        <ViewTransition key={slug} enter="page" default="none">
          <article>
            <p className={styles.group}>{group?.name}</p>
            <h1>{titleOf(guide)}</h1>
            <div className={styles.actions}>
              <Copy text={read(guide)}>Copy for an AI assistant</Copy>
              <a href={`${GITHUB}/blob/main/${guide.file}`}>Open on GitHub</a>
            </div>
            <div className={styles.prose}>{toJsxRuntime(page, { Fragment, jsx, jsxs, components })}</div>
          </article>
        </ViewTransition>
        <nav className={styles.turn} aria-label="Next and previous guide">
          {before && (
            <Link href={`/docs/${before.slug}/`} rel="prev">
              <ArrowLeftIcon size={20} aria-hidden />
              <span>
                Previous<b>{before.name}</b>
              </span>
            </Link>
          )}
          {after && (
            <Link href={`/docs/${after.slug}/`} rel="next">
              <span>
                Next<b>{after.name}</b>
              </span>
              <ArrowRightIcon size={20} aria-hidden />
            </Link>
          )}
        </nav>
      </main>
      <Contents headings={headings.filter(({ depth }) => depth <= (headings.length > 26 ? 2 : 3))} />
    </>
  );
}
