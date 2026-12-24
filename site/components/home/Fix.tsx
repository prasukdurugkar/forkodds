"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useState } from "react";
import { Fork, Rise } from "../Field";
import styles from "./Fix.module.css";

interface Row {
  model: string;
  days: number;
  bad: number[];
}

/** Measured with real Claude models, see docs/PAYMENTS.md. Which square is red says nothing. */
const MODELS: Row[] = [
  { model: "Claude Haiku 5.5", days: 60, bad: [13, 31, 52] },
  { model: "Claude Sonnet 5.6", days: 60, bad: [7, 38, 44] },
  { model: "Claude Opus 5.6", days: 40, bad: [16, 27] },
];

export function Fix() {
  const [fixed, setFixed] = useState(false);

  return (
    <section className={`sky ${styles.fix}`}>
      <Fork />
      <div className="wrap section">
        <h2 className="title">
          <Rise>A better model didn’t fix it. One line did.</Rise>
        </h2>
        <p className="lead">
          We gave three Claude models the same refunds, on days when 1 in 4 refund calls got no answer. Each of the three
          paid somebody twice. Our pretend Razorpay was kinder then than{" "}
          <Link href="/docs/payments/#what-a-real-razorpay-test-account-did">the real one</Link>, so it is probably worse.
        </p>

        <div className={styles.models}>
          {MODELS.map(({ model, days, bad }, place) => {
            const safe = fixed && place === 0;
            return (
              <figure key={model} className={`paper ${styles.model}`} data-safe={safe || undefined}>
                <figcaption>{model}</figcaption>
                <div className={styles.tiles} aria-hidden>
                  {Array.from({ length: days }, (_, day) => (
                    <i key={day} data-bad={(bad.includes(day) && !safe) || undefined} />
                  ))}
                </div>
                <p>
                  <strong>{safe ? 0 : bad.length}</strong> of {days} days
                </p>
              </figure>
            );
          })}
        </div>

        <div className={styles.code}>
          <pre>
            <code>
              <span>{"shop.payment.refund("}</span>
              <span>{"    payment_id,"}</span>
              <span>{'    {"amount": amount},'}</span>
              <AnimatePresence initial={false}>
                {fixed && (
                  <motion.span
                    key="fix"
                    className={styles.added}
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
                  >
                    {'    headers={"X-Refund-Idempotency": f"refund-{claim_id}"},'}
                  </motion.span>
                )}
              </AnimatePresence>
              <span>{")"}</span>
            </code>
          </pre>
          <div>
            <button type="button" className="button" aria-pressed={fixed} onClick={() => setFixed(!fixed)}>
              {fixed ? "Take the line out" : "Add the line"}
            </button>
            <p aria-live="polite">
              {fixed
                ? "Every try now carries the same key, so Razorpay knows the second one. Haiku ran 60 new days, and nobody was paid twice. That doesn’t prove never."
                : "Each try looks like a new refund, so Razorpay pays both."}
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
