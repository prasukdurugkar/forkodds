import Link from "next/link";
import { Fork, Rise } from "../Field";
import { Days } from "./Days";
import styles from "./Hero.module.css";

export function Hero() {
  return (
    <section className={`sun bright ${styles.hero}`}>
      <Fork />
      <div className={`wrap ${styles.words}`}>
        <h1>
          <Rise now>How often will your AI agent pay someone twice?</Rise>
        </h1>
        <div>
          <p>
            ForkOdds crash-tests it in a pretend world, finds the rare disaster, tells you the odds, and shows the fix.
          </p>
          <div className={styles.go}>
            <Link className="button" href="/docs/quickstart/">
              Run a free test
            </Link>
            <Link className="button quiet" href="/playground/">
              Open the playground
            </Link>
          </div>
        </div>
      </div>
      <div className={styles.days}>
        <Days />
      </div>
      <div className={`wrap ${styles.caption}`}>
        <p>
          Each line is a pretend day of a refund robot, played in your browser now.{" "}
          <span>Lines fork where trouble begins. </span>The red rings are days that lost ₹10,000:{" "}
          <b>about 1 in 6,400</b>. Open one.
        </p>
      </div>
    </section>
  );
}
