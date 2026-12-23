"use client";

import { CheckIcon, XIcon } from "@phosphor-icons/react";
import { useId, useState } from "react";
import { allClean, inHundred, runsToProve } from "@/lib/chance";
import { Rise } from "../Field";
import styles from "./Miss.module.css";

const ODDS = [50, 100, 200, 500, 1_000, 2_000, 5_000, 10_000, 20_000];

/** The order in which squares fill up, so that they look scattered and never jump about. */
const ORDER = Array.from({ length: 100 }, (_, place) => (place * 37 + 11) % 100);

export function Miss() {
  const [place, setPlace] = useState(4);
  const id = useId();
  const odds = ODDS[place]!;
  const clean = allClean(odds, 100);
  const seen = Math.round(100 * (1 - clean));

  return (
    <section className={`wrap section ${styles.miss}`}>
      <div className={styles.words}>
        <h2 className="title">
          <Rise>A hundred clean tests prove very little</Rise>
        </h2>
        <label htmlFor={id}>
          Say the disaster happens in <b>1 in {odds.toLocaleString("en")}</b> runs
        </label>
        <input
          id={id}
          type="range"
          min={0}
          max={ODDS.length - 1}
          value={place}
          aria-valuetext={`1 in ${odds}`}
          onChange={(event) => setPlace(Number(event.target.value))}
        />
        <p className={styles.answer} aria-live="polite">
          <strong>{inHundred(clean)}</strong> tests of 100 runs see nothing wrong.
        </p>
        <p className={styles.more}>
          To show that it’s rarer than that, you need {runsToProve(odds).toLocaleString("en")} clean runs in a row.
        </p>
      </div>
      <figure>
        <div className={styles.grid} role="img" aria-label={`${seen} of 100 tests see the disaster`}>
          {ORDER.map((order, square) => (
            <i key={square} data-seen={order < seen || undefined} style={{ transitionDelay: `${order * 3}ms` }}>
              {order < seen ? <XIcon weight="bold" aria-hidden /> : <CheckIcon weight="bold" aria-hidden />}
            </i>
          ))}
        </div>
        <figcaption>Each square is a whole test of 100 runs. The blue ones passed. Only the red ones saw the disaster.</figcaption>
      </figure>
    </section>
  );
}
