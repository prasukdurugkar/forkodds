import { useCallback, useEffect, useState } from "react";

export type Company = "stripe" | "razorpay" | "";

export interface Problem {
  title: string;
  text: string;
  code: string;
  blocks: boolean;
}

export interface Agent {
  folder: string;
  start: string;
  title: string;
}

/** What ForkOdds found in a folder on this computer. */
export interface Found {
  folder: string;
  start: string;
  company: Company;
  model: string;
  environment: Record<string, string>;
  has_settings: boolean;
  problems: Problem[];
  agents: Agent[];
  ready: boolean;
}

export interface Place {
  folder: string;
  start: string;
  company: Company;
}

const KEPT = "forkodds-secret";

/** The address that `forkodds serve` prints ends with a secret. Without it, nothing is started. */
export function takeSecret(): string {
  const given = /^#secret=([\w-]+)$/.exec(location.hash)?.[1];
  try {
    if (given) {
      sessionStorage.setItem(KEPT, given);
      history.replaceState(null, "", "#my-agent");
    }
    return given ?? sessionStorage.getItem(KEPT) ?? "";
  } catch {
    return given ?? "";
  }
}

export function useMyAgent(secret: string) {
  const [found, setFound] = useState<Found | null>(null);
  const [state, setState] = useState<"looking" | "ready" | "missing" | "locked">("looking");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const ask = useCallback(
    async (path: "look" | "example", place: Partial<Place>) => {
      setError("");
      setBusy(true);
      try {
        const response = await fetch(`/api/agent/${path}`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-ForkOdds-Secret": secret },
          body: JSON.stringify(place),
        });
        if (response.status === 403) return setState("locked");
        const json = response.headers.get("Content-Type")?.includes("json");
        // A public copy of this page has no server that could answer.
        if (!json) return setState((old) => (old === "ready" ? old : "missing"));
        const answer = (await response.json()) as Found & { problem?: string };
        if (answer.problem) setError(answer.problem);
        else setFound(answer);
        setState("ready");
      } catch {
        setState((old) => (old === "ready" ? old : "missing"));
        setError("ForkOdds doesn't answer. Check that it's still running in your terminal.");
      } finally {
        setBusy(false);
      }
    },
    [secret],
  );

  useEffect(() => void ask("look", {}), [ask]);

  return { found, state, error, busy, look: (place: Partial<Place>) => ask("look", place), example: (company: Company) => ask("example", { company }) };
}
