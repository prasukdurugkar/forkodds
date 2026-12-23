import path from "node:path";
import rehypeShiki from "@shikijs/rehype";
import GithubSlugger from "github-slugger";
import type { Element, ElementContent, Root as Page } from "hast";
import type { Root as Text, RootContent } from "mdast";
import rehypeSlug from "rehype-slug";
import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import remarkRehype from "remark-rehype";
import { createCssVariablesTheme } from "shiki";
import { unified } from "unified";
import { GUIDES, read, type Guide } from "./docs.ts";
import { file, GITHUB } from "./site.ts";

/** Turns a guide into a page. The files stay ordinary GitHub markdown. */

export interface Heading {
  depth: number;
  text: string;
  id: string;
}

const theme = createCssVariablesTheme({ name: "plate", variablePrefix: "--shiki-", fontStyle: false });

const parser = unified().use(remarkParse).use(remarkGfm);

const writer = unified()
  .use(remarkRehype)
  .use(rehypeSlug)
  .use(rehypeShiki, {
    theme,
    defaultLanguage: "text",
    fallbackLanguage: "text",
    langs: ["bash", "powershell", "toml", "python", "javascript", "json", "yaml", "nginx", "diff", "ini"],
    langAlias: { sh: "bash", js: "javascript", yml: "yaml" },
  });

/** Where a link in `guide` leads on this site. Files that aren't guides open on GitHub. */
export function resolve(link: string, guide: Guide): string {
  if (/^(https?:|mailto:|#)/.test(link)) {
    const inRepository = link.startsWith(`${GITHUB}/blob/main/`) && link.slice(GITHUB.length + 11);
    if (!inRepository) return link;
    const [target = "", anchor] = inRepository.split("#");
    const known = GUIDES.find((other) => other.file === target);
    return known ? `/docs/${known.slug}/${anchor ? `#${anchor}` : ""}` : link;
  }
  const [target = "", anchor] = link.split("#");
  const place = path.posix.join(path.posix.dirname(guide.file), target);
  const known = GUIDES.find((other) => other.file === place);
  const end = anchor ? `#${anchor}` : "";
  if (known) return `/docs/${known.slug}/${end}`;
  if (place === "README.md" && anchor === "your-claude-key") return "/docs/quickstart/";
  return `${GITHUB}/blob/main/${place}${end}`;
}

function visit(node: { children?: unknown[] }, see: (node: RootContent) => void): void {
  for (const child of (node.children ?? []) as RootContent[]) {
    see(child);
    visit(child as { children?: unknown[] }, see);
  }
}

function plain(node: unknown): string {
  const { value, children } = node as { value?: string; children?: unknown[] };
  return value ?? (children ?? []).map(plain).join("");
}

function parse(guide: Guide): Text {
  const tree = parser.parse(read(guide));
  tree.children = tree.children.filter((node) => !(node.type === "heading" && node.depth === 1));
  visit(tree, (node) => {
    if (node.type === "link" || node.type === "definition") node.url = resolve(node.url, guide);
    if (node.type === "image" && !node.url.startsWith("http")) {
      node.url = file(`/pictures/${path.posix.basename(node.url)}`);
    }
  });
  return tree;
}

export async function render(guide: Guide): Promise<{ page: Page; headings: Heading[] }> {
  const tree = parse(guide);
  const page = (await writer.run(tree)) as Page;
  for (const node of page.children) if (node.type === "element") markAlert(node);
  return { page, headings: headingsOf(tree) };
}

/** `> [!NOTE]` is how GitHub writes a note, a tip or a warning. */
function markAlert(node: Element): void {
  if (node.tagName !== "blockquote") return;
  const first = node.children.find((child): child is Element => child.type === "element");
  const text = first?.children[0];
  if (text?.type !== "text") return;
  const kind = /^\[!(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]\s*/.exec(text.value);
  if (!kind) return;
  text.value = text.value.slice(kind[0].length);
  const rest: ElementContent[] = first!.children;
  if (rest[0]?.type === "text" && !rest[0].value) rest.shift();
  node.properties = { ...node.properties, "data-kind": kind[1]!.toLowerCase() };
}

export function headingsOf(tree: Text): Heading[] {
  const slugger = new GithubSlugger();
  return tree.children.flatMap((node) => {
    if (node.type !== "heading") return [];
    const text = plain(node);
    return [{ depth: node.depth, text, id: slugger.slug(text) }];
  });
}

export interface Part {
  id: string;
  guide: string;
  heading: string;
  address: string;
  text: string;
}

/** A guide in pieces, one for each heading, for the search. */
export function parts(guide: Guide): Part[] {
  const slugger = new GithubSlugger();
  const found: Part[] = [
    { id: guide.slug, guide: guide.name, heading: "", address: `/docs/${guide.slug}/`, text: "" },
  ];
  for (const node of parse(guide).children) {
    if (node.type === "heading") {
      const heading = plain(node);
      const address = `/docs/${guide.slug}/#${slugger.slug(heading)}`;
      found.push({ id: address, guide: guide.name, heading, address, text: "" });
    } else {
      found.at(-1)!.text += ` ${plainText(node)}`;
    }
  }
  return found.map((part) => ({ ...part, text: part.text.replace(/\s+/g, " ").trim() }));
}

/** Like `plain`, with a space between table cells and list items. */
function plainText(node: unknown): string {
  const { value, children, type } = node as { value?: string; children?: unknown[]; type: string };
  if (value !== undefined) return value;
  const between = ["paragraph", "tableCell", "heading"].includes(type) ? "" : " ";
  return (children ?? []).map(plainText).join(between);
}
