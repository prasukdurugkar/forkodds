"use client";

import Link from "next/link";
import { useState } from "react";
import { SETUPS } from "@/lib/setups";
import { Rise } from "../Field";
import { Lines } from "../Lines";
import styles from "./Setup.module.css";

export function Setup() {
  const [chosen, setChosen] = useState(SETUPS[0]!);

  return (
    <section className="wrap section">
      <h2 className="title">
        <Rise>Test your own agent</Rise>
      </h2>
      <p className="lead">Pick what it does, and copy the lines. It needs Python 3.11 or newer, and no account.</p>
      <div className={styles.setup}>
        <fieldset>
          <legend>My agent does this</legend>
          {SETUPS.map((setup) => (
            <label key={setup.id}>
              <input
                type="radio"
                name="setup"
                className="hidden"
                checked={setup === chosen}
                onChange={() => setChosen(setup)}
              />
              <span>{setup.name}</span>
            </label>
          ))}
        </fieldset>
        <div className={styles.answer} aria-live="polite">
          <Lines lines={["pip install forkodds", ...chosen.lines]} />
          <p>{chosen.then}</p>
          <Link className="button" href={`/docs/${chosen.guide}/`}>
            Read the guide
          </Link>
        </div>
      </div>
    </section>
  );
}
