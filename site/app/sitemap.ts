import type { MetadataRoute } from "next";
import { GUIDES } from "@/lib/docs";
import { HOME } from "@/lib/site";

export const dynamic = "force-static";

export default function sitemap(): MetadataRoute.Sitemap {
  const pages = ["", "playground/", "evidence/", "docs/", ...GUIDES.map(({ slug }) => `docs/${slug}/`)];
  return pages.map((page) => ({ url: `${HOME}/${page}` }));
}
