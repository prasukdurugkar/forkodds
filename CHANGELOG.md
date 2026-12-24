# Changes

## 0.7.0

- New: `forkodds scan` reads your code and points at the lines that let an AI pay, order or book twice, each with a fix. It takes seconds, needs no key, and reads Python, JavaScript and TypeScript. It knows what LangChain, LangGraph, CrewAI, the OpenAI Agents SDK and common retry helpers do by themselves. There is a GitHub Action, a pre-commit hook, and a tool for AI assistants. On 134 public projects it had never seen, 25 of its 41 findings were right. [What it finds, and how good it is](docs/SCAN.md)
- The pretend Razorpay now does what a real Razorpay test account did. It no longer refuses a second refund without a key while the first is on its way. So the odds for Razorpay refunds go up: with the pretend AI, from about 1 in 130 runs to about 1 in 67. A comparison with an older report says that the test changed.
- New: `tests/real_razorpay.py` asks a real Razorpay test account and the pretend one the same questions. [What it found](docs/PAYMENTS.md#what-a-real-razorpay-test-account-did)
- Fixed: `forkodds test refunds-no-reference --ai pretend` tested nothing. The pretend AI sent a reference that this older bank has no place for, so every payment was refused.
- The report page shows the answer of `--compare-with`: worse, better, or no clear change. Before, only the terminal did.
- **More correct odds for rare disasters.** When a single ordinary run went wrong by bad luck, the headline jumped from, say, 1 in 9,000 to 1 in 100, and `--compare-with` could call an unchanged agent worse. In 1,800 comparisons of an agent with itself, that now happens in 0.4%. Before, it was 4% to 5% for such rare disasters.
- The guard with `once = false` paid the same claim twice if the amounts differed. Now a person has to agree. `Ticket-2` and `ticket-2` are the same claim.
- The guard says that it holds everything when its own records can't be written, and `/healthz` says so too. Before, agents got an empty error after half a minute.
- The guard answers a repeat with the refund that went out, also when a later one for the same payment waits for a person. It passes on `Retry-After` and the company's request id, keeps the agent's `Stripe-Version`, and gives up on an answer that only drips in.
- What an agent writes can't become a link or a call to everybody in the guard's chat messages.
- Two dashboards on one computer no longer sign each other out. **You have to sign in once more after this update.**
- `forkodds mcp` keeps running after messages and names of folders that make no sense, and a running test ends with it, also when the assistant is ended the hard way.
- An agent program that uses its tools for ever without asking its AI is stopped after 300 calls. Before, the test never ended.
- Odd input from an AI, such as an empty id or an amount of `NaN`, is refused as the real company would. Before, some of it ended the test. The pretend payouts refuse less than 100 paise, and the pretend Razorpay refunds everything when a web request leaves out the amount.
- A `limit` that no run can reach is refused, because every agent would pass. So is `--failure-runs 0`.
- Wrong options, and a report that can't be written, are found before a test and not after it.
- Settings and instructions saved as UTF-16, as older versions of PowerShell do, can be read. A stress test and a normal one are no longer compared.
- A model at another address (`ai` with `url`) can have `prices`, so that `max_dollars` works for it.
- Clearer messages for a first try: a missing or wrong key names the variable and says how to set it, an agent in Node.js that lacks a package says `npm install`, and a misspelled option or `world` gets a suggestion. On the page, a test without a key says so. Before, it ended with "ForkOdds closed before the test was done".
- The example for the Vercel AI SDK no longer waits 80 seconds after a refund without an answer.
- When an AI refuses many requests at once because it's busy, a test waits a second or two and goes on. Before, it stood still for a minute.
- The command that saves your key also works in Windows PowerShell 5.1.
- New: `forkodds --version`.
- When port 8318 is in use, the guard and the dashboard say why, and which command to use instead.

## 0.6.1

- Fixed: a test stopped with "gave a different result when the same run was replayed" if an agent's last act was a tool call while a slow one was still on its way.
- `forkodds learn` beside a ready-made system, such as `world = "stripe"`, says which `no_answer` to write under `[payments]`. Before, it ended with an error.
- `forkodds test --markdown` makes the folder if it is missing. Before, it crashed after the whole test.
- When the spending limit for your own agents on the page is used up, the message says where to raise it, also if your agent's settings hold a lower one.
- Error messages from other programs end with a full stop before the next sentence, and the settings for WooCommerce say "an order".

## 0.6.0

- New: `forkodds mcp` lets AI assistants use ForkOdds by themselves: Claude Code, Codex, Gemini CLI and others that speak MCP. They find your agent, set up a test, run it, and get the cause with the code that fixes it. They stay in your project's folder and below a spending limit. [How to connect](docs/MCP.md)
- New: `forkodds test --stress` makes 1 in 4 calls time out, so that a few runs show how your agent copes. The page had this already.
- Without an active environment, your agent is started with the Python in your project's `.venv`.
- The result of a stress test no longer says how often a day it would happen. Real days are kinder.

## 0.5.0

- New: the guard also stands in front of payouts through RazorpayX: `company = "razorpay-payouts"`. The same invoice is never paid twice, one person isn't paid once by bank and once by UPI, and next week's pay goes out without a question. Try it with `forkodds guard --demo razorpay-payouts`.
- New: the guard for Shopify: `company = "shopify"`. It reads the GraphQL that your agent writes, lets questions and refunds through, and nothing else that changes something. Try it with `forkodds guard --demo shopify`.
- New: a pretend Cal.com and a pretend WooCommerce, for agents that book appointments or enter orders: `forkodds init --for cal-com` or `--for woocommerce`. In a stress test, Claude Haiku 5.5 made a duplicate order on 2 of 60 days, and booked a customer twice on 1 of 60: it heard that the time was taken, by its own booking that had got no answer.
- New: `forkodds save --from-guard` turns what the guard saw into tests. If an agent asked twice for the same refund, you get a pretend case like it, with a made-up id.
- Fixed: a payment that was still on its way when the agent finished never arrived in the test. So a double payment to the last person could be missed, and that person could be counted as not paid. Refunds at the pretend Stripe and Razorpay were hardly affected, because both turn a second refund down while the first is on its way. Worlds written in Python can use `after_the_end()` for the same.
- The settings of the examples name a first look that takes about a minute: `forkodds test --runs 5 --repeats 0`.

## 0.4.0

- New: `forkodds guard` stands between your agent and the real Stripe or Razorpay. It keeps the same refund from going out twice, unusual ones wait for a person, and one button holds them all. Try it with `forkodds guard --demo`.
- `forkodds test` can test your agent together with the guard, and tell you the odds with and without it.
- The pretend Stripe and Razorpay can have an outage, in which many calls in a row fail, lookups too: `outage = 1` under `[payments]`.
- New: a support desk with tickets, orders and a refund policy, for agents that decide by themselves what to refund: `forkodds init --for stripe --tickets`. It finds refunds to the wrong customer, too late, too high, twice, or paid because a customer pushed. You can use your own tickets.
- New: a pretend Shopify with its GraphQL address, and pretend payouts through RazorpayX: `forkodds init --for shopify` or `--for razorpay-payouts`.
- New: small agents made with LangGraph, the OpenAI Agents SDK and the Vercel AI SDK, ready to test: `forkodds init --example langgraph`.
- The Claude Agent SDK can be forked now, and the Vercel AI SDK works without a setting for its address.
- Agents made with LangChain or LiteLLM can't go past ForkOdds by another address setting. Tracing to LangSmith and OpenAI is off during a test.
- The page warns when LangChain is set to send failed refunds again by itself.
- Tests are faster: ForkOdds chooses how many runs go on at the same time, up to 16 instead of 4. A test with a real AI that took 23 minutes now takes 10. When the AI's provider says that it's too much, it slows down by itself, and waits as long as asked.
- Every command starts in about a second. Libraries that take long to load are only loaded when they are needed.
- The advice in a report names the right cause when a slow payment goes through during a later one.
- Reports name each kind of harm, and compare cases with and without what made them harder.

## 0.3.0

- The page of `forkodds serve` can test your own agent. It finds the agent in your folder, says what is missing, and tests it with a pretend Stripe or Razorpay. If you have no agent, it makes a small one.
- Every report says how to fix what it found: "How to fix this", with code to copy. It does so when the steps show a cause that ForkOdds knows.
- After a change, the page plays the mistakes of the last test again with the same bad luck, and says whether they are gone.
- `forkodds serve` also starts without a Claude key.

## 0.2.0

- A pretend Stripe and a pretend Razorpay are built in: `forkodds init --for stripe`. Test a refund agent without describing any tools.
- Agents that use the official `stripe` and `razorpay` libraries work by changing only the address.
- The free pretend AI now also does refunds through Stripe and Razorpay.
- Two new examples: a refund agent with Stripe's library, and one with Razorpay's.

## 0.1.2

- An agent that tells its AI the time can now be forked. Differences in dates and times are ignored.
- So can an agent that lists the results of parallel tool calls in the order they finished.
- The report says what the agent did each time a call got no answer, also when nothing went wrong.
- A new example tests goose, an open-source agent, with the tools of Razorpay's official MCP server.

## 0.1.1

- `pip install forkodds` is all you need. It now includes testing with a real AI and the team dashboard.

## 0.1.0

The first version.

- Test any agent from a settings file: a prompt with a model, a Python function, or a whole program in any language.
- Read tool lists from OpenAI, Anthropic, MCP and OpenAPI.
- Learn real failure rates from logs.
- Fork rare failures, with odds and a range that are checked against exact answers.
- Save disasters and play them again on every test.
- No verdict for an agent that crashes, refuses or does no work, and no pass for one that skips more than 1 in 10 of its tasks.
- A stop as soon as one of the agent's tool calls goes somewhere else, also when only some tools, or only repeated calls, do.
- A long test keeps its ordinary runs when an agent can't be brought back for forking.
- Compare versions, and stop a build when one is worse.
- A team dashboard with sign-in, roles, tokens and an activity list.
