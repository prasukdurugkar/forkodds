"use client";

import { XIcon } from "@phosphor-icons/react";
import { useImperativeHandle, useRef, useState, type Ref } from "react";
import type { Day } from "@sim/desk.ts";
import { rupees, tellDay } from "@sim/words.ts";
import styles from "./DayDialog.module.css";

export interface DayDialogHandle {
  open: (day: Day) => void;
}

/** What happened on one pretend day, customer by customer. */
export function DayDialog({ ref }: { ref: Ref<DayDialogHandle> }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [day, setDay] = useState<Day | null>(null);

  useImperativeHandle(ref, () => ({
    open(next) {
      setDay(next);
      dialog.current?.showModal();
    },
  }));

  return (
    <dialog
      ref={dialog}
      className={`paper ${styles.dialog}`}
      aria-labelledby="day-title"
      onClick={(event) => event.target === dialog.current && dialog.current.close()}
    >
      {day && (
        <div className={styles.inside}>
          <button type="button" className={styles.close} aria-label="Close" onClick={() => dialog.current?.close()}>
            <XIcon size={21} aria-hidden />
          </button>
          <h2 id="day-title">{day.lost ? `How this day lost ${rupees(day.lost)}` : "How this day went"}</h2>
          <p className={styles.intro}>
            The robot had eight refunds to pay. It can’t see what is written in red.
          </p>
          <DayStory day={day} />
        </div>
      )}
    </dialog>
  );
}

export function DayStory({ day }: { day: Day }) {
  const tickets = tellDay(day);
  const unusual = tickets.filter(({ lines }) => lines.length);
  const rest = tickets.length - unusual.length;
  return (
    <div className={styles.day}>
      {unusual.map(({ item, amount, lines, lost, outcome }) => (
        <section key={item}>
          <h3>
            {item}, {rupees(amount)}
            <span data-lost={lost > 0 || undefined}>{outcome}</span>
          </h3>
          <ol>
            {lines.map((line) => (
              <li key={line.index} data-lost={line.lost > 0 || undefined}>
                {line.robot}
                {line.ignoredRules && <em> It ignored its rules here.</em>}
                {line.truth && <strong>{line.truth}</strong>}
                {line.lost > 0 && <strong>{rupees(line.lost)} lost.</strong>}
              </li>
            ))}
          </ol>
        </section>
      ))}
      {rest > 0 && <p>Nothing unusual happened with the other {rest === 1 ? "one" : rest}.</p>}
    </div>
  );
}
