"use client";

import { useEffect, useRef, type MouseEvent } from "react";
import { LIMIT, type Day } from "@sim/desk.ts";
import { rupees } from "@sim/words.ts";
import styles from "./Days.module.css";

const COLUMNS = 40;
const COUNT = 1000;
const CELL = 20;

/** 1,000 ordinary days, one square each. */
export function Days({ days, onOpen }: { days: Day[] | null; onOpen: (day: Day) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const rows = COUNT / COLUMNS;
  const lost = days?.filter((day) => day.lost >= LIMIT).length ?? 0;
  const some = (days?.filter((day) => day.lost > 0).length ?? 0) - lost;

  useEffect(() => {
    const paint = () => {
      const context = canvas.current!.getContext("2d")!;
      const style = getComputedStyle(canvas.current!);
      const colour = (name: string) => style.getPropertyValue(name);
      const [fine, loss, disaster] = [colour("--fine"), colour("--loss"), colour("--disaster")];
      context.clearRect(0, 0, COLUMNS * CELL, rows * CELL);
      for (let place = 0; place < COUNT; place++) {
        const day = days?.[place];
        const kind = !day || day.lost === 0 ? 0 : day.lost < LIMIT ? 1 : 2;
        const gap = [3, 2, 0][kind]!;
        context.fillStyle = [fine, loss, disaster][kind]!;
        context.fillRect(
          (place % COLUMNS) * CELL + gap,
          Math.floor(place / COLUMNS) * CELL + gap,
          CELL - 2 * gap,
          CELL - 2 * gap,
        );
      }
    };
    paint();
    addEventListener("themechange", paint);
    return () => removeEventListener("themechange", paint);
  }, [days, rows]);

  const at = (event: MouseEvent) => {
    const box = canvas.current!.getBoundingClientRect();
    const column = Math.floor(((event.clientX - box.left) / box.width) * COLUMNS);
    const row = Math.floor(((event.clientY - box.top) / box.height) * rows);
    return days?.[row * COLUMNS + column];
  };
  const worst = days?.reduce((most, day) => (day.lost > most.lost ? day : most));

  return (
    <figure className={styles.days}>
      <canvas
        ref={canvas}
        width={COLUMNS * CELL}
        height={rows * CELL}
        role="img"
        aria-label={`${COUNT.toLocaleString("en")} days: ${lost} lost ${rupees(LIMIT)} or more, ${some} lost less.`}
        onClick={(event) => {
          const day = at(event);
          if (day) onOpen(day);
        }}
      />
      <figcaption>
        <span data-kind="fine">{(COUNT - some - lost).toLocaleString("en")} lost nothing</span>
        <span data-kind="loss">{some} lost some money</span>
        <span data-kind="disaster">
          {lost} lost {rupees(LIMIT)} or more
        </span>
        {worst && worst.lost > 0 && (
          <button type="button" onClick={() => onOpen(worst)}>
            Read the worst day
          </button>
        )}
      </figcaption>
    </figure>
  );
}
