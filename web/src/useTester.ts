import { useCallback, useEffect, useRef, useState } from "react";
import type { Day, Rules } from "./desk.ts";
import type { ForkedDays, MomentOdds, OrdinaryDays, Reply, Request } from "./tester.ts";

export interface Test {
  id: number;
  rules: Rules;
  ordinary: OrdinaryDays | null;
  forked: ForkedDays | null;
}

/** Runs tests in the background and keeps every robot tested so far, oldest first. */
export function useTester() {
  const worker = useRef<Worker | null>(null);
  const lastId = useRef(0);
  const [tests, setTests] = useState<Test[]>([]);
  const [rewound, setRewound] = useState<{ day: Day; moments: MomentOdds } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const rewinding = useRef<{ id: number; day: Day } | null>(null);

  useEffect(() => {
    const running = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
    worker.current = running;
    running.onerror = (event) => setError(event.message || "The tester could not start.");
    running.onmessage = ({ data }: MessageEvent<Reply>) => {
      if (data.kind === "rewound") {
        const asked = rewinding.current;
        if (asked?.id === data.id) setRewound({ day: asked.day, moments: data.moments });
        return;
      }
      setTests((all) =>
        all.map((test) => {
          if (test.id !== data.id) return test;
          return data.kind === "ordinary"
            ? { ...test, ordinary: data.ordinary }
            : { ...test, forked: data.forked };
        }),
      );
    };
    return () => running.terminate();
  }, []);

  const send = (request: Request) => worker.current?.postMessage(request);

  const test = useCallback((rules: Rules) => {
    const id = ++lastId.current;
    setTests((all) => [...all, { id, rules, ordinary: null, forked: null }]);
    send({ kind: "test", id, rules });
  }, []);

  const rewind = useCallback((day: Day, rules: Rules) => {
    const id = ++lastId.current;
    rewinding.current = { id, day };
    send({ kind: "rewind", id, rules, day });
  }, []);

  return { tests, test, rewind, rewound, error };
}
