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
            ForkOdds crash-tests it in a pretend world,{" "}
            <span className={styles.long}>finds the rare disaster, tells you the odds, and shows the fix.</span>
            <span className={styles.short}>then shows the odds and the fix.</span>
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
        <p className={styles.long}>
          Each line is a pretend day of a refund robot, played in your browser now. Lines fork where trouble
          begins. The red rings are days that lost ₹10,000:{" "}
          <b>about 1 in 6,400</b>. Open one.
        </p>
        <p className={styles.short}>
          <b>1 day in 6,400</b> loses ₹10,000. Tap a red ring.
        </p>
      </div>
    </section>
  );
}
