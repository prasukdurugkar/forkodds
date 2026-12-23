"use client";

import { CalendarCheckIcon, OpenAiLogoIcon, PuzzlePieceIcon, TicketIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useState } from "react";
import { siLanggraph, siRazorpay, siShopify, siStripe, siVercel, siWoo } from "simple-icons";
import { SETUPS } from "@/lib/setups";
import { Rise } from "../Field";
import { Lines } from "../Lines";
import styles from "./Setup.module.css";

const LOGOS: Record<string, string> = {
  stripe: siStripe.path,
  razorpay: siRazorpay.path,
  payouts: siRazorpay.path,
  shopify: siShopify.path,
  orders: siWoo.path,
  langgraph: siLanggraph.path,
  vercel: siVercel.path,
};
const ICONS = { bookings: CalendarCheckIcon, support: TicketIcon, openai: OpenAiLogoIcon, own: PuzzlePieceIcon };

function Logo({ id }: { id: string }) {
  const Icon = ICONS[id as keyof typeof ICONS];
  if (Icon) return <Icon weight="fill" aria-hidden />;
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <path d={LOGOS[id]} fill="currentColor" />
    </svg>
  );
}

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
                aria-label={setup.name}
                checked={setup === chosen}
                onChange={() => setChosen(setup)}
              />
              <span>
                <Logo id={setup.id} />
                <b>{setup.name}</b>
                <em>{setup.short}</em>
              </span>
            </label>
          ))}
        </fieldset>
        <div className={styles.answer} aria-live="polite">
          <h3>{chosen.name}</h3>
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
