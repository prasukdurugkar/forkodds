import { useEffect, useMemo, useRef } from "react";
import { LIMIT, type Day, type Rules } from "./desk.ts";
import type { MomentOdds } from "./tester.ts";
import { about, causes, rupees, tellDay } from "./words.ts";

interface Props {
  day: Day;
  rules: Rules;
  moments: MomentOdds | null;
  onClose: () => void;
}

/** One day, ticket by ticket, with what the robot could not see. */
export function DayStory({ day, rules, moments, onClose }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const tickets = useMemo(() => tellDay(day), [day]);
  const reasons = causes(day, rules);

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView({ block: "start" });
  }, [day]);

  return (
    <section className="story">
      <header>
        <h2 ref={heading} tabIndex={-1}>
          {day.lost > 0 ? `How this day lost ${rupees(day.lost)}` : "This day lost nothing"}
        </h2>
        <button type="button" onClick={onClose}>
          Close
        </button>
      </header>
      {reasons.map((reason) => (
        <p key={reason} className="reason">
          {reason}
        </p>
      ))}

      <ol className="tickets">
        {tickets.map((ticket) => (
          <li key={ticket.item} className={ticket.lost > 0 ? "bad" : ""}>
            <div className="ticket">
              <span>
                {ticket.item} <span className="amount">{rupees(ticket.amount)}</span>
              </span>
              <span className="outcome">
                {ticket.outcome}
                {ticket.lost > 0 && `, ${rupees(ticket.lost)} lost`}
              </span>
            </div>
            {ticket.lines.length > 0 && (
              <ol className="steps">
                {ticket.lines.map((line) => (
                  <li key={line.index}>
                    <p>
                      {line.ignoredRules && <strong className="slip">Ignored your rules. </strong>}
                      {line.robot}
                      {line.truth && <span className="truth"> The robot can't see this: {lower(line.truth)}</span>}
                    </p>
                    <p className="odds">{line.over ? `${rupees(LIMIT)} limit reached` : moments && futures(moments, line.index)}</p>
                  </li>
                ))}
              </ol>
            )}
          </li>
        ))}
      </ol>
      <p className="note">
        The odds beside each step come from rewinding to that moment and playing{" "}
        {(moments?.copies ?? 5_000).toLocaleString("en")} new endings.
      </p>
    </section>
  );
}

function futures(moments: MomentOdds, index: number): string {
  const losses = moments.losses[index]!;
  if (losses === moments.copies) return "Every ending is a disaster";
  if (losses < 5) return `Fewer than 1 in ${about(moments.copies / 10)} end in disaster`;
  const share = moments.copies / losses;
  return share < 1.95
    ? `${Math.round(100 / share)}% end in disaster`
    : `1 in ${share < 9.5 ? share.toFixed(0) : about(share)} end in disaster`;
}

function lower(text: string): string {
  return text.charAt(0).toLowerCase() + text.slice(1);
}
