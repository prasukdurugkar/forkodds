# What it costs, and how long it takes

ForkOdds is free. What you pay for is the AI that your agent uses during a test. A test of one small agent with Claude Haiku 5.5 cost us between $0.38 and $2.89, and took between 8 and 67 minutes. Tests with the pretend AI cost nothing.

Every number on this page was measured by us, and the last column says where it comes from. Prices of AI models change, so check yours before a large test.

## Free tests

| Test | Time | From |
|---|---|---|
| `forkodds test refunds --ai pretend` | 10 to 20 seconds | [README](../README.md#try-it-free) |
| `forkodds validate`, which checks the method | A few minutes | [README](../README.md#does-it-work-better-than-simpler-methods) |

Use these to learn how it works, and to check your settings. The pretend AI follows fixed rules. It says nothing about your agent.

## Whole tests with a real AI

Each of these is one agent with Claude Haiku 5.5, with ordinary and forked runs.

| What was tested | Runs | Cost | Time | From |
|---|---|---|---|---|
| Refund agent with Razorpay's library | 50 ordinary, 300 forked | $0.43 | 23 minutes | [Payments](PAYMENTS.md#what-real-claude-did) |
| The same with version 0.4.0, which plays more runs at a time | | $0.44 | 10 minutes | [Payments](PAYMENTS.md#what-real-claude-did) |
| Refund agent with Stripe's library | 50 ordinary, 420 forked | $0.50 | 33 minutes | [Payments](PAYMENTS.md#what-real-claude-did) |
| goose with Razorpay's MCP tools | 20 ordinary, 200 forked | $0.38 | 8 minutes | [Example](../examples/razorpay/README.md#what-happened) |
| Grocery refunds with your own tools | 200 ordinary, 2,842 forked | $2.89 | 67 minutes | [README](../README.md#a-whole-claude-agent-unchanged) |

Since version 0.4.0, ForkOdds plays up to 16 runs at the same time instead of 4. That is why the second row is quicker than the first.

## Stress tests with a real AI

In a stress test, 1 in 4 of the calls that change something gets no answer. It has ordinary runs only, and shows how your agent copes.

| What was tested | Days | Cost | From |
|---|---|---|---|
| Three Claude models, and one again with the fix | 220 in all | $3.34 | [Payments](PAYMENTS.md#what-real-claude-did) |
| Refunds with and without the guard | 480 in all | $0.52 | [Guard](GUARD.md#test-it-together-with-your-agent) |
| Support desk | 60 | $0.41 | [Support](SUPPORT.md#what-real-claude-did) |
| Shopify refunds and Razorpay payouts | 120 in all | $0.26 | [Shopify and payouts](SHOPIFY_AND_PAYOUTS.md#what-real-claude-did) |
| WooCommerce orders and Cal.com bookings | 120 in all | $0.20 | [Orders and bookings](ORDERS_AND_BOOKINGS.md#what-real-claude-did) |

The first row costs the most, because it used Sonnet 5.6 and Opus 5.6 too. All the others used Haiku 5.5.

**With an AI assistant.** Claude Code set up a test, found a double refund, fixed it and tested again in 3 minutes and 23 seconds. The tests cost about $0.08, and Claude Code's own work about $0.04. This was one try. [What we tried](MCP.md#what-we-tried)

## What drives the cost

A test costs about as much as one run of your agent, times the number of runs.

- **The model.** This matters most. See the prices below.
- **How long a run is.** An agent sends the whole conversation with each request. So twice as many cases in one run cost more than twice as much, unless the AI's cache helps.
- **How many runs you ask for.** By default 100 ordinary runs, and 10 estimates with 100 forks in each stage. The examples use 50, 5 and 30.
- **How often it gets into trouble.** An agent that never comes near a disaster leaves nothing to fork, so its test ends after the ordinary runs.
- **Saved failures.** Each is played 10 times in every test.

These are the prices that ForkOdds uses for Claude, in dollars for a million tokens. They stand in the code, in `models/claude.py`:

| Model | Read | Write | Read from the cache |
|---|---|---|---|
| Claude Haiku 5.5 | 0.10 | 0.50 | 0.01 |
| Claude Sonnet 5.6 | 2 | 10 | 0.10 |
| Claude Opus 5.6 | 4 | 20 | 0.20 |

For Haiku, all three are 5 times higher when a request is longer than 100,000 tokens.

**Bringing back a copy costs nothing.** To fork a program, ForkOdds starts it again and gives it the recorded answers. Only what comes after that is new, and paid for.

## What drives the time

Most of the time goes into waiting for the AI. How long that takes depends on how many runs go on at once:

| Your agent | Runs at the same time |
|---|---|
| A prompt that ForkOdds runs with Claude | 16 |
| Your own program, with an AI on the internet | 4 to 12, depending on your computer |
| Anything with an AI or an agent on your own server | 4 |

Your own program is started once for every run and every fork. If it takes long to start, that adds up. If the AI's provider says that it is too much, ForkOdds slows down by itself, and then slowly gets faster again.

## Set a limit

The limit is $1 for a test, unless you change it. No AI request is sent once it is reached.

```toml
[agent]
start = "python agent.py"
prices = "claude-haiku-5-5"   # so that ForkOdds can count dollars

[test]
max_dollars = 2
```

Or for one test:

```powershell
forkodds test --max-dollars 0.50
```

| Your agent's AI | Which limit works |
|---|---|
| A Claude model that ForkOdds knows | `max_dollars`. Your own program also needs `prices` |
| Another model, and you know its price | `prices = { read = 0.2, write = 1.2, cached = 0.02 }` and `max_dollars` |
| Another model, price unknown | `max_tokens` |
| A Python function that gives the next message | None. Set a limit at your AI provider |

> [!WARNING]
> If ForkOdds doesn't know the prices and you set no `max_tokens`, there is no limit. ForkOdds warns you at the start, and again in the report.

- **Requests that are already on their way still finish.** With several runs at once, a test can end a little above the limit.
- **A limit that is too low costs you accuracy.** ForkOdds then uses fewer forks, or only the ordinary runs, and says so in the report.
- **On the page of `forkodds serve`**, all tests of your own agent share one limit until you stop the page: `forkodds serve --max-dollars 2`.
- **With an AI assistant**, all tests of one session together stop at $5: `forkodds mcp --max-dollars 2`.
- Set a spending limit at your AI provider too. It also covers mistakes that ForkOdds can't see.

## Make a test cheaper or quicker

Start small. Most mistakes show in the first cheap test.

| What you want | What to run |
|---|---|
| Does the connection work at all? | `forkodds test --runs 1 --repeats 0` |
| How does it cope on a bad day? | `forkodds test --stress --runs 20 --repeats 0` |
| Does the fix work? | `forkodds save`, then the same again |
| Did this change make it worse? | `forkodds test --runs 60 --repeats 0 --compare-with before.json`, with an earlier report |
| What are the odds? | `forkodds test` |

`--repeats 0` leaves the forking out. You then count what happens in ordinary runs, which is right but wide.

- **Use a cheap model first.** It finds most mistakes in your code and your settings. Then run the model that you ship.
- **Test fewer cases in a run.** Take five typical ones instead of twenty. The odds are then for that shorter day.
- **Fork less:** `--forks 30 --repeats 5`, as in the examples. The range gets wider.
- **Quicker, for the same money:** `--workers 12`, if your computer and your AI account can take it. Fewer workers if your computer gets too busy.
- **Don't ask for a proof on every change.** Leave `at_most` for the night, as described in [CI](CI.md#what-to-run-when).

## How many clean runs a proof needs

An agent that never fails leaves nothing to fork. Then only ordinary runs can show that it is safe, and you need many. These are the numbers from [CI](CI.md#what-to-run-when), all without a single disaster:

| To show that it is rarer than | Clean runs you need |
|---|---|
| 1 in 100 | 368 |
| 1 in 1,000 | 3,688 |
| 1 in 10,000 | 36,887 |

As a rule of thumb, that is a little under 4 times the odds that you want to show.

**Do the sum before you start.** Our 60 days at the support desk cost $0.41, so one day cost a little under one cent. At that price, 368 days cost about $2.50, and 3,688 days about $25. Your agent has its own price: run 20 days, look at the cost in the report, and multiply.

While your agent still fails now and then, forking needs far fewer runs to find the odds. The grocery test above found about 1 in 2.6 million with 200 ordinary and 2,842 forked runs. Take that as a rough size, because the method was checked against exact answers only down to about 1 in 100,000.

**Is a proof worth it?** Often it is cheaper to remove the cause. A fixed key for each refund costs one line of code. [How to make an agent safe](FIXES.md)

## What the guard costs

[The guard](GUARD.md) is free too, and needs no AI. It costs time: a refund takes three requests instead of one. With a company that answers in 0.2 seconds, that was 0.6 seconds instead of 0.2. When the company is silent, your agent waits about 25 seconds. [All measured numbers](GUARD.md#what-it-costs-you)

## What the dashboard costs

[The team dashboard](TEAM.md) is free and never calls an AI. You need a small server if your team wants to reach it from other computers.
