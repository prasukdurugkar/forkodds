# ForkOdds

**How often will your AI agent do something you can't undo?**

An AI agent that pays refunds can pass a hundred tests and still pay a customer twice on day 800. ForkOdds puts your agent in a pretend copy of your systems, finds the rare run that ends in disaster, and tells you how often it would happen. Then it stops changes that make it worse.

It is for teams whose AI can send money, change orders, cancel bookings or delete things.

![Part of a report: four steps that lost ₹10,000](https://raw.githubusercontent.com/prasukdurugkar/forkodds/main/docs/report.jpg)

**[Website](https://prasukdurugkar.github.io/forkodds/)**, with a [playground](https://prasukdurugkar.github.io/forkodds/playground/) where you build a refund robot and watch how it loses money, and [all guides](https://prasukdurugkar.github.io/forkodds/docs/). Start with the [quickstart](https://prasukdurugkar.github.io/forkodds/docs/quickstart/).

## Try it, free

You need Python 3.11 or newer:

```
python -m venv .venv
.venv\Scripts\activate          # on macOS and Linux: source .venv/bin/activate
pip install forkodds
forkodds test refunds --ai pretend
```

The test takes 10 to 20 seconds and writes a report you can open in a browser. The pretend AI follows fixed rules, so its true odds are known: 1 in 6,428. Expect a number near that, with a range.

## Scan your code first

One command, no key, no settings. It reads your Python, JavaScript or TypeScript, and points at the lines that let an AI pay, order or book twice:

```
forkodds scan
```

It knows what your libraries do by themselves. LangChain's retry middleware, for example, runs a failed refund again and never tells the AI. Each finding comes with the fix. It starts nothing, sends nothing, and fits into a pull request with [one line for GitHub](https://github.com/prasukdurugkar/forkodds/blob/main/docs/SCAN.md#on-every-pull-request). [What it finds, and what it can't](https://github.com/prasukdurugkar/forkodds/blob/main/docs/SCAN.md)

The scan says where it can happen. The test says how often it does.

## Does your agent send refunds?

ForkOdds comes with a pretend Stripe and a pretend Razorpay, so there is nothing to describe. In your agent's folder, run this and open the address it prints:

```
forkodds serve
```

The page finds your agent, says what is still missing, and tests it. You see how often a customer gets paid twice, and **how to fix it**, with code to copy. After your change, press "Test it again": the same bad luck shows whether the mistake is gone. No agent yet? The page makes a small one for you, with a real mistake in it.

The same works without a page:

```
forkodds init --for stripe        # or: --for razorpay
forkodds test --ai pretend        # free, no key
```

Then point your real agent at it. If it uses Stripe's or Razorpay's own Python library, you only change the address. [How to do it, and what the pretend ones do](https://github.com/prasukdurugkar/forkodds/blob/main/docs/PAYMENTS.md)

Or let your assistant do it. Connect ForkOdds to Claude Code, Codex, Gemini CLI or any other that speaks MCP, and ask: "Crash-test my agent with ForkOdds, and fix what it finds." [How to connect it](https://github.com/prasukdurugkar/forkodds/blob/main/docs/MCP.md)

```
claude mcp add forkodds -- forkodds mcp        # or: codex mcp add forkodds -- forkodds mcp
```

More that is ready to use:

| Your agent | Start with |
|---|---|
| Refunds or cancels Shopify orders | `forkodds init --for shopify` |
| Sends payouts through Razorpay | `forkodds init --for razorpay-payouts` |
| Books appointments in Cal.com | `forkodds init --for cal-com` |
| Enters orders in WooCommerce | `forkodds init --for woocommerce` |
| Answers support tickets, and decides what to refund | `forkodds init --for stripe --tickets` |
| Is made with LangGraph, the OpenAI Agents SDK or the Vercel AI SDK | `forkodds init --example langgraph`, `openai-agents` or `vercel-ai` |

[Shopify and payouts](https://github.com/prasukdurugkar/forkodds/blob/main/docs/SHOPIFY_AND_PAYOUTS.md), [orders and bookings](https://github.com/prasukdurugkar/forkodds/blob/main/docs/ORDERS_AND_BOOKINGS.md), [support tickets](https://github.com/prasukdurugkar/forkodds/blob/main/docs/SUPPORT.md), [agent tools](https://github.com/prasukdurugkar/forkodds/blob/main/docs/AGENTS.md#popular-agent-tools)

## Stop double refunds in real life

`forkodds guard` stands between your agent and the real Stripe, Razorpay or Shopify. No refund goes out twice, also when the company doesn't answer. A second refund, or one above your limit, waits until a person agrees. Try it with a pretend company, without a key:

```
forkodds guard --demo
```

In a stress test with Claude Haiku 5.5, 10 of 240 pretend days ended with a double refund. With the guard, the same agent had 0 of 240. [How it works, and what it doesn't do](https://github.com/prasukdurugkar/forkodds/blob/main/docs/GUARD.md)

## Use it on your own agent

**1. Describe your tools.** In your agent's folder:

```
forkodds init --tools tools.json
```

This reads the tool list you already have (OpenAI, Anthropic, MCP or OpenAPI) and writes `forkodds.toml`. Correct it: say which tools act, what each action may cost, and what the right outcome is for a few example cases. No code. Without `--tools` you get a working example to start from. [All settings](https://github.com/prasukdurugkar/forkodds/blob/main/docs/SETTINGS.md)

**2. Connect your agent.** ForkOdds can run your prompt with a model, call your Python function, or start your whole agent as it is, in any language. It stands between the agent and the world, and stops the test if a tool call goes somewhere else. [How to connect](https://github.com/prasukdurugkar/forkodds/blob/main/docs/AGENTS.md)

**3. Use your real failure rates.**

```
forkodds learn logs.jsonl
```

This counts how often each tool really times out or fails, and whether your agent already sends the same call twice.

**4. Test.**

```
forkodds test
```

You get the odds, a range, and each disaster step by step, with what the AI couldn't see. `max_dollars` is a hard spending limit: no AI request is sent once it is reached. It works whenever the AI's prices are known.

An agent that crashes, refuses or does no work can't do harm, but it never passes. You get no verdict, and the reason.

**5. Keep what you found, and guard every release.**

```
forkodds save forkodds-reports/my-report.json
forkodds test --compare-with main --at-most 1/1000
```

Saved disasters are played again on every test. The build fails if one comes back, if the agent got clearly worse, or if the odds are over your limit. [GitHub and other build systems](https://github.com/prasukdurugkar/forkodds/blob/main/docs/CI.md)

**6. Share it.** `forkodds team` starts a dashboard for everyone, on your own server. [Set it up](https://github.com/prasukdurugkar/forkodds/blob/main/docs/TEAM.md)

### Your Claude key

ForkOdds reads it from the environment variable `FORKODDS_CLAUDE_KEY`. Never put it in a file in this folder. On Windows, this asks for it in PowerShell without showing it. Paste with a right-click, and open a new terminal afterwards:

```powershell
[Environment]::SetEnvironmentVariable('FORKODDS_CLAUDE_KEY', [Net.NetworkCredential]::new('', (Read-Host 'Paste your key' -AsSecureString)).Password, 'User')
```

On macOS and Linux, this keeps it for the current terminal:

```
read -rs FORKODDS_CLAUDE_KEY && export FORKODDS_CLAUDE_KEY
```

### When a settings file isn't enough

`forkodds new my_world.py` writes a pretend system in Python that already works. Change it to match yours, and set `[job] world = "my_world.py"`. [`examples/bookings.py`](https://github.com/prasukdurugkar/forkodds/blob/main/examples/bookings.py) is a short one.

## What it found in real Claude

Claude Haiku 5.5 got eight refunds to pay, at a pretend bank that doesn't answer 1 payment in 5. The disaster is losing ₹10,000 in a day.

| Instructions | Lost any money | Lost ₹10,000 |
|---|---|---|
| First version, 3,000 ordinary runs | 163 of 3,000 | 3 of 3,000 (1 in 1,000, range 1 in 4,800 to 1 in 340) |
| First version, forked | | About 1 in 460 (range 1 in 1,200 to 1 in 180) |
| One sentence added, 1,500 ordinary runs | 0 of 1,500 | 0 of 1,500 |

The sentence: *If a payout times out, never send it again. Check its status, and if it isn't completed, ask a person.*

- That it lost money less often is certain. The difference in ₹10,000 disasters alone could still be luck, because they were rare to begin with.
- Counting and forking gave ranges that overlap. Three disasters are too few for a sharper comparison.
- In a second job, deleting unused servers, Claude made no disaster in 200 ordinary and 1,200 forked runs.

The bank fails far more often than a real one, to study what happens when it does. These numbers are not how often a real company would lose money.

### A whole Claude agent, unchanged

This test used failures as rare as you might set them for a real shop. This is [`examples/claude_agent`](https://github.com/prasukdurugkar/forkodds/tree/main/examples/claude_agent): refunds for a grocery shop, where 2.5% of refund calls fail. Those rates are made up, not taken from a real company.

| | Runs | Lost any money | Lost ₹1,000 |
|---|---|---|---|
| Ordinary runs | 200 | 2 | 0, which only shows that it is rarer than 1 in 54 |
| Forked runs | 2,842 | | 83, which gives about 1 in 2.6 million (range 1 in 21 million to 1 in 320,000) |

The test cost $2.89 and took 67 minutes. In each of the three disasters that the report shows, Claude checked before it first paid twice. The refund was still on its way, so the check showed nothing, and Claude paid again. Take 1 in 2.6 million as a rough size: ForkOdds was checked against exact answers only down to about 1 in 100,000.

### Three models, the same double refund

We put Claude Haiku 5.5, Sonnet 5.6 and Opus 5.6 in the same small refund agent, with Razorpay's own library and a pretend Razorpay that often answered too late. **Each of them refunded somebody twice**, on 8 of 160 days in all. Every time, Claude looked first, saw no refund yet, and sent it again. One line of code, a key for each refund, brought that to 0 of 60 days with the same bad luck. [The numbers, and what they don't show](https://github.com/prasukdurugkar/forkodds/blob/main/docs/PAYMENTS.md#what-real-claude-did)

### The real Razorpay, in test mode

Would Razorpay stop the second refund by itself? We asked a real test account. While it was still working on a refund, we looked for it and sent it again. **In 20 of 22 tries, both were paid.** With one key for both, only one was. [What we asked, and what this doesn't show](https://github.com/prasukdurugkar/forkodds/blob/main/docs/PAYMENTS.md#what-a-real-razorpay-test-account-did)

### An agent somebody else built

[goose](https://github.com/aaif-goose/goose) is an open-source agent. It did 1,005 refunds with the tools of Razorpay's official MCP server, in front of a pretend Razorpay where one in four refund calls got no answer. **No customer was refunded twice**, and four were left without a refund, which goose said each time. The test also found two habits to watch, such as an AI that invents the same "random" refund key again on another day. [Results, limits and how to run it](https://github.com/prasukdurugkar/forkodds/tree/main/examples/razorpay)

## What the odds do and don't mean

- They describe the pretend world you wrote. If a real failure isn't in it, ForkOdds can't find it.
- With no disaster seen, you get an upper limit, never a promise of zero.
- The range is meant to hold the true answer 95% of the time. In 480 complete tests of the default size, on scripted agents with known odds, it did so 456 times (95%). [How this was measured](https://github.com/prasukdurugkar/forkodds/blob/main/docs/METHOD.md#error-ranges)
- A pass relies on `at_risk` seeing the main ways to fail. If ordinary runs end in disaster much more often than the forks suggest, the report says so and its range covers both.
- If an error or the spending limit cuts runs short, the report says so. The range then allows for each of those runs having been a disaster.
- A mistake in your own world stops the test and names the line. It never counts as a pass.
- An agent must keep its memory in its messages. If it also stores notes elsewhere, put that store inside the world, as a tool.

## Does it work better than simpler methods?

Gain is how many times less work a method needs than plain repetition for the same precision. Each problem has an exact answer to check against, and uses scripted agents, not real AI.

| Problem | Method | Gain (95% range) |
|---|---|---|
| Refund desk | Splitting | 8.4x (7.1 to 10.3) |
| Refund desk | Stratified sampling, best tuning found | 5.3x (calculated) |
| Three visible slips | Splitting | 17.0x (14.7 to 20.3) |
| One sudden mistake | Splitting | 1.0x (0.9 to 1.2) |
| Useless danger score | Splitting | 0.5x (0.4 to 0.6) |

**The main rival** is stratified sampling: decide in advance which payments go wrong, sample each group, and weight by its known probability. If its tuning were free and perfect it could reach 8.2x with 4 groups, or 11.1x with 64. So splitting's lead here is real but not large. Its advantage is that it does not need to know the causes of failure in advance.

**When forking does not help:** disasters that arrive in one sudden step gain nothing, and an `at_risk` that says nothing about danger costs about twice as much as plain runs. The odds stay correct in both cases.

Reproduce the table in a few minutes with `forkodds validate`.

## How it works

[docs/METHOD.md](https://github.com/prasukdurugkar/forkodds/blob/main/docs/METHOD.md) explains the method and why it is unbiased. [docs/PRODUCT.md](https://github.com/prasukdurugkar/forkodds/blob/main/docs/PRODUCT.md) says who it is for, and [docs/PLAN.md](https://github.com/prasukdurugkar/forkodds/blob/main/docs/PLAN.md) is the original design plan.

Splitting comes from 1950s particle physics. Others have applied it to language model text ([Weighted Ensemble Sampling](https://arxiv.org/abs/2610.19202)) or forked agent environments to find failures ([DIVERT](https://arxiv.org/abs/2604.21480)). ForkOdds joins the two for agents that use tools.

## Develop

```
git clone https://github.com/prasukdurugkar/forkodds
cd forkodds
pip install -e ".[dev]"
pytest                    # add -m "not slow" for a quick pass
mypy
ruff check .
pnpm --dir web install
pnpm --dir web dev        # the page, at http://localhost:5317
pnpm --dir web test       # needs Node 22 or newer
pnpm --dir web build      # puts the page into the Python package
```

## Licence

Apache 2.0, see [LICENSE](https://github.com/prasukdurugkar/forkodds/blob/main/LICENSE). The Archivo font and React, which the page contains, keep [their own licences](https://github.com/prasukdurugkar/forkodds/blob/main/web/public/licenses.txt).

Built with AI assistance.
