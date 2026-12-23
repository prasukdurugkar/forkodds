import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import type { Rules } from "../src/desk.ts";
import { estimateOdds, randomness } from "../src/odds.ts";

const answers: { rules: Rules; chance: number }[] = JSON.parse(
  readFileSync(new URL("./exact.json", import.meta.url), "utf8"),
);

test("the 95% range holds the true odds about 95% of the time", () => {
  const random = randomness(11);
  let held = 0;
  let tried = 0;
  for (const { rules, chance } of answers) {
    if (chance < 1e-5) continue;
    for (let i = 0; i < 4; i++) {
      const { odds } = estimateOdds(rules, 500, 22, random);
      tried++;
      if (odds.low <= chance && chance <= odds.high) held++;
    }
  }
  assert.ok(held / tried > 0.88, `${held} of ${tried}`);
});
