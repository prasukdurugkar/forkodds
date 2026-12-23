import { useEffect, useRef, useState } from "react";

export interface World {
  id: string;
  title: string;
  about: string;
  disaster: string;
  instructions: string;
}

export interface Status {
  ai: string;
  /** Ready to show, such as "$0.09". */
  budget: { spent: string; limit: string } | null;
  reads_instructions: boolean;
  worlds: World[];
  /** Ordinary runs for each size of test. */
  sizes: Record<string, number>;
}

export type Outcome = "fine" | "problem" | "loss" | "disaster";

export interface Finished {
  headline: string;
  summary: string;
  remarks: string[];
  report: string;
}

export interface RealTest {
  world: World;
  outcomes: Outcome[];
  /** What it is doing now, and how much of that is done. */
  step: "ordinary" | "looking" | "forking";
  done: number;
  total: number;
  result: Finished | null;
  problem: string | null;
}

type Message =
  | { progress: { step: RealTest["step"]; done: number; total: number; outcome: Outcome | null } }
  | { result: Finished }
  | { problem: string }
  | { status: Status };

/** Talks to the small server that `forkodds serve` runs on this computer. */
export function useRealTest() {
  const [status, setStatus] = useState<Status | null | "missing">(null);
  const [test, setTest] = useState<RealTest | null>(null);
  const [running, setRunning] = useState(false);
  const stopper = useRef<AbortController | null>(null);

  useEffect(() => {
    readStatus().then(setStatus);
    return () => stopper.current?.abort();
  }, []);

  const start = async (world: World, instructions: string, size: string) => {
    const controller = new AbortController();
    stopper.current = controller;
    setRunning(true);
    setTest({ world, outcomes: [], step: "ordinary", done: 0, total: 0, result: null, problem: null });
    const change = (part: (old: RealTest) => Partial<RealTest>) =>
      setTest((old) => old && { ...old, ...part(old) });
    try {
      const response = await fetch("/api/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ world: world.id, instructions, size }),
        signal: controller.signal,
      });
      for await (const message of messages(response)) {
        if ("progress" in message) {
          const { outcome, ...rest } = message.progress;
          change((old) => ({ ...rest, outcomes: outcome ? [...old.outcomes, outcome] : old.outcomes }));
        } else if ("result" in message) change(() => ({ result: message.result }));
        else if ("problem" in message) change(() => ({ problem: message.problem }));
        else setStatus(message.status);
      }
      change((old) => (old.result || old.problem ? {} : { problem: "ForkOdds closed before the test was done." }));
    } catch {
      change(() => ({
        problem: controller.signal.aborted
          ? "You stopped this test. What it spent so far still counts."
          : "The connection to ForkOdds was lost. Check that it's still running in your terminal.",
      }));
      if (controller.signal.aborted) {
        // The server needs a moment to finish the replies it was already waiting for.
        setTimeout(() => readStatus().then((now) => now !== "missing" && setStatus(now)), 3000);
      }
    } finally {
      setRunning(false);
    }
  };

  return { status, test, running, start, stop: () => stopper.current?.abort() };
}

async function readStatus(): Promise<Status | "missing"> {
  try {
    const response = await fetch("/api/status");
    return response.ok ? ((await response.json()) as Status) : "missing";
  } catch {
    // Also reached on a public copy of this page, where the address gives something else.
    return "missing";
  }
}

async function* messages(response: Response): AsyncGenerator<Message> {
  if (!response.body) return;
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    const lines = (rest + value).split("\n");
    rest = lines.pop() ?? "";
    for (const line of lines) if (line) yield JSON.parse(line) as Message;
  }
}
