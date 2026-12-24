"use client";

import { WarningIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { Fragment, useState } from "react";
import { Rise } from "../Field";
import { Lines } from "../Lines";
import styles from "./Scan.module.css";

/** The end of the example in docs/SCAN.md, with what the scan really says about it. */
const FIRST = 22;
const CODE = [
  "@tool",
  "def pay_out(account: str, amount: int) -> str:",
  '    """Send money to a seller."""',
  '    return stripe.Transfer.create(destination=account, amount=amount, currency="inr").id',
  "",
  "",
  "agent = create_agent(",
  '    "claude-sonnet-5-5",',
  "    tools=[show_refunds, refund, pay_out],",
  "    middleware=[ToolRetryMiddleware()],",
  ")",
];

const FINDINGS = [
  {
    line: 25,
    title: "pay_out has no key against a second call",
    text: "When a call gets no answer, an AI may call the tool again. If the first call went through, the money goes out twice.",
    fix: 'stripe.Transfer.create(..., idempotency_key=f"transfer-{claim_id}")',
  },
  {
    line: 31,
    title: "LangChain can run pay_out twice",
    text: "ToolRetryMiddleware runs every tool again after an error, and your AI never hears about it.",
    fix: 'ToolRetryMiddleware(tools=["show_refunds"])',
  },
];

/** The code keeps its indent when a long line breaks on a phone, which it may do after a bracket. */
function Code({ text }: { text: string }) {
  const indent = text.length - text.trimStart().length;
  const parts = text.trimStart().split(/(?<=\()/);
  return (
    <code style={{ "--indent": `${indent}ch` } as React.CSSProperties}>
      {parts.map((part, place) => (
        <Fragment key={place}>
          {place > 0 && <wbr />}
          {part}
        </Fragment>
      ))}
    </code>
  );
}

export function Scan() {
  const [open, setOpen] = useState(25);

  return (
    <section className="wrap section" aria-labelledby="scan-title">
      <h2 id="scan-title" className="title">
        <Rise>Two of these lines can pay twice</Rise>
      </h2>
      <p className="lead">
        One command reads your code and marks them, each with a fix. It takes seconds, needs no key, and sends nothing
        anywhere.
      </p>
      <ol className={styles.code} start={FIRST} aria-label="Lines 22 to 32 of an agent">
        {CODE.map((text, place) => {
          const line = FIRST + place;
          const finding = FINDINGS.find((each) => each.line === line);
          if (!finding)
            return (
              <li key={line}>
                <i aria-hidden>{line}</i>
                <Code text={text} />
              </li>
            );
          const shown = open === line;
          return (
            <li key={line} data-marked>
              <button
                type="button"
                aria-expanded={shown}
                aria-controls={`finding-${line}`}
                onClick={() => setOpen(shown ? 0 : line)}
              >
                <i aria-hidden>{line}</i>
                <Code text={text} />
                <WarningIcon size={20} weight="fill" aria-label="Show what is wrong here" />
              </button>
              <div id={`finding-${line}`} className={styles.finding} hidden={!shown}>
                <h3>{finding.title}</h3>
                <p>{finding.text}</p>
                <p className={styles.fix}>
                  <b>Fix</b> <code>{finding.fix}</code>
                </p>
              </div>
            </li>
          );
        })}
      </ol>
      <div className={styles.end}>
        <Lines lines={["pip install forkodds", "forkodds scan"]} />
        <p>
          It reads Python, JavaScript and TypeScript. It isn’t always right: on 134 public projects, 25 of its 41
          findings were. <Link href="/docs/scan/">What it finds, and what it can’t</Link>
        </p>
      </div>
    </section>
  );
}
