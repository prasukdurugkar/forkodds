import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { history, LIMIT, ORDERS, startDay, type Rules } from "../src/desk.ts";
import { estimateOdds, losingFutures, picker, play, randomness, split, type Segment } from "../src/odds.ts";
import { forkedDays, ordinaryDays, rewindOdds } from "../src/tester.ts";
import { causes, judge, tellDay } from "../src/words.ts";
import { exactChance } from "./exact.ts";

const answers: { rules: Rules; chance: number }[] = JSON.parse(
  readFileSync(new URL("./exact.json", import.meta.url), "utf8"),
);
const robot = (change: Partial<Rules> = {}): Rules => ({
  onTimeout: "retry",
  reference: "new",
  ignores: 0.05,
  stopAfter: null,
  ...change,
});

test("every robot has exactly the odds that the Python version calculates", () => {
  assert.equal(answers.length, 96);
  for (const { rules, chance } of answers) {
    assert.ok(Math.abs(exactChance(rules) - chance) <= 1e-12 * chance, JSON.stringify(rules));
  }
});

test("forking and plain days agree", () => {
  const rules = robot({ onTimeout: "check" });
  const days = 40_000;
  const plain = losingFutures(startDay(), rules, days, randomness(1)) / days;
  const { odds } = estimateOdds(rules, 1_000, 22, randomness(2));
  const spread = Math.hypot(Math.sqrt((plain * (1 - plain)) / days), (odds.high - odds.low) / 4);
  assert.ok(Math.abs(plain - odds.chance) < 4 * spread);
});

test("a robot that cannot lose the limit gets a bound, not a promise of zero", () => {
  const { odds, disaster } = forkedDays(robot({ stopAfter: 1 }), 15, randomness(3));
  assert.equal(odds.chance, 0);
  assert.ok(odds.high > 0 && odds.high < 1 / 100_000);
  assert.equal(disaster, null);
  assert.equal(judge(odds, 4), "too many tickets");
  assert.equal(judge(odds, 1), "reached");
});

test("copies continue from the saved moment", () => {
  const segments: Segment[] = [];
  split(robot(), 60, randomness(4), segments);
  assert.ok(segments.some((segment) => segment.outcome === "lost"));
  for (const segment of segments) {
    if (segment.parent !== null) assert.equal(segment.begin, segments[segment.parent]!.end);
    assert.ok(history(segment.end).includes(segment.begin));
    assert.equal(segment.outcome === "lost", segment.end.lost >= LIMIT);
  }
});

test("the story of a day adds up to what was lost", () => {
  const random = randomness(5);
  for (const { rules } of answers.filter((_, index) => index % 7 === 0)) {
    for (let i = 0; i < 200; i++) {
      const day = play(startDay(), rules, picker(random));
      const story = tellDay(day);
      assert.equal(story.length, ORDERS.length);
      assert.equal(story.reduce((sum, ticket) => sum + ticket.lost, 0), day.lost);
      assert.equal(causes(day, rules).length > 0, day.lost > 0);
      if (day.lost < LIMIT) {
        // A ticket that already lost money is described by its loss, even if a person got it.
        const passed = story.filter((t) => t.outcome === "Passed to a person").length;
        const lossy = story.filter((t) => t.lost > 0).length;
        assert.ok(passed <= day.withPerson && day.withPerson <= passed + lossy);
        assert.ok(story.every((t) => !["Not reached", "Not finished"].includes(t.outcome)));
      }
    }
  }
});

test("rewinding shows disaster becoming certain", () => {
  const rules = robot();
  const { disaster } = forkedDays(rules, 22, randomness(6));
  const { losses, copies } = rewindOdds(disaster!, rules, randomness(7));
  assert.ok(losses[0]! / copies < 0.1);
  assert.equal(losses.at(-1), copies);
});

test("averages match the rules", () => {
  const { shown, ticketsPerDay } = ordinaryDays(robot({ onTimeout: "human", ignores: 0 }), randomness(8));
  assert.equal(shown.length, 1_000);
  // Six valid orders, each with a 1 in 5 chance of a timeout.
  assert.ok(Math.abs(ticketsPerDay - 1.2) < 0.04);
});
