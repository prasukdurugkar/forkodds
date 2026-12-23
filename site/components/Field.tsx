import type { ReactNode } from "react";
import styles from "./Field.module.css";

const LINES = ["M-40 860H500L900 480H2000", "M500 860H2000", "M900 480 1180 200H2000", "M900 480 1100 660H2000", "M1180 200 1330 60H2000"];

/** The forking line of the logo, running through a field of colour. It draws itself as the field comes into view. */
export function Fork() {
  return (
    <svg className={styles.fork} viewBox="0 0 1920 1000" preserveAspectRatio="xMidYMid slice" aria-hidden>
      {LINES.map((line, order) => (
        <path key={line} d={line} pathLength={1} style={{ "--order": order } as React.CSSProperties} />
      ))}
    </svg>
  );
}

/** A headline whose words rise one after the other. `now` plays it at once, for the top of a page. */
export function Rise({ children, now }: { children: string; now?: boolean }) {
  return (
    <span className={`rise ${now ? "now" : ""}`}>
      {children.split(" ").flatMap((word, place): ReactNode[] => [
        place ? " " : null,
        <span key={place} style={{ "--word": place } as React.CSSProperties}>
          <span>{word}</span>
        </span>,
      ])}
    </span>
  );
}

const STRIPES = ["sun", "ink", "sky", "crimson", "mint", "pink"];

/** One line shoots across, splits into six, and they run out again: the cut between two scenes of the film. */
export function Wipe() {
  return (
    <div className={styles.wipe} aria-hidden>
      {STRIPES.map((name, place) => (
        <i key={name} data-colour={name} style={{ "--away": Math.abs(place - 2.5) } as React.CSSProperties} />
      ))}
    </div>
  );
}
