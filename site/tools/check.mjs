// Reads the finished site as a visitor would: every link and picture inside it has to lead somewhere,
// every page needs a title, a description and one main heading, and no text has a long dash.
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

const OUT = path.join(import.meta.dirname, "..", "out");
const BASE = process.env.BASE_PATH ?? "";
const unescape = (text) => text.replaceAll("&amp;", "&").replaceAll("&#x27;", "'").replaceAll("&quot;", '"');

const files = readdirSync(OUT, { recursive: true, encoding: "utf8" })
  .map((name) => name.replaceAll("\\", "/"))
  .filter((name) => name.endsWith(".html") && !name.startsWith("examples/"));
const pages = new Map(files.map((name) => [name, readFileSync(path.join(OUT, name), "utf8")]));
const ids = new Map([...pages].map(([name, html]) => [name, new Set([...html.matchAll(/ id="([^"]+)"/g)].map((m) => unescape(m[1])))]));
const problems = [];

for (const [name, html] of pages) {
  const body = html.replace(/<(script|style)[^>]*>.*?<\/\1>|<link rel="preconnect"[^>]*>/gs, "");
  for (const [, , address] of body.matchAll(/ (href|src)="([^"]*)"/g)) {
    const [where, anchor] = decodeURIComponent(unescape(address)).split("#");
    if (/^[a-z]+:/.test(where)) continue;
    if (where && !where.startsWith(`${BASE}/`)) {
      problems.push(`${name}: ${address} is outside ${BASE || "the site"}`);
      continue;
    }
    let target = where ? where.slice(BASE.length + 1).split("?")[0] : name;
    if (target === "" || target.endsWith("/")) target += "index.html";
    const file = path.join(OUT, target);
    if (!existsSync(file) || !statSync(file).isFile()) problems.push(`${name}: ${address} leads nowhere`);
    else if (anchor && ids.has(target) && !ids.get(target).has(anchor)) problems.push(`${name}: ${address} has no such part`);
  }
  if (!/<title>[^<]+<\/title>/.test(html)) problems.push(`${name}: no title`);
  if (!/<meta name="description" content="[^"]+"/.test(html)) problems.push(`${name}: no description`);
  const headings = body.match(/<h1[ >]/g)?.length ?? 0;
  if (headings !== 1) problems.push(`${name}: ${headings} main headings`);
  const dash = body.replace(/<pre.*?<\/pre>/gs, "").replace(/<[^>]+>/g, "").match(/.{0,40}[\u2013\u2014].{0,40}/);
  if (dash) problems.push(`${name}: a long dash in "${dash[0]}"`);
}

if (problems.length) {
  console.error(`${problems.length} problems in the finished site:\n${problems.join("\n")}`);
  process.exit(1);
}
console.log(`Checked ${pages.size} pages: every link leads somewhere.`);
