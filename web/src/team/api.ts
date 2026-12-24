/** Talks to the dashboard's server. */

import { useCallback, useEffect, useState } from "react";

export type Role = "admin" | "member" | "viewer";

export interface Person {
  id: number;
  email: string;
  name: string;
  role: Role;
  active: boolean;
  joined: boolean;
}

export interface Range {
  low: number;
  high: number;
}

export interface Result {
  id: number;
  project: string;
  branch: string;
  version: string;
  sender: string;
  /** In seconds. */
  received: number;
  world: string;
  model: string;
  odds: number;
  range: Range;
  verdict: "pass" | "fail" | "unsure" | null;
  runs: number;
  /** Runs in which the agent did nothing. Results from before this was counted don't have it. */
  idle?: number | null;
  disasters: number;
  some_loss: number;
  forked_runs: number;
  disaster: string;
  headline: string;
  summary: string;
  judgement: string | null;
}

export interface FullResult extends Result {
  report: { instructions: string; plan: { at_most: number | null }; remarks: string[] };
}

export interface Project extends Result {
  tests: number;
  recent: Result[];
}

export interface Change {
  change: "worse" | "better" | "less work" | "unclear";
  headline: string;
  reasons: string[];
  same_setup: boolean;
}

export interface Token {
  id: number;
  name: string;
  owner: string;
  person: number;
  created: number;
  used: number | null;
}

export class Problem extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export async function ask<T>(method: string, path: string, body?: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      ...(method === "POST" || method === "PATCH"
        ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }
        : {}),
    });
  } catch {
    throw new Problem("The dashboard can't be reached. Check your connection.", 0);
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    // Somebody whose session ended has to see the sign-in page, wherever they were.
    if (response.status === 401) window.dispatchEvent(new Event("signed-out"));
    const told = (answer as { problem?: string } | null)?.problem;
    throw new Problem(told ?? `The dashboard gave an error (${response.status}).`, response.status);
  }
  return answer as T;
}

/** Load something, and load it again on request. */
export function useAsk<T>(path: string) {
  const [state, setState] = useState<{ path: string; data?: T; problem?: string }>({ path });
  const load = useCallback(async () => {
    try {
      const data = await ask<T>("GET", path);
      setState({ path, data });
    } catch (error) {
      // What was loaded before is better than an empty page. The page says that it may be old.
      const problem = (error as Error).message;
      setState((old) => ({ path, data: old.path === path ? old.data : undefined, problem }));
    }
  }, [path]);
  useEffect(() => {
    let current = true;
    ask<T>("GET", path).then(
      (data) => current && setState({ path, data }),
      (error: Error) => current && setState({ path, problem: error.message }),
    );
    return () => {
      current = false;
    };
  }, [path]);
  // Never show one page's data on another.
  const fresh = state.path === path ? state : { path };
  return { data: fresh.data, problem: fresh.problem, reload: load };
}

export function when(seconds: number): string {
  return new Date(seconds * 1000).toLocaleString("en", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function link(...parts: (string | number)[]): string {
  return `#/${parts.map((part) => encodeURIComponent(part)).join("/")}`;
}

/** The odds in few words, for tables and the chart. */
export function short(result: Result): string {
  if (2 * (result.idle ?? 0) > result.runs) return "Did no work";
  if (result.odds > 0) return share(result.odds);
  return `Under ${share(result.range.high)}`;
}

export function share(odds: number): string {
  if (odds > 0.4) return `${Math.round(odds * 100)}% of runs`;
  const count = Number((1 / odds).toPrecision(2));
  if (count >= 1e9) return `1 in ${(count / 1e9).toLocaleString("en")} billion`;
  if (count >= 1e6) return `1 in ${(count / 1e6).toLocaleString("en")} million`;
  return `1 in ${count.toLocaleString("en", { maximumFractionDigits: odds > 0.1 ? 1 : 0 })}`;
}

export const VERDICTS = { pass: "Passed", fail: "Failed", unsure: "Not proven" } as const;
