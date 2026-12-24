import { readFileSync } from "node:fs";
import path from "node:path";

/** The guides are the files in ../docs, the same ones that GitHub shows. */

export interface Guide {
  slug: string;
  /** Below the top folder of the repository. */
  file: string;
  /** The short name in the menu. The page itself uses the title in the file. */
  name: string;
  about: string;
}

export const GROUPS: { name: string; guides: Guide[] }[] = [
  {
    name: "Start here",
    guides: [
      { slug: "quickstart", file: "docs/QUICKSTART.md", name: "Quickstart", about: "Your first test in five minutes, free and without a key." },
      { slug: "ideas", file: "docs/IDEAS.md", name: "The ideas", about: "Disaster, luck, forking, odds and range, in plain words." },
      { slug: "report", file: "docs/REPORT.md", name: "Read a report", about: "What each part of a report means, and what to do about it." },
      { slug: "examples", file: "docs/EXAMPLES.md", name: "Examples", about: "Small agents that you can run and change." },
      { slug: "faq", file: "docs/FAQ.md", name: "Questions", about: "Short, honest answers to what people ask first." },
    ],
  },
  {
    name: "Test your agent",
    guides: [
      { slug: "agents", file: "docs/AGENTS.md", name: "Connect your agent", about: "A prompt, a function, or your whole agent in any language." },
      { slug: "payments", file: "docs/PAYMENTS.md", name: "Refunds", about: "A pretend Stripe and a pretend Razorpay." },
      { slug: "shopify-and-payouts", file: "docs/SHOPIFY_AND_PAYOUTS.md", name: "Shopify and payouts", about: "Refunds in Shopify, and payouts through RazorpayX." },
      { slug: "orders-and-bookings", file: "docs/ORDERS_AND_BOOKINGS.md", name: "Orders and bookings", about: "A pretend WooCommerce shop and Cal.com calendar." },
      { slug: "support", file: "docs/SUPPORT.md", name: "Support tickets", about: "An agent that decides by itself what to refund." },
      { slug: "assistants", file: "docs/MCP.md", name: "Claude, Codex, Gemini", about: "Let your coding assistant run the tests and fix the code." },
    ],
  },
  {
    name: "Fix and protect",
    guides: [
      { slug: "scan", file: "docs/SCAN.md", name: "Scan your code", about: "Finds the lines that let an AI pay twice, in seconds, without a key." },
      { slug: "fixes", file: "docs/FIXES.md", name: "Make an agent safe", about: "The usual mistakes, and code that prevents each one." },
      { slug: "guard", file: "docs/GUARD.md", name: "The guard", about: "Stands in front of the real payment company, and stops a second refund." },
      { slug: "ci", file: "docs/CI.md", name: "Stop risky changes", about: "Run the test on every pull request." },
      { slug: "team", file: "docs/TEAM.md", name: "Team dashboard", about: "One place for all results, on your own server." },
    ],
  },
  {
    name: "Look it up",
    guides: [
      { slug: "commands", file: "docs/COMMANDS.md", name: "Commands", about: "Every command and every option." },
      { slug: "settings", file: "docs/SETTINGS.md", name: "Settings", about: "Everything that forkodds.toml can hold." },
      { slug: "costs", file: "docs/COSTS.md", name: "Cost and time", about: "What tests cost, as measured, and how to make them cheaper." },
      { slug: "keys-and-data", file: "docs/KEYS_AND_DATA.md", name: "Keys and data", about: "What leaves your computer, and what doesn't." },
      { slug: "troubleshooting", file: "docs/TROUBLESHOOTING.md", name: "Troubleshooting", about: "Messages you may see, and what to do." },
      { slug: "changes", file: "CHANGELOG.md", name: "What changed", about: "Every version, newest first." },
    ],
  },
  {
    name: "How it works",
    guides: [
      { slug: "method", file: "docs/METHOD.md", name: "The method", about: "The maths, why it is unbiased, and how it was checked." },
      { slug: "architecture", file: "docs/ARCHITECTURE.md", name: "How it is built", about: "The parts of the code, and the hard problems." },
      { slug: "product", file: "docs/PRODUCT.md", name: "Who it is for", about: "The problem, the people who have it, and the limits." },
    ],
  },
];

const TOP = path.join(process.cwd(), "..");

export const GUIDES = GROUPS.flatMap((group) => group.guides);

export function read(guide: Guide): string {
  return readFileSync(path.join(TOP, guide.file), "utf8").replaceAll("\r\n", "\n");
}

export function titleOf(guide: Guide): string {
  return /^# (.+)$/m.exec(read(guide))?.[1] ?? guide.name;
}
