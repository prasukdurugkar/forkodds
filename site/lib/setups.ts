/** What an agent does, and the lines that test it. */
export interface Setup {
  id: string;
  name: string;
  /** The name under its logo on a phone. */
  short: string;
  lines: string[];
  then: string;
  guide: string;
}

const FREE = "The last line is a free test with a pretend AI. Then connect your own agent, as the guide shows.";

export const SETUPS: Setup[] = [
  { id: "stripe", name: "Refunds with Stripe", short: "Stripe", lines: ["forkodds init --for stripe", "forkodds test --ai pretend"], then: FREE, guide: "payments" },
  { id: "razorpay", name: "Refunds with Razorpay", short: "Razorpay", lines: ["forkodds init --for razorpay", "forkodds test --ai pretend"], then: FREE, guide: "payments" },
  { id: "payouts", name: "Payouts with RazorpayX", short: "RazorpayX", lines: ["forkodds init --for razorpay-payouts", "forkodds test --ai pretend"], then: FREE, guide: "shopify-and-payouts" },
  { id: "shopify", name: "Refunds with Shopify", short: "Shopify", lines: ["forkodds init --for shopify", "forkodds test --ai pretend"], then: FREE, guide: "shopify-and-payouts" },
  { id: "orders", name: "Orders in WooCommerce", short: "Woo", lines: ["forkodds init --for woocommerce", "forkodds test --ai pretend"], then: FREE, guide: "orders-and-bookings" },
  { id: "bookings", name: "Bookings in Cal.com", short: "Cal.com", lines: ["forkodds init --for cal-com", "forkodds test --ai pretend"], then: FREE, guide: "orders-and-bookings" },
  { id: "support", name: "Support tickets", short: "Tickets", lines: ["forkodds init --for stripe --tickets", "forkodds test --ai pretend"], then: FREE, guide: "support" },
  { id: "langgraph", name: "Built with LangGraph", short: "LangGraph", lines: ["forkodds init --example langgraph"], then: "You get a small agent that works, with its settings and the lines to run it.", guide: "agents" },
  { id: "openai", name: "Built with the OpenAI Agents SDK", short: "OpenAI", lines: ["forkodds init --example openai-agents"], then: "You get a small agent that works, with its settings and the lines to run it.", guide: "agents" },
  { id: "vercel", name: "Built with the Vercel AI SDK", short: "Vercel AI", lines: ["forkodds init --example vercel-ai"], then: "You get a small agent that works, with its settings and the lines to run it.", guide: "agents" },
  { id: "own", name: "Something else", short: "Something else", lines: ["forkodds init --tools tools.json", "forkodds test --runs 20 --repeats 0"], then: "Give it the list of tools that your agent already has. ForkOdds guesses what each does, and marks what you should check.", guide: "agents" },
];
