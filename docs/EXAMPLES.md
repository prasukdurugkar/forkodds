# Examples

The folder [`examples`](../examples) has seven agents that are ready to test, and one pretend system written in Python. Every agent is small, and written the way teams usually write one. Copy the one that is closest to yours.

| Example | Made with | What it does | Tried with a real AI |
|---|---|---|---|
| [`razorpay_agent`](#razorpay_agent) | Python, Claude | Refunds through Razorpay | Yes: Haiku 5.5, Sonnet 5.6, Opus 5.6 |
| [`stripe_agent`](#stripe_agent) | Python, Claude | Refunds through Stripe | Yes: Haiku 5.5 |
| [`langgraph_agent`](#langgraph_agent) | LangChain and LangGraph | Refunds through Stripe | Yes: Haiku 5.5 |
| [`openai_agents`](#openai_agents) | OpenAI Agents SDK | Refunds through Stripe | Yes: Haiku 5.5, not an OpenAI model |
| [`vercel_ai`](#vercel_ai) | Vercel AI SDK, Node.js | Refunds through Stripe | Yes: Haiku 5.5 |
| [`razorpay`](#razorpay) | goose, an agent that somebody else built | Refunds with Razorpay's MCP tools | Yes: Haiku 5.5 |
| [`claude_agent`](#claude_agent) | Python, Claude | Refunds through a shop's own backend | Yes: Haiku 5.5 |
| [`bookings.py`](#bookingspy) | A world in Python, no agent | Moves a hotel booking | No |

**Which one first?** Start with `razorpay_agent`. It has a real mistake in it, and a fix that takes one line.

## Get one

Five of them come with the package. This makes a new folder with the agent and its settings:

```powershell
forkodds init --example razorpay
cd forkodds-example-razorpay
```

The names are `stripe`, `razorpay`, `langgraph`, `openai-agents` and `vercel-ai`. For the other three, get the repository:

```powershell
git clone https://github.com/prasukdurugkar/forkodds
```

## Run one

The first six work the same way. In the example's folder:

| Step | Command | Cost |
|---|---|---|
| 1. Look at the job with a pretend AI | `forkodds test --ai pretend` | Free |
| 2. Install what the agent uses | See each example below | |
| 3. Try the real agent, 5 runs | `forkodds test --runs 5 --repeats 0` | A little |
| 4. See it on a bad day | `forkodds test --stress --runs 20 --repeats 0` | A little |
| 5. Measure the odds | `forkodds test` | At most about $1 |

- **Step 1 doesn't use the agent.** The pretend AI does the same job in its place, so nothing has to be installed. It shows you what a report looks like.
- **From step 3 on you need a key**: `FORKODDS_CLAUDE_KEY`, and for `openai_agents` `FORKODDS_SERVER_KEY`. [How to set it](../README.md#your-claude-key)
- **No money moves.** The payment keys in the settings are made up, and the company is a pretend one on your computer.

The six run 50 ordinary runs, then 5 estimates with 30 forks in each stage, and stop at $1.

## razorpay_agent

A refund agent with Claude and Razorpay's own Python library. It has two tools: `refund` and `show_refunds`. [Its code](../examples/razorpay_agent/agent.py) has about 80 lines.

```powershell
pip install anthropic razorpay
forkodds test
```

**What to look at**

- In `agent.py`, the line with `shop.payment.refund(...)`. It sends no key. That is the mistake.
- In the report of a stress test, a run in which the agent looks for the refund, sees none, and sends it again.
- In `forkodds.toml`, `RAZORPAY_API_BASE = "{api_url}"`. That one line leads the agent to the pretend Razorpay.

**What we saw.** At 1 in 100 calls without an answer, 50 ordinary runs showed nothing. Forking found about 1 double refund in 330 days, with a wide range of 1 in 5,000 to 1 in 14. Under stress, each of the three models refunded somebody twice. [All numbers](PAYMENTS.md#what-real-claude-did)

**Try the fix** from [How to make an agent safe](FIXES.md#razorpay-python), and test again.

## stripe_agent

The same agent with Stripe's own Python library.

```powershell
pip install anthropic stripe
forkodds test
```

**What to look at**

- The code sends no key here either, and still nobody was refunded twice in 50 ordinary and 420 forked runs. Stripe's library sends a failed call again by itself, with the same key.
- That isn't a full answer. If the library gives up, the agent's next try gets a new key. [How to add your own](FIXES.md#stripe-python)

Compare it with `razorpay_agent`. The agents are the same, and the library makes the difference.

## langgraph_agent

A refund agent with LangChain's `create_agent`, which runs on LangGraph, and Stripe.

```powershell
pip install langchain langchain-anthropic stripe
forkodds test
```

**What to look at**

- Both tools catch errors and return them as text. In LangChain, an error in a tool ends the whole run.
- There is no `ToolRetryMiddleware()`. It would send a refund again by itself. [Why that is dangerous](FIXES.md#a-framework-that-sends-it-again-by-itself)

## openai_agents

A refund agent with the OpenAI Agents SDK and Stripe. It needs an OpenAI key in `FORKODDS_SERVER_KEY`.

```powershell
pip install openai-agents stripe
forkodds test
```

**What to look at**

- `max_turns=50` in the last line. The SDK stops after 10 turns otherwise, which would count as a crash.
- In `forkodds.toml`, the prices are written out, because ForkOdds only knows those of Claude: `prices = { read = 0.2, write = 1.2, cached = 0.02 }`. Check them on OpenAI's price page. They are from 23 December 2026.
- `MODEL` in the same file chooses the model.

We tried it with Claude Haiku 5.5, through Anthropic's address for OpenAI libraries. With OpenAI's own Responses API, only a pretend AI was used. [What we tried](AGENTS.md#popular-agent-tools)

## vercel_ai

A refund agent in JavaScript, with the Vercel AI SDK and Stripe's library for Node.js.

```powershell
npm install
forkodds test
```

**What to look at**

- `stopWhen: stepCountIs(50)`. Without it, the SDK stops after one step.
- Stripe's Node library takes a host and a port, and no full address. So `forkodds.toml` sets `STRIPE_HOST` and `STRIPE_PORT`, and puts `{api_token}` into the made-up key. That tells ForkOdds which run a call belongs to.

## razorpay

[goose](https://github.com/aaif-goose/goose) is an open-source agent that we didn't build. This example gives it the refund tools of Razorpay's official MCP server, with a pretend Razorpay behind them. It has [a guide of its own](../examples/razorpay/README.md).

Install goose first. Then, in `examples/razorpay`:

```powershell
forkodds test
```

To test a model with the same tools, without goose:

```powershell
forkodds test --ai claude-haiku-5-5
```

**What to look at**

- `start` in `forkodds.toml` shows how to start somebody else's program, with `{mcp_url}` and `{task}` filled in.
- `recipe.yaml` connects goose to the tools over MCP.

**What we saw.** In 184 days with 1,005 refunds, one in four without an answer, nobody was refunded twice. Four customers were left without a refund, and goose said so each time. [What this doesn't show](../examples/razorpay/README.md#what-this-doesnt-show)

## claude_agent

A refund agent for a grocery shop that calls the shop's own backend, and not a payment company. Use this one if your agent has tools of its own.

```powershell
cd examples/claude_agent
pip install anthropic httpx
forkodds test
```

`--ai pretend` doesn't work here, because the pretend AI only knows the ready-made jobs. This example runs 100 ordinary runs, then 8 estimates with 60 forks in each stage, and stops at $2.

**What to look at**

- `shop.openapi.json` describes the backend. ForkOdds reads it and answers on the same addresses.
- `forkodds.toml` says what each tool does: one looks up, one acts, one checks, one closes. It also says how often each fails, and which refund is right for each case. One of the four cases deserves no refund.
- `SHOP_URL` has no usual value in the code. A forgotten setting then stops the agent, and can't lead a test to the real shop. Copy that idea.

**What we saw.** Nobody lost ₹1,000 in 200 ordinary runs. The forks gave about 1 in 2.6 million, with a range of 1 in 21 million to 1 in 320,000. Take that as a rough size. [The whole table](../README.md#a-whole-claude-agent-unchanged)

## bookings.py

A pretend hotel in 32 lines of Python. It isn't an agent. It shows how to describe a system when a settings file isn't enough.

```powershell
forkodds test examples/bookings.py
```

This tests Claude Haiku 5.5 on it, and needs `FORKODDS_CLAUDE_KEY`. `--ai pretend` doesn't work here.

**What to look at**

- Two methods marked `@tool` are what the AI can do: `book_saturday` and `cancel_friday`.
- `self.chance(0.1)` decides whether the booking system answers. All luck has to go through ForkOdds, or runs can't be copied.
- `loss()` says how much harm was done. The disaster is a guest who loses the room before a new one is booked.
- `instructions` still holds a placeholder. Put your own prompt there.

Make your own with `forkodds new my_world.py`. That file also has a small free AI at the end. [All parts of a world](SETTINGS.md#a-world-in-python)

## After you copied one

1. Put your own cases under `[[cases]]`, with made-up ids.
2. Set `no_answer` to what your logs say. [Real failure rates](SETTINGS.md#real-failure-rates)
3. Replace the agent with yours. [How to connect it](AGENTS.md)
4. Save what goes wrong, and test every change. [Stopping risky changes](CI.md)
