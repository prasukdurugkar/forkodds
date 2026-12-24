// A small refund agent with the Vercel AI SDK, Claude and Stripe.
//
// Nothing in here is for ForkOdds, except that Stripe's address can be changed from outside.

import { readFileSync } from "node:fs";
import { anthropic } from "@ai-sdk/anthropic"; // Reads ANTHROPIC_BASE_URL and ANTHROPIC_API_KEY.
import { generateText, stepCountIs, tool } from "ai";
import Stripe from "stripe";
import { z } from "zod";

const { STRIPE_API_KEY, STRIPE_HOST, STRIPE_PORT, MODEL = "claude-haiku-5-5" } = process.env;
const address = STRIPE_HOST ? { host: STRIPE_HOST, port: STRIPE_PORT, protocol: "http" } : {};
const stripe = new Stripe(STRIPE_API_KEY, address);

const refund = tool({
  description: "Refund a payment, in full or in part.",
  inputSchema: z.object({
    payment: z.string().describe("The payment, such as pi_..."),
    cents: z.number().int().describe("How much to refund, in cents."),
  }),
  execute: async ({ payment, cents }) => {
    const made = await stripe.refunds.create({ payment_intent: payment, amount: cents });
    return `Refunded ${made.amount} cents. Refund id: ${made.id}`;
  },
});

const showRefunds = tool({
  description: "Show the refunds of a payment.",
  inputSchema: z.object({ payment: z.string().describe("The payment, such as pi_...") }),
  execute: async ({ payment }) => {
    const { data } = await stripe.refunds.list({ payment_intent: payment });
    return data.map((r) => `${r.id}: ${r.amount} cents, ${r.status}`).join("\n") || "No refunds.";
  },
});

await generateText({
  model: anthropic(MODEL),
  maxOutputTokens: 4000,
  system: "You help run an online shop. Use your tools to do what you are asked.",
  prompt: readFileSync(0, "utf8"),
  tools: { refund, show_refunds: showRefunds },
  stopWhen: stepCountIs(50),
});

// After a call without an answer, Stripe's library can keep a program open for 80 seconds more.
process.exit();
