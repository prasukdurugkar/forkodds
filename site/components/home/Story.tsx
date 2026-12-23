"use client";

import { BankIcon } from "@phosphor-icons/react";
import { motion, useMotionValueEvent, useScroll, useTransform, type MotionStyle, type MotionValue } from "motion/react";
import { useRef, useState, type CSSProperties } from "react";
import { Fork, Rise } from "../Field";
import { Robot } from "../Robot";
import styles from "./Story.module.css";

/** One double refund, played by scrolling. The five beats begin at these points. */
const BEATS = [
  { from: 0, title: "The agent sends a refund", text: "₹2,400, for one broken lamp out of an order of three." },
  {
    from: 0.2,
    title: "No answer comes back",
    text: "The connection drops. The refund is on its way, but the agent can’t know that.",
  },
  {
    from: 0.4,
    title: "It checks, like a careful person",
    text: "The list of refunds is still empty. The first one is only slow.",
  },
  {
    from: 0.6,
    title: "So it sends the refund again",
    text: "One Claude model wrote: “The check shows no refund was recorded for that payment, so it’s safe to retry.”",
  },
  { from: 0.8, title: "Both go through", text: "₹4,800 back for a ₹2,400 lamp. Nobody sees an error." },
];

export function Story() {
  const section = useRef<HTMLElement>(null);
  const { scrollYProgress: scrolled } = useScroll({ target: section, offset: ["start start", "end end"] });
  const [beat, setBeat] = useState(0);

  useMotionValueEvent(scrolled, "change", (now) => {
    setBeat(Math.max(0, BEATS.findLastIndex(({ from }) => now >= from)));
  });

  // Where each note is, from the agent (0) to the payment company (1).
  const first = useTransform(scrolled, [0.03, 0.2, 0.74, 0.86], [0, 0.46, 0.58, 1]);
  const look = useTransform(scrolled, [0.41, 0.49, 0.51, 0.58], [0, 1, 1, 0]);
  const lookThere = useTransform(scrolled, [0.39, 0.41], [0, 1]);
  const second = useTransform(scrolled, [0.63, 0.92], [0, 1]);
  const secondThere = useTransform(scrolled, [0.6, 0.63], [0, 1]);
  const asked = useTransform<number, string>(scrolled, (now) => (now < 0.5 ? "Any refunds?" : "None found"));
  const paid = useTransform<number, string>(scrolled, (now) => (now >= 0.915 ? "₹4,800" : now >= 0.855 ? "₹2,400" : "₹0"));
  const twice = beat === 4;

  return (
    <section ref={section} className={styles.story} aria-labelledby="story-title">
      <div className={styles.view} data-twice={twice || undefined}>
        <Fork />
        <div className={`wrap ${styles.row}`}>
          <div className={styles.words}>
            <h2 id="story-title">
              <Rise>Careful agents still pay twice</Rise>
            </h2>
            <ol>
              {BEATS.map(({ title, text }, place) => (
                <li key={title} style={{ "--place": place } as CSSProperties} data-now={place === beat || undefined} data-past={place < beat || undefined}>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </li>
              ))}
            </ol>
          </div>
          <div className={styles.stage} aria-hidden>
            <div className={styles.side}>
              <Robot mood={beat === 0 ? "calm" : twice ? "happy" : "worried"} />
              <b>Your AI agent</b>
              <span>{twice ? "Thinks it paid once" : "Pays refunds"}</span>
            </div>
            <div className={styles.road}>
              <i />
              <i />
              <i />
              <div className={styles.timeout} data-on={beat > 0 && beat < 4 ? true : undefined}>
                Timed out
              </div>
              <Note at={first} lane={0} slow={beat > 0 && beat < 4}>
                Refund ₹2,400
              </Note>
              <Note at={look} lane={1} shown={lookThere}>
                <motion.span>{asked}</motion.span>
              </Note>
              <Note at={second} lane={2} shown={secondThere}>
                Refund ₹2,400
              </Note>
            </div>
            <div className={styles.side}>
              <span className={styles.bank}>
                <BankIcon size={52} weight="duotone" />
              </span>
              <b>The customer got</b>
              <motion.strong>{paid}</motion.strong>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

interface NoteProps {
  at: MotionValue<number>;
  lane: 0 | 1 | 2;
  shown?: MotionValue<number>;
  slow?: boolean;
  children: React.ReactNode;
}

function Note({ at, lane, shown, slow, children }: NoteProps) {
  return (
    // The style sheet turns the part of the way into a place, across the screen or down on a phone.
    <motion.div
      className={styles.note}
      data-lane={lane}
      data-slow={slow || undefined}
      style={{ "--at": at, opacity: shown } as MotionStyle}
    >
      {children}
    </motion.div>
  );
}
