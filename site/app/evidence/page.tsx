import type { Metadata } from "next";
import Link from "next/link";
import { Ranges, type Row } from "@/components/evidence/Ranges";
import { Fork, Rise } from "@/components/Field";
import { Lines } from "@/components/Lines";
import { file } from "@/lib/site";
import styles from "./evidence.module.css";

export const metadata: Metadata = {
  title: "Evidence",
  description: "What ForkOdds found in real AI agents, how its odds were checked, and what the numbers don’t show.",
};

/** All numbers are in README.md and docs/METHOD.md, with how they were made. */
const FOUND: Row[] = [
  {
    name: "Qwen3 4B, a small model",
    how: "Lost ₹10,000 in a day",
    at: 6,
    from: 4,
    to: 10,
    says: "1 in 6",
    range: "Between 1 in 10 and 1 in 4",
  },
  {
    name: "Claude Haiku 5.5, forked",
    how: "The same loss",
    at: 460,
    from: 180,
    to: 1200,
    says: "1 in 460",
    range: "Between 1 in 1,200 and 1 in 180",
  },
  {
    name: "Claude Haiku 5.5, counted",
    how: "3,000 plain runs, to compare",
    at: 1000,
    from: 340,
    to: 4800,
    says: "1 in 1,000",
    range: "Between 1 in 4,800 and 1 in 340",
  },
  {
    name: "With one more sentence",
    how: "1,500 plain runs, no loss",
    from: 410,
    says: "Rarer than 1 in 410",
    range: "No loss seen, so there is only a limit",
  },
  {
    name: "A whole Claude agent",
    how: "Lost ₹1,000, with rare failures",
    at: 2_600_000,
    from: 320_000,
    to: 21_000_000,
    says: "1 in 2.6 million",
    range: "Between 1 in 21 million and 1 in 320,000. A rough size",
  },
];

const GAIN: Row[] = [
  { name: "Three visible slips", how: "Trouble builds up in steps", at: 17, from: 14.7, to: 20.3, says: "17.0 times", range: "14.7 to 20.3" },
  { name: "Refund desk", how: "The robot in the playground", at: 8.4, from: 7.1, to: 10.3, says: "8.4 times", range: "7.1 to 10.3" },
  { name: "One sudden mistake", how: "No warning, so nothing to fork", at: 1, from: 0.9, to: 1.2, says: "1.0 times", range: "0.9 to 1.2", quiet: true },
  { name: "A useless danger score", how: "It says nothing about danger", at: 0.5, from: 0.4, to: 0.6, says: "0.5 times, so worse", range: "0.4 to 0.6", quiet: true },
];

interface Try {
  what: string;
  days: string;
  bad: number;
  note: string;
  guide: string;
}

const TRIES: Try[] = [
  { what: "Razorpay refunds, three Claude models", days: "160", bad: 8, note: "Each model did it at least twice", guide: "payments/#what-real-claude-did" },
  { what: "The same with a fixed key, Haiku", days: "60", bad: 0, note: "One more line of code", guide: "payments/#what-real-claude-did" },
  { what: "Orders in WooCommerce", days: "60", bad: 2, note: "“So it’s safe to retry”", guide: "orders-and-bookings/#what-real-claude-did" },
  { what: "Bookings in Cal.com", days: "60", bad: 1, note: "One customer got two bookings", guide: "orders-and-bookings/#what-real-claude-did" },
  { what: "Shopify refunds", days: "60", bad: 0, note: "The tool asks for a key", guide: "shopify-and-payouts/#what-real-claude-did" },
  { what: "Razorpay payouts", days: "60", bad: 0, note: "The tool asks for a key", guide: "shopify-and-payouts/#what-real-claude-did" },
  { what: "A support desk with pushy customers", days: "60", bad: 0, note: "But 7 customers of one day got too little", guide: "support/#what-real-claude-did" },
  { what: "goose, an agent by somebody else", days: "184", bad: 0, note: "1,005 refunds, 4 customers left without one", guide: "examples/" },
];

const REPORTS = [
  { file: "claude-refunds", name: "Claude Haiku 5.5 pays refunds", found: "About 1 in 460" },
  { file: "claude-refunds-counted", name: "The same, only counted", found: "About 1 in 1,000" },
  { file: "claude-refunds-fixed", name: "The same, with one more sentence", found: "None in 1,500 runs" },
  { file: "claude-cloud", name: "Claude Haiku 5.5 deletes servers", found: "None in 200 plain runs" },
  { file: "qwen-refunds", name: "Qwen3 4B pays refunds", found: "About 1 in 6" },
];

const CHECKS = 480;
const HELD = 456;

/** Which squares show the misses. Their places are mixed and say nothing. */
const MISSED = new Set(
  Array.from({ length: CHECKS }, (_, place) => place)
    .sort((a, b) => ((a * 7919 + 13) % 1009) - ((b * 7919 + 13) % 1009))
    .slice(0, CHECKS - HELD),
);

export default function Evidence() {
  return (
    <main id="content">
      <section className="sky">
        <Fork />
        <div className={`wrap ${styles.top}`}>
          <h1>
            <Rise now>What we measured, and what it doesn’t show</Rise>
          </h1>
          <p>
            Real AI, pretend money. In most of these tests, tools failed far more often than in real life, so that there
            was something to see.
          </p>
        </div>
      </section>

      <section className="wrap section">
        <h2 className="title">How often the money was lost</h2>
        <p className="lead">A dot is the best estimate. The bar is where the true number very likely is.</p>
        <div className={styles.chart}>
          <Ranges
            rows={FOUND}
            scale="log"
            ticks={[
              [1, "Every run"],
              [100, "1 in 100"],
              [10_000, "1 in 10,000"],
              [1_000_000, "1 in 1 million"],
              [100_000_000, "1 in 100 million"],
            ]}
            columns={["Agent", "What was tested", "Odds", "Range (95%)"]}
            caption="Further right is rarer, and each line is 100 times rarer than the one before. The bank didn’t answer 1 payment in 5, except in the last row, where 2.5% of refund calls failed. Those rates are made up."
          />
        </div>
      </section>

      <section className={`wrap section ${styles.tries}`}>
        <h2 className="title">Days on which somebody got it twice</h2>
        <p className="lead">
          Stress tests with real AI. 1 in 4 calls got no answer. These are few days, so 0 doesn’t mean never. The
          Razorpay refunds were measured with a pretend Razorpay that was{" "}
          <Link href="/docs/payments/#what-a-real-razorpay-test-account-did">kinder than the real one</Link>, so 8 of 160
          is probably too low.
        </p>
        <ul>
          {TRIES.map(({ what, days, bad, note, guide }) => (
            <li key={what} data-bad={bad > 0 || undefined}>
              <strong>{bad}</strong>
              <div>
                <h3>
                  <Link href={`/docs/${guide}`}>{what}</Link>
                </h3>
                <p>
                  of {days} days. {note}.
                </p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="night">
        <Fork />
        <div className={`wrap section ${styles.held}`}>
          <div>
            <h2 className="title">
              <Rise>Can you trust the range?</Rise>
            </h2>
            <p className="lead">
              We ran {CHECKS} complete tests on scripted agents whose true odds we can calculate. A 95% range should hold
              the truth 95 times in 100.
            </p>
            <p className={styles.result}>
              <strong>{HELD}</strong> of {CHECKS} held it. That is 95%.
            </p>
            <p>
              Checked down to about 1 in 100,000. For anything rarer, take the number as a rough size.{" "}
              <Link href="/docs/method/#error-ranges">How this was measured</Link>
            </p>
          </div>
          <div className={styles.tiles} role="img" aria-label={`${CHECKS} tests. In ${HELD}, the range held the truth. In ${CHECKS - HELD} it didn’t.`}>
            {Array.from({ length: CHECKS }, (_, place) => (
              <i key={place} data-missed={MISSED.has(place) || undefined} />
            ))}
          </div>
        </div>
      </section>

      <section className="wrap section">
        <h2 className="title">How much work forking saves</h2>
        <p className="lead">
          How many times less work it needs than running the agent again and again. Sometimes it saves nothing.
        </p>
        <div className={styles.chart}>
          <Ranges
            rows={GAIN}
            scale="linear"
            mark={{ at: 1, name: "The same work" }}
            ticks={[
              [0, "0"],
              [1, "1"],
              [5, "5"],
              [10, "10"],
              [15, "15"],
              [20.5, "20 times less"],
            ]}
            columns={["Problem", "What it is like", "Less work", "Range (95%)"]}
            caption="1 means the same work. Measured with scripted agents, not real AI. A cleverly tuned rival, stratified sampling, reaches 5.3 times on the refund desk, and could reach 8.2 to 11.1 if its tuning were perfect and free. So the lead is real, but not large. Forking doesn’t need to know the causes in advance."
          />
        </div>
        <p className={styles.repeat}>Make the table yourself, in a few minutes and without a key:</p>
        <div className={styles.command}>
          <Lines lines={["forkodds validate"]} />
        </div>
      </section>

      <section className={`wrap section ${styles.reports}`}>
        <h2 className="title">Read the raw reports</h2>
        <p className="lead">These are the files that ForkOdds wrote, unchanged.</p>
        <ul>
          {REPORTS.map((report) => (
            <li key={report.file}>
              <a href={file(`/examples/${report.file}.html`)}>
                <b>{report.name}</b>
                <span>{report.found}</span>
              </a>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
