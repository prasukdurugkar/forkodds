/** Plain testing, and testing by forking. `docs/METHOD.md` explains why both are unbiased. */

import { danger, isOver, LIMIT, startDay, step, type Day, type Pick, type Rules } from "./desk.ts";

export interface Odds {
  chance: number;
  /** A 95% range. When no failure was seen, `chance` and `low` are 0. */
  low: number;
  high: number;
  /** The work done, counted in ordinary days. */
  days: number;
  /** How many ordinary days would give an equally precise answer. Null when unknown. */
  plainDays: number | null;
}

/** One stretch of a day between two forks. */
export interface Segment {
  id: number;
  parent: number | null;
  stage: number;
  begin: Day;
  end: Day;
  outcome: "ended" | "forked" | "lost";
}

/** Danger scores at which a day is saved and copied. */
export const LEVELS = [0.2, 0.4, 0.6, 0.8];

const REPEATS = 40;
/** Student's t for a 95% range from 40 repeats. */
const T_95 = 2.0227;

/** Random numbers from a seed (the sfc32 generator). */
export function randomness(seed: number): () => number {
  let a = 0x9e3779b9;
  let b = 0x243f6a88;
  let c = seed | 0;
  let counter = 1;
  const next = () => {
    const sum = (a + b + counter) | 0;
    counter = (counter + 1) | 0;
    a = b ^ (b >>> 9);
    b = (c + (c << 3)) | 0;
    c = ((c << 21) | (c >>> 11)) + sum;
    return (sum >>> 0) / 2 ** 32;
  };
  for (let i = 0; i < 15; i++) next();
  return next;
}

export function picker(random: () => number): Pick {
  return (weights) => {
    let target = random() * weights.reduce((sum, weight) => sum + weight, 0);
    let last = 0;
    for (let index = 0; index < weights.length; index++) {
      if (weights[index]! <= 0) continue;
      last = index;
      target -= weights[index]!;
      if (target < 0) return index;
    }
    return last;
  };
}

/** Play a day until it ends, loses the limit, or reaches a danger level. */
export function play(day: Day, rules: Rules, pick: Pick, level = Infinity): Day {
  while (!isOver(day) && danger(day) < level) day = step(day, rules, pick);
  return day;
}

/** Play `copies` futures from one moment and count those that lose the limit. */
export function losingFutures(day: Day, rules: Rules, copies: number, random: () => number): number {
  const pick = picker(random);
  let losses = 0;
  for (let i = 0; i < copies; i++) if (play(day, rules, pick).lost >= LIMIT) losses++;
  return losses;
}

/** One estimate by forking. Pass `segments` to record every branch. */
export function split(
  rules: Rules,
  copies: number,
  random: () => number,
  segments?: Segment[],
): { chance: number; steps: number; losses: Day[] } {
  const pick = picker(random);
  let starts: { day: Day; id: number | null }[] = Array.from({ length: copies }, () => ({
    day: startDay(),
    id: null,
  }));
  let chance = 1;
  let steps = 0;

  for (const [stage, level] of [...LEVELS, Infinity].entries()) {
    const winners: typeof starts = [];
    for (const start of starts) {
      const end = play(start.day, rules, pick, level);
      steps += end.clock - start.day.clock;
      const lost = end.lost >= LIMIT;
      const passed = lost || danger(end) >= level;
      const id = segments?.length ?? 0;
      segments?.push({
        id,
        parent: start.id,
        stage,
        begin: start.day,
        end,
        outcome: lost ? "lost" : passed ? "forked" : "ended",
      });
      if (passed) winners.push({ day: end, id });
    }
    chance *= winners.length / copies;
    if (level === Infinity) return { chance, steps, losses: winners.map((winner) => winner.day) };
    if (!winners.length) break;
    starts = share(winners, copies, random);
  }
  return { chance: 0, steps, losses: [] };
}

/** Give every winner the same number of copies, and hand out the remainder at random. */
function share<T>(winners: T[], copies: number, random: () => number): T[] {
  const each = Math.floor(copies / winners.length);
  const shared = winners.flatMap((winner) => Array<T>(each).fill(winner));
  const pool = [...winners];
  while (shared.length < copies) {
    const [chosen] = pool.splice(Math.floor(random() * pool.length), 1);
    shared.push(chosen!);
  }
  return shared;
}

/** Combine repeated estimates. `stepsPerDay` is the length of an ordinary day. */
export function estimateOdds(
  rules: Rules,
  copies: number,
  stepsPerDay: number,
  random: () => number,
): { odds: Odds; losses: Day[] } {
  const results = Array.from({ length: REPEATS }, () => split(rules, copies, random));
  const chance = results.reduce((sum, result) => sum + result.chance, 0) / REPEATS;
  const days = results.reduce((sum, result) => sum + result.steps, 0) / stepsPerDay;
  const losses = results.flatMap((result) => result.losses);

  if (chance === 0) {
    const tried = 1_000_000;
    const seen = losingFutures(startDay(), rules, tried, random);
    return { odds: { ...plainOdds(seen, tried), days: days + tried }, losses };
  }
  const variance =
    results.reduce((sum, result) => sum + (result.chance - chance) ** 2, 0) /
    (REPEATS - 1) /
    REPEATS;
  const margin = T_95 * Math.sqrt(variance);
  return {
    odds: {
      chance,
      low: Math.max(0, chance - margin),
      high: Math.min(1, chance + margin),
      days,
      plainDays: variance > 0 ? (chance * (1 - chance)) / variance : null,
    },
    losses,
  };
}

/** Odds from plain days, for when forking never reached a loss. */
function plainOdds(losses: number, days: number): Odds {
  const chance = losses / days;
  // The exact bound for no losses, otherwise the Wilson range.
  if (losses === 0) return { chance, low: 0, high: 1 - 0.025 ** (1 / days), days, plainDays: null };
  const z = 1.96;
  const middle = (losses + z ** 2 / 2) / (days + z ** 2);
  const margin = (z * Math.sqrt((losses * (days - losses)) / days + z ** 2 / 4)) / (days + z ** 2);
  return { chance, low: middle - margin, high: middle + margin, days, plainDays: null };
}
