import Link from "next/link";
import { Rise } from "../Field";
import styles from "./Hero.module.css";
import { Space } from "./Space";

export function Hero() {
  return (
    <section className={`night ${styles.hero}`}>
      <div className={`wrap ${styles.words}`}>
        <h1>
          <Rise now>How often will your AI agent pay someone twice?</Rise>
        </h1>
        <div data-words>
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
      <div className={styles.space}>
        <Space />
      </div>
      <div className={`wrap ${styles.caption}`}>
        <p>
          Each line is a pretend day of a refund robot, played in your browser now. Lines fork where trouble begins.
          The red rings are days that lost ₹10,000: <b>about 1 in 6,400</b>. Click one.
        </p>
      </div>
    </section>
  );
}
