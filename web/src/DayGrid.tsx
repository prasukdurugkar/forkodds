import type { MouseEvent } from "react";
import { LIMIT, type Day } from "./desk.ts";
import { rupees } from "./words.ts";

const COLUMNS = 50;
const CELL = 20;

interface Props {
  days: Day[];
  chosen: Day | null;
  onChoose: (day: Day) => void;
}

/** One square for each ordinary day. */
export function DayGrid({ days, chosen, onChoose }: Props) {
  const rows = Math.ceil(days.length / COLUMNS);
  const disasters = days.filter((day) => day.lost >= LIMIT).length;
  const losses = days.filter((day) => day.lost > 0).length - disasters;

  // For the keyboard and for thumbs, which can't hit one small square: each press shows the next one.
  const costly = days.filter((day) => day.lost > 0);
  const next = costly[(costly.indexOf(chosen!) + 1) % costly.length];

  const choose = (event: MouseEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const column = Math.floor(((event.clientX - box.left) / box.width) * COLUMNS);
    const row = Math.floor(((event.clientY - box.top) / box.height) * rows);
    const day = days[row * COLUMNS + column];
    if (day) onChoose(day);
  };

  return (
    <figure className="days">
      <svg
        viewBox={`0 0 ${COLUMNS * CELL} ${rows * CELL}`}
        role="img"
        aria-label={`${days.length} days: ${disasters} lost ${rupees(LIMIT)} or more, ${losses} lost less.`}
        onClick={choose}
      >
        {days.map((day, index) => {
          const kind = day.lost >= LIMIT ? "disaster" : day.lost > 0 ? "loss" : "fine";
          const inset = kind === "disaster" ? 0 : 3;
          return (
            <rect
              key={index}
              className={`${kind}${day === chosen ? " chosen" : ""}`}
              x={(index % COLUMNS) * CELL + inset}
              y={Math.floor(index / COLUMNS) * CELL + inset}
              width={CELL - 2 * inset}
              height={CELL - 2 * inset}
            />
          );
        })}
      </svg>
      <figcaption>
        <span>One square is one pretend day. Pick any to see what happened.</span>
        <span className="key fine">{(days.length - losses - disasters).toLocaleString("en")} days lost nothing</span>
        <span className="key loss">{losses} lost some money</span>
        <span className="key disaster">
          {disasters} lost {rupees(LIMIT)} or more
        </span>
        {next && (
          <button type="button" className="small" onClick={() => onChoose(next)}>
            Show a day that lost money
          </button>
        )}
      </figcaption>
    </figure>
  );
}
