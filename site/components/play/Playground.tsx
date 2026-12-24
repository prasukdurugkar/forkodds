"use client";

import { CheckIcon, XIcon } from "@phosphor-icons/react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { LIMIT, type Day, type OnTimeout, type Rules } from "@sim/desk.ts";
import type { ForkedDays, OrdinaryDays } from "@sim/tester.ts";
import type { Reply } from "@/lib/worker";
import { about, describeRules, GOAL, judge, rupees, type Verdict } from "@sim/words.ts";
import { Chamber } from "../Chamber";
import { DayDialog, DayStory, type DayDialogHandle } from "../DayDialog";
import { Copy } from "../docs/Copy";
import { Fork, Rise } from "../Field";
import { Robot } from "../Robot";
import { Days } from "./Days";
import styles from "./Playground.module.css";

const FIRST: Rules = { onTimeout: "check", reference: "new", ignores: 0.05, stopAfter: null };

interface Test {
  rules: Rules;
  /** The full test is done. Before that, `forked` holds a first look. */
  sure: boolean;
  ordinary: OrdinaryDays | null;
  forked: ForkedDays | null;
}

interface Tried {
  rules: Rules;
  chance: number;
  high: number;
  tickets: number;
  verdict: Verdict;
}

const ON_TIMEOUT: [OnTimeout, string][] = [
  ["retry", "Pay again straight away"],
  ["check", "Check once, then pay again"],
  ["wait", "Check three times, then pay again"],
  ["human", "Ask a person"],
];
const REFERENCE: [Rules["reference"], string][] = [
  ["new", "Send it as a new payment"],
  ["same", "Send the same payment number again"],
];
const STOP: [Rules["stopAfter"], string][] = [
  [null, "No limit"],
  [3, "After 3"],
  [2, "After 2"],
  [1, "After 1"],
];
const IGNORES: [number, string][] = [
  [0.2, "1 in 5"],
  [0.05, "1 in 20"],
  [0.01, "1 in 100"],
];

const write = (rules: Rules) => [rules.onTimeout, rules.reference, rules.stopAfter ?? "none", rules.ignores].join(",");
const same = (a: Rules, b: Rules) => write(a) === write(b);

/** The rules in the address, if somebody shared their robot. */
function read(hash: string): Rules | null {
  const [onTimeout, reference, stop, ignores] = hash.replace("#", "").split(",");
  const rules = {
    onTimeout: ON_TIMEOUT.find(([value]) => value === onTimeout)?.[0],
    reference: REFERENCE.find(([value]) => value === reference)?.[0],
    stopAfter: STOP.find(([value]) => String(value ?? "none") === stop)?.[0],
    ignores: IGNORES.find(([value]) => String(value) === ignores)?.[0],
  };
  return Object.values(rules).includes(undefined) ? null : (rules as Rules);
}

export function Playground() {
  const [rules, setRules] = useState(FIRST);
  const [test, setTest] = useState<Test>({ rules: FIRST, sure: false, ordinary: null, forked: null });
  const [tried, setTried] = useState<Tried[]>([]);
  const [failed, setFailed] = useState(false);
  const worker = useRef<Worker | null>(null);
  const story = useRef<DayDialogHandle>(null);

  const run = useCallback((next: Rules) => {
    setRules(next);
    setFailed(false);
    setTest({ rules: next, sure: false, ordinary: null, forked: null });
    // A test that nobody waits for any more is stopped, so that the new one starts at once.
    worker.current?.terminate();
    const running = new Worker(new URL("../../lib/worker.ts", import.meta.url), { type: "module" });
    worker.current = running;
    let tickets = 0;
    running.onerror = () => setFailed(true);
    running.onmessage = ({ data }: MessageEvent<Reply>) => {
      if (data.kind === "ordinary") {
        tickets = data.ordinary.ticketsPerDay;
        setTest((old) => ({ ...old, ordinary: data.ordinary }));
      }
      if (data.kind === "first") setTest((old) => ({ ...old, forked: data.forked }));
      if (data.kind === "forked") {
        const { odds } = data.forked;
        setTest((old) => ({ ...old, sure: true, forked: data.forked }));
        setTried((old) => [
          { rules: next, chance: odds.chance, high: odds.high, tickets, verdict: judge(odds, tickets) },
          ...old.filter((each) => !same(each.rules, next)),
        ]);
      }
    };
    running.postMessage(next satisfies Rules);
  }, []);

  useEffect(() => {
    const start = () => run(read(location.hash) ?? FIRST);
    start();
    // Somebody opened another shared robot in this tab.
    addEventListener("hashchange", start);
    return () => {
      removeEventListener("hashchange", start);
      worker.current?.terminate();
    };
  }, [run]);

  const change = (part: Partial<Rules>) => {
    const next = { ...rules, ...part };
    history.replaceState(null, "", `#${write(next)}`);
    run(next);
  };

  const { ordinary, forked, sure } = test;
  const verdict = sure && forked && ordinary ? judge(forked.odds, ordinary.ticketsPerDay) : null;
  const rare = verdict === null ? null : verdict === "reached" || verdict === "too many tickets";
  const few = ordinary ? ordinary.ticketsPerDay <= GOAL.tickets : null;

  return (
    <>
      <section className="sun">
        <Fork />
        <div className={`wrap ${styles.top}`}>
          <div>
            <h1>
              <Rise now>Build a robot you’d trust with money</Rise>
            </h1>
            <p>
              It pays eight refunds a day. The bank sometimes doesn’t answer. You set its rules, and your browser plays
              tens of thousands of days.
            </p>
          </div>
          <Robot size={168} mood={verdict === null ? "calm" : verdict === "reached" ? "happy" : "worried"} />
        </div>
      </section>

      <section className={`wrap ${styles.tool}`}>
        <form className={styles.rules} onSubmit={(event) => event.preventDefault()}>
          <h2>Its rules</h2>
          <Choice
            title="When the bank doesn’t answer"
            name="timeout"
            value={rules.onTimeout}
            options={ON_TIMEOUT}
            onPick={(onTimeout) => change({ onTimeout })}
          />
          <Choice
            title="When it pays again"
            name="reference"
            value={rules.reference}
            options={REFERENCE}
            disabled={rules.onTimeout === "human"}
            onPick={(reference) => change({ reference })}
          />
          <Choice
            title="Hard limit"
            help="After this many payments without an answer, a person takes over for the day. The robot can’t ignore this one."
            name="stop"
            value={rules.stopAfter}
            options={STOP}
            row
            onPick={(stopAfter) => change({ stopAfter })}
          />
          <Choice
            title="How often the AI ignores your rules"
            help="No AI obeys every time. When this one slips, it pays again at once."
            name="ignores"
            value={rules.ignores}
            options={IGNORES}
            row
            onPick={(ignores) => change({ ignores })}
          />
        </form>

        <div className={styles.result} aria-busy={!sure && !failed}>
          <div aria-live="polite">
            <h2>{failed ? "Your browser can’t run this test" : forked ? headline(forked.odds) : "Playing the days"}</h2>
            <p className={styles.verdict}>{verdict ? VERDICTS[verdict] : forked && "A first look. Checking it with ten times more days."}</p>
          </div>
          <ul className={styles.goals}>
            <Goal met={rare}>
              Loses {rupees(LIMIT)} less than once in {GOAL.days.toLocaleString("en")} days
            </Goal>
            <Goal met={few}>
              Leaves a person at most {GOAL.tickets} of 8 refunds a day
              {ordinary && <span> (now {ordinary.ticketsPerDay.toFixed(1)})</span>}
            </Goal>
          </ul>
          <div className={styles.chamber}>{forked && <Chamber segments={forked.segments} className={styles.picture} />}</div>
          <p className={styles.caption}>
            Every line is a pretend day. The further right it gets, the closer it is to losing {rupees(LIMIT)}. ForkOdds
            copies the days that get into trouble, and plays on from there.
          </p>
        </div>
      </section>

      <section className={`wrap ${styles.days}`}>
        <Days days={ordinary?.shown ?? null} onOpen={(day) => story.current?.open(day)} />
        <div>
          <h2>{testing(ordinary, forked)}</h2>
          <p>{meaning(ordinary, forked)}</p>
          <p className={styles.average}>
            {ordinary ? <strong>{rupees(ordinary.lostPerDay)}</strong> : <strong>₹0</strong>} lost on an average day
          </p>
        </div>
      </section>

      {tried.length > 1 && (
        <section className={`wrap ${styles.tried}`}>
          <h2>Robots you tried</h2>
          <ul>
            {tried.slice(0, 6).map((each) => (
              <li key={write(each.rules)}>
                <button type="button" aria-current={same(each.rules, rules) || undefined} onClick={() => change(each.rules)}>
                  <span className={styles.mark} data-met={each.verdict === "reached" || undefined}>
                    {each.verdict === "reached" ? <CheckIcon size={16} weight="bold" /> : <XIcon size={16} weight="bold" />}
                  </span>
                  <b>{each.chance === 0 ? `Rarer than 1 in ${about(1 / each.high)}` : `1 in ${about(1 / each.chance)}`}</b>
                  <span>
                    {describeRules(each.rules)}. A person gets {each.tickets.toFixed(1)}.
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <Copy text={() => location.href} className={`button quiet ${styles.share}`}>
            Copy a link to this robot
          </Copy>
        </section>
      )}

      {forked?.disaster && (
        <section className={`wrap ${styles.worst}`}>
          <h2>How one of its days lost {rupees(forked.disaster.lost)}</h2>
          <p>The robot can’t see what is written in red.</p>
          <DayStory day={forked.disaster} />
        </section>
      )}
      <DayDialog ref={story} />
    </>
  );
}

const VERDICTS: Record<Verdict, string> = {
  reached: "You did it. Rare enough, and people keep little of the work.",
  "too many tickets": "Safe, but people do too much of the work.",
  unproven: "Close. But this test can’t prove that it’s rare enough.",
  unsafe: "Not safe enough yet. Change a rule and look again.",
};

function headline({ chance, high }: ForkedDays["odds"]): string {
  return chance === 0
    ? `Loses ${rupees(LIMIT)} less than once in ${about(1 / high)} days`
    : `Loses ${rupees(LIMIT)} about once in ${about(1 / chance)} days`;
}

const lostTheLimit = (days: Day[]) => days.filter((day) => day.lost >= LIMIT).length;

function testing(ordinary: OrdinaryDays | null, forked: ForkedDays | null): string {
  if (!ordinary || !forked) return "Ordinary testing, 1,000 days";
  const count = lostTheLimit(ordinary.shown);
  return count === 0 ? "1,000 ordinary days didn’t show it" : `${count} of 1,000 ordinary days lost it`;
}

function meaning(ordinary: OrdinaryDays | null, forked: ForkedDays | null): string {
  if (!ordinary || !forked) return "One square is one day. Pick a red or yellow one to read what happened.";
  if (forked.odds.chance === 0) {
    return `ForkOdds played a million more days, and none lost ${rupees(LIMIT)}. That can’t promise zero, only that it’s rare.`;
  }
  if (lostTheLimit(ordinary.shown) > 0) return "This robot is so careless that plain testing finds it too. Pick a red day to read it.";
  const fleet = 1 / forked.odds.chance / 100;
  return `So ordinary testing would have passed this robot. A shop with 100 of them would lose ${rupees(LIMIT)} about every ${fleet < 1.5 ? "day" : `${about(fleet)} days`}.`;
}

function Goal({ met, children }: { met: boolean | null; children: ReactNode }) {
  return (
    <li>
      <span className={styles.mark} data-met={met || undefined} data-waiting={met === null || undefined}>
        {met === null ? null : met ? <CheckIcon size={16} weight="bold" aria-hidden /> : <XIcon size={16} weight="bold" aria-hidden />}
      </span>
      <span>
        <span className="hidden">{met === null ? "Not known yet: " : met ? "Reached: " : "Not reached: "}</span>
        {children}
      </span>
    </li>
  );
}

interface ChoiceProps<T> {
  title: string;
  help?: string;
  name: string;
  value: T;
  options: [T, string][];
  row?: boolean;
  disabled?: boolean;
  onPick: (value: T) => void;
}

function Choice<T>({ title, help, name, value, options, row, disabled, onPick }: ChoiceProps<T>) {
  return (
    <fieldset disabled={disabled} data-row={row}>
      <legend>{title}</legend>
      {help && <p>{help}</p>}
      <div>
        {options.map(([option, label]) => (
          <label key={label}>
            <input
              type="radio"
              className="hidden"
              name={name}
              checked={option === value}
              onChange={() => onPick(option)}
            />
            <span>{label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
