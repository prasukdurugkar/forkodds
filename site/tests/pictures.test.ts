import assert from "node:assert/strict";
import { test } from "node:test";
import { danger, LIMIT, startDay, type Day, type Rules } from "../../web/src/desk.ts";
import { picker, play, randomness } from "../../web/src/odds.ts";
import { allClean, inHundred, runsToProve } from "../lib/chance.ts";

test("clean runs say as little as docs/CI.md says", () => {
  assert.equal(runsToProve(100), 368);
  assert.equal(runsToProve(1000), 3688);
  assert.equal(runsToProve(10_000), 36_887);
  assert.equal(inHundred(allClean(1000, 100)), "90 in 100");
  assert.equal(inHundred(0.9999), "more than 99 in 100");
  assert.equal(inHundred(1), "100 in 100");
});

test("the picture on the home page shows days that lost the money", async () => {
  const { draw, forked, nearest, wayTo } = await import("../lib/tracks.ts");
  const careful: Rules = { onTimeout: "wait", reference: "new", ignores: 0.05, stopAfter: null };
  const segments = forked(careful, 90, 11);
  const picture = draw(segments, 2, 11);
  assert.equal(picture.tracks.length, segments.length);
  assert.ok(picture.lost.length >= 2 && picture.lost.length <= 7);
  for (const track of picture.lost) {
    assert.ok(track.segment.end.lost >= LIMIT);
    const way = wayTo(track, picture.tracks);
    assert.equal(way[0]!.segment.parent, null, "a loss can be followed back to the morning");
    assert.equal(way.at(-1), track);
  }
  const byId = new Map(picture.tracks.map((track) => [track.segment.id, track]));
  for (const { points, segment } of picture.tracks) {
    assert.ok(points.every(Number.isFinite));
    const before = segment.parent === null ? [0.015, 0.5] : byId.get(segment.parent)!.points.slice(-2);
    assert.ok(Math.hypot(points[0]! - before[0]!, points[1]! - before[1]!) < 1e-6, "a copy starts where its day was saved");
  }
  const [lost] = picture.lost;
  const { points } = lost!;
  assert.equal(nearest([lost!], points.at(-2)!, points.at(-1)!, 2, 0.05), lost);
});

const near = (measured: number, shown: number, part: number) =>
  assert.ok(Math.abs(measured / shown - 1) < part, `measured 1 in ${measured.toFixed(1)}, the page says ${shown}`);

test("the three steps on the home page have the odds that it shows", () => {
  const careful: Rules = { onTimeout: "wait", reference: "new", ignores: 0.05, stopAfter: null };
  const pick = picker(randomness(8));
  const days = 60_000;
  let starts: Day[] = [startDay()];
  for (const [level, shown] of [[0.2, 3], [0.6, 23], [Infinity, 91]] as const) {
    const reached: Day[] = [];
    for (let i = 0; i < days; i++) {
      const day = play(starts[i % starts.length]!, careful, pick, level);
      if (level === Infinity ? day.lost >= LIMIT : danger(day) >= level) reached.push(day);
    }
    near(days / reached.length, shown, 0.1);
    starts = reached;
  }
});
