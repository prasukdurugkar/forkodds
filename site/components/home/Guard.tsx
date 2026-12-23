"use client";

import { ShieldCheckIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useState } from "react";
import { Fork, Rise } from "../Field";
import { Lines } from "../Lines";
import { Robot } from "../Robot";
import styles from "./Guard.module.css";

const MOST = 3;

/** You are the careless agent. The same tries go to the payment company directly, and through the guard. */
export function Guard() {
  const [tries, setTries] = useState(0);
  const amount = (count: number) => `₹${(2400 * count).toLocaleString("en-IN")}`;
  const says =
    tries === 0
      ? "Send a refund of ₹2,400. Its answer will get lost."
      : tries < MOST
        ? "No answer. A careless agent tries again."
        : "Enough damage for today.";

  return (
    <section className={`night ${styles.guard}`}>
      <Fork />
      <div className="wrap section">
        <h2 className="title">
          <Rise>Put a guard in front of the real money</Rise>
        </h2>
        <p className="lead">
          Testing finds the mistake. The guard stops it in real life: it stands between your agent and Stripe, Razorpay or
          Shopify, and lets each refund out once.
        </p>

        <div className={styles.play}>
          <div className={styles.you}>
            <Robot size={112} mood={tries === 0 ? "calm" : "worried"} />
            <p aria-live="polite">{says}</p>
            {tries < MOST ? (
              <button type="button" className="button" onClick={() => setTries(tries + 1)}>
                {tries === 0 ? "Send the refund" : "Send it again"}
              </button>
            ) : (
              <button type="button" className="button" onClick={() => setTries(0)}>
                Start again
              </button>
            )}
          </div>
          <Way name="Without the guard" tries={tries} out={tries} total={amount(tries)} bad={tries > 1} />
          <Way name="With the guard" tries={tries} out={Math.min(tries, 1)} total={amount(Math.min(tries, 1))} guarded />
        </div>

        <div className={styles.more}>
          <div>
            <h3>Try the real one with pretend money</h3>
            <p>
              It also asks a person before anything unusual, and keeps your payment key away from the agent. Do you use
              only Stripe, with a person who approves each refund? Then you may not need it.
            </p>
            <Link href="/docs/guard/">How the guard works</Link>
          </div>
          <Lines lines={["pip install forkodds", "forkodds guard --demo"]} />
        </div>
      </div>
    </section>
  );
}

interface WayProps {
  name: string;
  tries: number;
  out: number;
  total: string;
  bad?: boolean;
  guarded?: boolean;
}

function Way({ name, tries, out, total, bad, guarded }: WayProps) {
  return (
    <div className={`paper ${styles.way}`} data-bad={bad || undefined}>
      <h3>
        {guarded && <ShieldCheckIcon size={24} weight="fill" aria-hidden />}
        {name}
      </h3>
      <div className={styles.notes} data-guarded={guarded || undefined} aria-hidden>
        {Array.from({ length: tries }, (_, place) => (
          <span key={place} data-held={place >= out || undefined}>
            ₹2,400
          </span>
        ))}
      </div>
      <p>
        The customer got <strong key={total}>{total}</strong>
      </p>
    </div>
  );
}
