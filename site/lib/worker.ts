import { estimateOdds, randomness, split } from "@sim/odds.ts";
import { forkedDays, ordinaryDays, type ForkedDays, type OrdinaryDays } from "@sim/tester.ts";
import type { Rules } from "@sim/desk.ts";

/** `first` is the same test with a tenth of the days, so that nobody waits for an answer. */
export type Reply = { kind: "ordinary"; ordinary: OrdinaryDays } | { kind: "first" | "forked"; forked: ForkedDays };

const FIRST_COPIES = 1_000;

function test(rules: Rules) {
  const reply = (message: Reply) => postMessage(message);
  const random = randomness(crypto.getRandomValues(new Int32Array(1))[0]!);
  const ordinary = ordinaryDays(rules, random);
  reply({ kind: "ordinary", ordinary });

  // When forking finds no loss at all, a million plain days follow. The full test does that once.
  const reached = Array.from({ length: 4 }, () => split(rules, FIRST_COPIES, random)).some(({ chance }) => chance > 0);
  let first: ForkedDays | null = null;
  if (reached) {
    const { odds, losses } = estimateOdds(rules, FIRST_COPIES, ordinary.stepsPerDay, random);
    const segments: ForkedDays["segments"] = [];
    split(rules, 60, random, segments);
    first = { odds, segments, disaster: losses[Math.floor(random() * losses.length)] ?? null };
    reply({ kind: "first", forked: first });
  }
  const full = forkedDays(rules, ordinary.stepsPerDay, random);
  // The picture and the bad day stay as they are, so that nothing on the page starts over.
  const { segments, disaster } = first ?? full;
  reply({ kind: "forked", forked: { ...full, segments, disaster: disaster ?? full.disaster } });
}

addEventListener("message", ({ data }: MessageEvent<Rules>) => test(data));
