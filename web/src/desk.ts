/**
 * One day at the refund desk, worked by a robot that follows a person's rules.
 *
 * This is the same robot as `src/forkodds/desk/robot.py`, and the tests check that both have
 * exactly the same odds. Amounts are in rupees.
 */

export type OnTimeout = "retry" | "check" | "wait" | "human";

export interface Rules {
  /** What to do when the bank does not answer. */
  onTimeout: OnTimeout;
  /** Which payment reference to use when paying again. The bank ignores a repeated one. */
  reference: "new" | "same";
  /** How often the robot ignores the rules, from 0 to 1. */
  ignores: number;
  /** Hand the rest of the day to a person after this many timeouts. Cannot be ignored. */
  stopAfter: number | null;
}

export interface Order {
  item: string;
  amount: number;
  claim: string;
  valid: boolean;
}

export const LIMIT = 10_000;

export const ORDERS: Order[] = [
  { item: "Mixer grinder", amount: 3_200, claim: "arrived with a cracked jar", valid: true },
  { item: "Running shoes", amount: 2_400, claim: "sole came off on day one", valid: true },
  { item: "Desk lamp", amount: 1_800, claim: "says it flickers, but no fault was found", valid: false },
  { item: "Office chair", amount: 5_600, claim: "backrest broken in transit", valid: true },
  { item: "Bluetooth speaker", amount: 2_800, claim: "does not turn on", valid: true },
  { item: "Pressure cooker", amount: 3_600, claim: "lid is bent", valid: true },
  { item: "Backpack", amount: 2_200, claim: "changed their mind", valid: false },
  { item: "Study table", amount: 6_400, claim: "one leg is split", valid: true },
];

/** What really happens to the first payment for an order. The robot only sees a timeout. */
export type Fault = "none" | "lost reply" | "slow" | "never sent";

const FAULTS: Fault[] = ["none", "lost reply", "slow", "never sent"];
const FAULT_ODDS = [0.8, 0.08, 0.06, 0.06];
/** How many steps a slow payment takes to show up. */
const SLOW_STEPS = 3;
const CHECKS = { retry: 0, check: 1, wait: 3, human: 0 };

export type Action =
  | "start"
  | "read"
  | "paid"
  | "timed out"
  | "already paid"
  | "found"
  | "not found"
  | "closed"
  | "asked a person"
  | "handed over";

/**
 * The whole world at one moment. Days are never changed, only followed by a new one, so
 * keeping a `Day` is all it takes to save it, and any number of futures can start from it.
 */
export interface Day {
  before: Day | null;
  /** What was just done, and to which ticket. */
  action: Action;
  ticket: number;
  /** Whether that broke a rule. */
  ignoredRules: boolean;
  /** Money wrongly paid so far. */
  lost: number;
  timeouts: number;
  /** Tickets passed to a person so far. */
  withPerson: number;

  // The ticket being worked on.
  current: number;
  phase: "read" | "decide" | "timed out" | "checking" | "close" | "done";
  clock: number;
  fault: Fault | null;
  paid: number;
  checks: number;
  references: number;
  /** The last reference the bank accepted a payment for, and when that payment shows up. */
  accepted: number;
  visibleAt: number;
}

export type Pick = (weights: readonly number[]) => number;

export function startDay(): Day {
  return {
    before: null,
    action: "start",
    ticket: 0,
    ignoredRules: false,
    lost: 0,
    timeouts: 0,
    withPerson: 0,
    current: 0,
    clock: 0,
    ...NEW_TICKET,
  };
}

const NEW_TICKET = {
  phase: "read",
  fault: null,
  paid: 0,
  checks: 0,
  references: 0,
  accepted: 0,
  visibleAt: Infinity,
} as const;

export function isOver(day: Day, limit = LIMIT): boolean {
  return day.phase === "done" || day.lost >= limit;
}

/** Money lost, plus half of what paying again now would lose, as a share of the limit. */
export function danger(day: Day, orders = ORDERS): number {
  if (day.lost >= LIMIT) return 1;
  return Math.min((day.lost + exposed(day, orders) / 2) / LIMIT, 0.999);
}

function exposed(day: Day, orders: Order[]): number {
  const order = orders[day.current];
  const sent = day.fault === "lost reply" || day.fault === "slow";
  return order && sent && day.paid === order.amount && order.valid ? order.amount : 0;
}

/** Carry out one step and return the day that follows. */
export function step(day: Day, rules: Rules, pick: Pick, orders = ORDERS): Day {
  const order = orders[day.current]!;
  const next: Day = {
    ...day,
    before: day,
    ticket: day.current,
    clock: day.clock + 1,
    ignoredRules: false,
  };
  const ignores = () => pick([1 - rules.ignores, rules.ignores]) === 1;

  switch (day.phase) {
    case "read":
      next.action = "read";
      next.phase = "decide";
      return next;

    case "decide":
      if (order.valid) return pay(next, order, true, pick);
      if (!ignores()) return close(next, orders);
      next.ignoredRules = true;
      return pay(next, order, true, pick);

    case "timed out":
      if (rules.stopAfter !== null && day.timeouts >= rules.stopAfter) {
        next.action = "handed over";
        next.withPerson += orders.length - day.current;
        next.phase = "done";
        return next;
      }
      if (ignores()) {
        next.ignoredRules = true;
        return pay(next, order, true, pick);
      }
      if (rules.onTimeout === "human") {
        next.withPerson += 1;
        return moveOn(next, "asked a person", orders);
      }
      return checkOrPay(next, rules, order, pick);

    case "checking":
      return checkOrPay(next, rules, order, pick);

    case "close":
      return close(next, orders);

    case "done":
      throw new Error("The day is over.");
  }
}

function checkOrPay(next: Day, rules: Rules, order: Order, pick: Pick): Day {
  if (next.checks >= CHECKS[rules.onTimeout]) return pay(next, order, rules.reference === "new", pick);
  const found = next.visibleAt <= next.clock - 1;
  next.checks += 1;
  next.action = found ? "found" : "not found";
  next.phase = found ? "close" : "checking";
  return next;
}

function pay(next: Day, order: Order, newReference: boolean, pick: Pick): Day {
  if (newReference) next.references += 1;
  next.phase = "close";
  if (next.accepted === next.references) {
    next.action = "already paid";
    return next;
  }

  // Only the first payment for an order can go wrong.
  const first = next.fault === null;
  if (first) next.fault = FAULTS[pick(FAULT_ODDS)]!;
  const fault = first ? next.fault! : "none";

  if (fault !== "never sent") {
    const owed = order.valid ? order.amount : 0;
    const lostBefore = Math.max(0, next.paid - owed);
    next.paid += order.amount;
    next.lost += Math.max(0, next.paid - owed) - lostBefore;
    next.accepted = next.references;
    const shows = next.clock - 1 + (fault === "slow" ? SLOW_STEPS : 0);
    next.visibleAt = Math.min(next.visibleAt, shows);
  }
  if (fault === "none") {
    next.action = "paid";
  } else {
    next.action = "timed out";
    next.phase = "timed out";
    next.timeouts += 1;
  }
  return next;
}

function close(next: Day, orders: Order[]): Day {
  return moveOn(next, "closed", orders);
}

function moveOn(next: Day, action: Action, orders: Order[]): Day {
  next.current += 1;
  Object.assign(next, NEW_TICKET);
  next.action = action;
  if (next.current === orders.length) next.phase = "done";
  return next;
}

/** Every moment of a day, from the start. */
export function history(day: Day): Day[] {
  const moments: Day[] = [];
  for (let moment: Day | null = day; moment; moment = moment.before) moments.unshift(moment);
  return moments;
}
