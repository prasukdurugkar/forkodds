import { Fragment } from "react";
import { Copy } from "./docs/Copy";
import styles from "./Lines.module.css";

/** Commands to copy, each with its own button. */
export function Lines({ lines }: { lines: string[] }) {
  return (
    <ul className={styles.lines}>
      {lines.map((line) => (
        <li key={line}>
          <code>
            {line.split(" ").map((word, place) => (
              // A line may break between words, but not after a dash.
              <Fragment key={place}>
                {place > 0 && " "}
                <span>{word}</span>
              </Fragment>
            ))}
          </code>
          <Copy text={line} className={styles.copy} />
        </li>
      ))}
    </ul>
  );
}
