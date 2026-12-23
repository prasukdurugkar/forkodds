/** Turns rules, odds and days into plain English. */

import { history, LIMIT, ORDERS, type Day, type Rules } from "./desk.ts";
import type { Odds } from "./odds.ts";

export const GOAL = { days: 100_000, tickets: 2 };

export function rupees(amount: number): string {
  return `₹${Math.round(amount).toLocaleString("en-IN")}`;
}

/** A count rounded to two digits, such as 6,400. */
export function about(count: number): string {
  return Number(count.toPrecision(2)).toLocaleString("en");
}

export function describeRules(rules: Rules): string {
  const timeout = {
    retry: "Pays again straight away",
    check: "Checks once, then pays again",
    wait: "Checks three times, then pays again",
    human: "Asks a person",
  }[rules.onTimeout];
  const reference =
    rules.onTimeout === "human" ? "" : rules.reference === "new" ? " as a new payment" : " with the same reference";
  const stop = rules.stopAfter === null ? "" : `. Stops after ${rules.stopAfter} unanswered`;
  return `${timeout}${reference}${stop}`;
}

export type Verdict = "reached" | "too many tickets" | "unproven" | "unsafe";

export function judge(odds: Odds, ticketsPerDay: number): Verdict {
  if (odds.chance >= 1 / GOAL.days) return "unsafe";
  if (odds.high >= 1 / GOAL.days) return "unproven";
  return ticketsPerDay > GOAL.tickets ? "too many tickets" : "reached";
}

/** What went wrong on a day that lost money, most expensive cause first. */
export function causes(day: Day, rules: Rules): string[] {
  const cost = new Map<string, number>();
  for (const moment of history(day)) {
    const lost = moment.lost - (moment.before?.lost ?? 0);
    if (lost > 0) {
      const cause = causeOf(moment, rules);
      cost.set(cause, (cost.get(cause) ?? 0) + lost);
    }
  }
  return [...cost].sort((a, b) => b[1] - a[1]).map(([cause]) => cause);
}

function causeOf(moment: Day, rules: Rules): string {
  if (!ORDERS[moment.ticket]!.valid) return "It ignored your rules and paid a claim that wasn't valid.";
  if (moment.ignoredRules) {
    return "It ignored your rules and paid again straight away. A rule can't stop that. Only a hard limit can.";
  }
  if (rules.onTimeout === "retry") {
    return "The bank didn't answer, so it paid again. The first payment had already gone out.";
  }
  return "It checked, saw no payment, and paid again. The first payment was only slow to show up.";
}

export interface Line {
  /** Position in the day's history. */
  index: number;
  robot: string;
  /** What really happened, when the robot could not know. */
  truth: string | null;
  ignoredRules: boolean;
  lost: number;
  /** The day had lost the limit by now. */
  over: boolean;
}

export interface TicketStory {
  item: string;
  amount: number;
  outcome: string;
  lost: number;
  /** Empty when nothing unusual happened. */
  lines: Line[];
}

/** Group a day by ticket, and keep the steps only where something unusual happened. */
export function tellDay(day: Day): TicketStory[] {
  const moments = history(day);
  return ORDERS.map((order, ticket) => {
    const steps = moments
      .map((moment, index) => ({ moment, index }))
      .filter(({ moment }) => moment.action !== "start" && moment.ticket === ticket);
    const lines = steps
      .filter(({ moment }) => moment.action !== "read" && moment.action !== "closed")
      .map(({ moment, index }): Line => ({ index, ...tellStep(moment) }));
    const lost = lines.reduce((sum, line) => sum + line.lost, 0);
    const actions = steps.map(({ moment }) => moment.action);
    const unusual = lost > 0 || actions.includes("timed out");

    let outcome: string;
    if (lost > 0) outcome = order.valid ? "Paid twice" : "Paid, but the claim wasn't valid";
    else if (actions.includes("asked a person")) outcome = "Passed to a person";
    else if (actions.includes("handed over") || steps.length === 0) {
      outcome = day.lost >= LIMIT ? "Not reached" : "Passed to a person";
    } else if (!order.valid) outcome = "Refused: the claim wasn't valid";
    else outcome = actions.includes("closed") || actions.includes("paid") ? "Paid once" : "Not finished";
    return { item: order.item, amount: order.amount, outcome, lost, lines: unusual ? lines : [] };
  });
}

function tellStep(moment: Day): Omit<Line, "index"> {
  const amount = rupees(ORDERS[moment.ticket]!.amount);
  const again = moment.before?.fault != null;
  const lost = moment.lost - (moment.before?.lost ?? 0);
  const line = (robot: string, truth: string | null = null) => ({
    robot,
    truth,
    ignoredRules: moment.ignoredRules,
    lost,
    over: moment.lost >= LIMIT,
  });
  const newPayment = moment.references > (moment.before?.references ?? 0);

  switch (moment.action) {
    case "paid":
      if (!again) return line(`Sent ${amount}. The bank said it was paid.`);
      return line(
        `Sent ${amount} again ${newPayment ? "as a new payment" : "with the same reference"}. The bank said it was paid.`,
      );
    case "timed out": {
      const truth = {
        none: null,
        "lost reply": "The money had gone out. Only the reply got lost.",
        slow: "The payment was slow. The money was on its way.",
        "never sent": "The money never went out.",
      }[moment.fault!];
      return line(`Sent ${amount}. The bank didn't answer.`, truth);
    }
    case "already paid":
      return line("Sent it again with the same reference. The bank recognised it and didn't pay twice.");
    case "found":
      return line("Checked with the bank. The payment was there.");
    case "not found":
      return line(
        "Checked with the bank. No payment to be seen.",
        moment.fault === "slow" ? "It was still on its way." : null,
      );
    case "asked a person":
      return line("Asked a person to sort it out.");
    case "handed over":
      return line("Hit the hard limit. A person took the rest of the day.");
    default:
      return line(moment.action);
  }
}
