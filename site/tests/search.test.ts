import assert from "node:assert/strict";
import { test } from "node:test";
import { GUIDES } from "../lib/docs.ts";
import { parts } from "../lib/markdown.ts";
import { around, IDEAS, indexOf } from "../lib/search.ts";

test("a result shows whole words around what was found", () => {
  const text = "The agent asks for a refund and the answer gets lost on the way, so it checks and then it asks again for the very same refund without a fixed key.";
  const shown = around({ text, terms: ["checks"] }, 60);
  assert.ok(shown.includes("checks"));
  const words = new Set(text.split(" "));
  for (const word of shown.replaceAll("...", "").split(" ")) assert.ok(words.has(word), `"${word}" is cut`);
  assert.equal(around({ text: "Short text.", terms: ["short"] }), "Short text.");
  assert.ok(around({ text, terms: ["nowhere"] }, 60).startsWith("The agent"));
  assert.ok(around({ text: "x".repeat(300), terms: ["xx"] }, 60).length <= 63);
});

test("every suggested word finds a guide", async () => {
  const index = await indexOf(GUIDES.flatMap(parts));
  for (const idea of IDEAS) assert.ok(index.search(idea).length > 0, `"${idea}" finds nothing`);
});
