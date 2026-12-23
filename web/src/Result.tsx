import { useEffect, useRef } from "react";
import { DayGrid } from "./DayGrid.tsx";
import { LIMIT, type Day } from "./desk.ts";
import type { Test } from "./useTester.ts";
import { about, GOAL, judge, rupees, type Verdict } from "./words.ts";

interface Props {
  test: Test;
  chosen: Day | null;
  /** The rules on the form are no longer the ones tested here. */
  outdated: boolean;
  onChoose: (day: Day) => void;
}

const VERDICTS: Record<Verdict, string> = {
  reached: "Goal reached. Rare enough, and people keep little of the work.",
  "too many tickets": "Safe, but people do too much of the work.",
  unproven: "Close, but this test can't prove it's rare enough.",
  unsafe: "Not safe yet.",
};

export function Result({ test, chosen, outdated, onChoose }: Props) {
  const { ordinary, forked } = test;
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (forked && matchMedia("(max-width: 60rem)").matches) {
      heading.current?.scrollIntoView({ block: "start" });
    }
  }, [forked]);

  if (!ordinary) return <Waiting text="Working through 1,000 days" />;
  const disasters = ordinary.shown.filter((day) => day.lost >= LIMIT).length;
  const verdict = forked && judge(forked.odds, ordinary.ticketsPerDay);

  return (
    <section className="result" aria-live="polite">
      <div className="verdict">
        {forked && verdict ? (
          <>
            <h2 ref={heading}>{headline(forked.odds.chance, forked.odds.high)}</h2>
            {outdated && <p className="note">These are the results for your last robot. Test again to try the new rules.</p>}
            <p className={`judgement ${verdict.replaceAll(" ", "-")}`}>{VERDICTS[verdict]}</p>
          </>
        ) : (
          <h2 ref={heading}>Rewinding the risky moments</h2>
        )}
      </div>

      <DayGrid key={test.id} days={ordinary.shown} chosen={chosen} onChoose={onChoose} />

      {forked && (forked.odds.chance === 0 || disasters === 0) && (
        <p className="meaning">{meaning(forked.odds.chance, forked.odds.high)}</p>
      )}

      <dl className="numbers">
        <div>
          <dt>Money lost on an average day</dt>
          <dd>{rupees(ordinary.lostPerDay)}</dd>
        </div>
        <div>
          <dt>Tickets a person handles each day</dt>
          <dd>
            {ordinary.ticketsPerDay.toFixed(1)} of 8
            {ordinary.ticketsPerDay > GOAL.tickets && <span className="over"> over your limit</span>}
          </dd>
        </div>
      </dl>

      {forked?.disaster && (
        <button type="button" onClick={() => onChoose(forked.disaster!)}>
          Watch it lose {rupees(LIMIT)}
        </button>
      )}
    </section>
  );
}

function headline(chance: number, high: number): string {
  if (chance === 0) return `Loses ${rupees(LIMIT)} less than once in ${about(1 / high)} days`;
  return `Loses ${rupees(LIMIT)} about once in ${about(1 / chance)} days`;
}

function meaning(chance: number, high: number): string {
  if (chance === 0) {
    return `ForkOdds played a million more days and never saw a ${rupees(LIMIT)} loss. It can't promise zero, only that it's rarer than once in ${about(1 / high)} days.`;
  }
  const fleet = 1 / chance / 100;
  return `None of these 1,000 days lost ${rupees(LIMIT)}, so ordinary testing would have passed this robot. ForkOdds found the danger by rewinding. A shop running 100 of these robots would be hit about every ${fleet < 1.5 ? "day" : `${about(fleet)} days`}.`;
}

export function Waiting({ text }: { text: string }) {
  return (
    <section className="result" aria-live="polite">
      <div className="verdict">
        <h2>{text}</h2>
      </div>
    </section>
  );
}
