"use client";

import { OpenAiLogoIcon } from "@phosphor-icons/react";
import { useState } from "react";
import Link from "next/link";
import { siClaude, siCursor, siGooglegemini } from "simple-icons";
import { Lines } from "../Lines";
import { Rise } from "../Field";
import styles from "./Assistants.module.css";

const WAYS = [
  { name: "Claude Code", line: "claude mcp add forkodds -- forkodds mcp", icon: siClaude.path },
  { name: "Codex", line: "codex mcp add forkodds -- forkodds mcp", icon: null },
  { name: "Gemini CLI", line: "gemini mcp add forkodds forkodds mcp", icon: siGooglegemini.path },
];

const ASK = "Crash-test my agent. If it makes a mistake, fix it and check.";

/** What really happened when Claude Code (with Sonnet 5.5) was asked this, see docs/MCP.md. */
const LOG = [
  { what: "Set up the test", found: "It wrote the settings for a pretend Razorpay." },
  { what: "Ran 20 hard days", found: "Two of them paid a customer twice.", bad: true },
  { what: "Saved both, and read why", found: "The answer got lost, and the agent paid again." },
  { what: "Changed the code", found: "One change: a fixed key for every refund." },
  { what: "Played the two bad days again", found: "Gone in 10 of 10 tries. And 0 in 20 new days." },
];

export function Assistants() {
  const [way, setWay] = useState(WAYS[0]!);

  return (
    <section className={`wrap section ${styles.assistants}`}>
      <div className={styles.how}>
        <h2 className="title">
          <Rise>Or let your coding assistant do it</Rise>
        </h2>
        <p className="lead">Connect it once. Then ask in your own words.</p>
        <div className={styles.names} role="group" aria-label="Your assistant">
          {WAYS.map((each) => (
            <button key={each.name} type="button" aria-pressed={each === way} onClick={() => setWay(each)}>
              {each.icon ? (
                <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
                  <path d={each.icon} fill="currentColor" />
                </svg>
              ) : (
                <OpenAiLogoIcon size={22} aria-hidden />
              )}
              {each.name}
            </button>
          ))}
        </div>
        <Lines lines={["pip install forkodds", way.line]} />
        <p className={styles.other}>
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden>
            <path d={siCursor.path} fill="currentColor" />
          </svg>
          <Link href="/docs/assistants/">Cursor, VS Code and others</Link>
        </p>
      </div>
      <div className={styles.log}>
        <p className={styles.ask}>{ASK}</p>
        <ol>
          {LOG.map(({ what, found, bad }) => (
            <li key={what} data-bad={bad}>
              <b>{what}</b>
              <span>{found}</span>
            </li>
          ))}
        </ol>
        <p className={styles.took}>
          <strong>3 min 23 s</strong> A real run with Claude Code. It cost about 12 cents.
        </p>
      </div>
    </section>
  );
}
