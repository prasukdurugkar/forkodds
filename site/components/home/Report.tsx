import Image from "next/image";
import Link from "next/link";
import { file } from "@/lib/site";
import { Rise } from "../Field";
import styles from "./Report.module.css";

export function Report() {
  return (
    <section className="wrap section">
      <h2 className="title">
        <Rise>You see every step of the bad run</Rise>
      </h2>
      <p className="lead">
        The report shows what the agent was told, what had really happened, how often it would happen, and what to change.
        This one is from Claude Opus 5.6.
      </p>
      <Link href="/evidence/" className={styles.picture}>
        <Image
          src={file("/pictures/opus-paid-twice.png")}
          width={1600}
          height={900}
          alt="Part of a real report. The agent looks up a refund, finds none, sends it again, and the customer is paid twice."
          unoptimized
        />
        <span>Read the real reports</span>
      </Link>
      <div className={styles.limits}>
        <h3>What it can’t tell you</h3>
        <dl>
          <div>
            <dt>That nothing can go wrong</dt>
            <dd>You get odds with a range around them. A mistake that never showed up isn’t in it.</dd>
          </div>
          <div>
            <dt>More than your pretend world knows</dt>
            <dd>If calls fail more often in real life than in the test, the odds are too kind.</dd>
          </div>
          <div>
            <dt>That others trust it already</dt>
            <dd>It’s a young open-source project, and we know of no company that relies on it yet.</dd>
          </div>
        </dl>
        <Link href="/docs/method/">How the method works, and how it was checked</Link>
      </div>
    </section>
  );
}
