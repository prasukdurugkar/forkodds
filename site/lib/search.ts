import type MiniSearch from "minisearch";
import type { SearchResult } from "minisearch";
import type { Part } from "./markdown";

/** What people look for most. The search offers these before a word is typed. */
export const IDEAS = [
  "quickstart",
  "scan",
  "Stripe",
  "Razorpay",
  "Shopify",
  "LangGraph",
  "fixed key",
  "guard",
  "MCP",
  "GitHub",
  "cost",
];

/** The engine is only loaded when somebody searches. */
export async function indexOf(parts: Part[]): Promise<MiniSearch<Part>> {
  const { default: Engine } = await import("minisearch");
  const index = new Engine<Part>({
    fields: ["heading", "guide", "text"],
    storeFields: ["heading", "guide", "address", "text"],
    searchOptions: { boost: { heading: 4, guide: 2 }, prefix: true, fuzzy: 0.15, combineWith: "AND" },
  });
  index.addAll(parts);
  return index;
}

/** The words around the first match, so that a result shows why it was found. Never half a word. */
export function around({ text, terms }: Pick<SearchResult, "text" | "terms">, length = 130): string {
  const all = text as string;
  const lower = all.toLowerCase();
  const at = Math.min(...terms.map((term) => lower.indexOf(term)).filter((place) => place >= 0));
  const from = Number.isFinite(at) && at > 40 ? all.indexOf(" ", at - 40) + 1 : 0;
  const start = from > at ? at : from;
  const rest = all.slice(start);
  const end = rest.length > length ? rest.lastIndexOf(" ", length) : rest.length;
  return `${start ? "..." : ""}${rest.slice(0, end > 0 ? end : length)}${end < rest.length ? "..." : ""}`;
}
