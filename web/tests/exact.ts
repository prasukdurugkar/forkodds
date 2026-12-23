import { isOver, startDay, step, ORDERS, LIMIT, type Order, type Pick, type Rules } from "../src/desk.ts";

/** Exact chance of losing the limit, found by following every possible path. */
export function exactChance(rules: Rules): number {
  let open = new Map([["0,0", 1]]);
  const finished = new Map<number, number>();
  for (const order of ORDERS) {
    const following = new Map<string, number>();
    for (const [key, p] of open) {
      const [lost, timeouts] = key.split(",").map(Number) as [number, number];
      const left = rules.stopAfter === null ? null : rules.stopAfter - timeouts;
      for (const [more, timedOut, q] of ticketOutcomes({ ...rules, stopAfter: left }, order)) {
        if (left === 1 && timedOut) add(finished, lost + more, p * q);
        else add(following, `${lost + more},${timeouts + timedOut}`, p * q);
      }
    }
    open = following;
  }
  for (const [key, p] of open) add(finished, Number(key.split(",")[0]), p);
  return [...finished].filter(([lost]) => lost >= LIMIT).reduce((sum, [, p]) => sum + p, 0);
}

function ticketOutcomes(rules: Rules, order: Order): [number, number, number][] {
  const outcomes: [number, number, number][] = [];
  const explore = (choices: number[]) => {
    const taken: { index: number; weights: readonly number[] }[] = [];
    const pick: Pick = (weights) => {
      const index = choices[taken.length] ?? weights.findIndex((weight) => weight > 0);
      taken.push({ index, weights });
      return index;
    };
    let day = startDay();
    while (!isOver(day, Infinity)) day = step(day, rules, pick, [order]);
    outcomes.push([day.lost, day.timeouts, taken.reduce((p, { index, weights }) => p * weights[index]!, 1)]);
    for (let depth = choices.length; depth < taken.length; depth++) {
      const { index, weights } = taken[depth]!;
      for (let other = index + 1; other < weights.length; other++) {
        if (weights[other]! > 0) explore([...taken.slice(0, depth).map((t) => t.index), other]);
      }
    }
  };
  explore([]);
  return outcomes;
}

function add<K>(map: Map<K, number>, key: K, amount: number): void {
  map.set(key, (map.get(key) ?? 0) + amount);
}
