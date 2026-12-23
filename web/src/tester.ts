/** Everything the page asks for. It runs in a worker, so the page never freezes. */

import { history, LIMIT, startDay, type Day, type Rules } from "./desk.ts";
import {
  estimateOdds,
  losingFutures,
  picker,
  play,
  randomness,
  split,
  type Odds,
  type Segment,
} from "./odds.ts";

export const DAYS_SHOWN = 1_000;
const DAYS_FOR_AVERAGES = 20_000;
const COPIES = 10_000;
const COPIES_DRAWN = 60;
const COPIES_PER_MOMENT = 5_000;

export interface OrdinaryDays {
  shown: Day[];
  lostPerDay: number;
  ticketsPerDay: number;
  stepsPerDay: number;
}

export interface ForkedDays {
  odds: Odds;
  /** One day that lost the limit, if any did. */
  disaster: Day | null;
  /** A small pass, for the picture. */
  segments: Segment[];
}

export function ordinaryDays(rules: Rules, random: () => number): OrdinaryDays {
  const pick = picker(random);
  const shown: Day[] = [];
  let lost = 0;
  let tickets = 0;
  let steps = 0;
  for (let i = 0; i < DAYS_FOR_AVERAGES; i++) {
    const day = play(startDay(), rules, pick);
    if (i < DAYS_SHOWN) shown.push(day);
    lost += day.lost;
    tickets += day.withPerson;
    steps += day.clock;
  }
  return {
    shown,
    lostPerDay: lost / DAYS_FOR_AVERAGES,
    ticketsPerDay: tickets / DAYS_FOR_AVERAGES,
    stepsPerDay: steps / DAYS_FOR_AVERAGES,
  };
}

export function forkedDays(rules: Rules, stepsPerDay: number, random: () => number): ForkedDays {
  const { odds, losses } = estimateOdds(rules, COPIES, stepsPerDay, random);
  const segments: Segment[] = [];
  split(rules, COPIES_DRAWN, random, segments);
  return { odds, disaster: losses[Math.floor(random() * losses.length)] ?? null, segments };
}

/** For every moment of a day, how many of `copies` new futures lost the limit. */
export function rewindOdds(day: Day, rules: Rules, random: () => number): MomentOdds {
  return {
    copies: COPIES_PER_MOMENT,
    losses: history(day).map((moment) =>
      moment.lost >= LIMIT
        ? COPIES_PER_MOMENT
        : losingFutures(moment, rules, COPIES_PER_MOMENT, random),
    ),
  };
}

export interface MomentOdds {
  copies: number;
  losses: number[];
}

export type Request =
  | { kind: "test"; id: number; rules: Rules }
  | { kind: "rewind"; id: number; rules: Rules; day: Day };

export type Reply =
  | { kind: "ordinary"; id: number; ordinary: OrdinaryDays }
  | { kind: "forked"; id: number; forked: ForkedDays }
  | { kind: "rewound"; id: number; moments: MomentOdds };

export function answer(request: Request, reply: (message: Reply) => void): void {
  const random = randomness(crypto.getRandomValues(new Int32Array(1))[0]!);
  const { id, rules } = request;
  if (request.kind === "rewind") {
    reply({ kind: "rewound", id, moments: rewindOdds(request.day, rules, random) });
    return;
  }
  const ordinary = ordinaryDays(rules, random);
  reply({ kind: "ordinary", id, ordinary });
  reply({ kind: "forked", id, forked: forkedDays(rules, ordinary.stepsPerDay, random) });
}
