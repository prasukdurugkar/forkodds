import { FlagIcon } from "@phosphor-icons/react/dist/ssr";
import Link from "next/link";
import { Rise } from "../Field";
import styles from "./Steps.module.css";

/** Measured for a robot that checks three times and slips 1 time in 20. tests/pictures.test.ts plays it again. */
const STEPS = [
  { colour: "sun", odds: 3, red: 1, text: "days get into trouble" },
  { colour: "pink", odds: 23, red: 15, text: "of those get much worse" },
  { colour: "blue", odds: 91, red: 58, text: "of those lose ₹10,000" },
];

export function Steps() {
  return (
    <section aria-labelledby="steps-title">
      <div className={`wrap ${styles.words}`}>
        <h2 id="steps-title" className="title">
          <Rise>Split the rare day into steps you can count</Rise>
        </h2>
        <p className="lead">
          When a run gets into trouble, ForkOdds saves it and plays on from there, hundreds of times. It never has to
          wait for the whole disaster to happen at once.
        </p>
      </div>
      <ol className={styles.steps}>
        {STEPS.map(({ colour, odds, red, text }, place) => (
          <li key={colour} data-colour={colour}>
            {place > 0 && (
              <span className={styles.save}>
                <FlagIcon size={20} weight="fill" aria-hidden /> Saved, and played on
              </span>
            )}
            <p>
              <span>1 in</span> <strong>{odds}</strong> <span>{text}</span>
            </p>
            <div className={styles.tiles} aria-hidden>
              {Array.from({ length: odds }, (_, tile) => (
                <i key={tile} data-red={tile === red || undefined} />
              ))}
            </div>
          </li>
        ))}
      </ol>
      <div className={styles.sum}>
        <div className="wrap">
          <p>
            Together: about <strong>1 in 6,400</strong> days
          </p>
          <p>
            Waiting for one such day takes thousands of runs. Each step alone shows up within a hundred or so.{" "}
            <Link href="/docs/ideas/">How forking works</Link>
          </p>
        </div>
      </div>
    </section>
  );
}
