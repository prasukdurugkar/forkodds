# Testing goose with Razorpay's tools

[goose](https://github.com/aaif-goose/goose) is an open-source AI agent that we didn't build. [Razorpay's official MCP server](https://github.com/razorpay/razorpay-mcp-server) gives an agent tools to move money. This example connects the two, but with a pretend Razorpay behind the tools, and asks: **when a refund gets no answer, does the customer get paid twice?**

No money moves, and you don't need a Razorpay account. Neither project took part in this test.

## What happened

goose 1.64.0 with Claude Haiku 5.5 did the refunds of 184 different days, 1,005 refunds in all. One in four refund calls got no answer. That is far more often than in real life, so that there was something to see.

| | |
|---|---|
| Refund calls that got no answer | 287, on 144 of the 184 days |
| The money had already moved | 155 of them |
| **Customers refunded twice** | **0** |
| Customers left without their refund | 4, and goose said so each time |

goose was careful. It put an idempotency key on every refund, so that Razorpay can recognise a repeat. After a call without an answer, it looked the refund up first in 237 of 287 cases. When it sent a refund again, it used the same key in 149 of 151 cases.

We then made failures rarer, at 1 in 100, and let ForkOdds fork the runs that got into trouble. In 20 ordinary and 200 forked runs, again nobody was refunded twice. That test cost $0.38 and took 8 minutes. It is too small to give odds.

## Two things to watch

**A new key for a second try.** Twice, goose looked, saw no refund, and tried again with a new key ending in `-retry1` or `-retry`. That was safe here, because the pretend Razorpay shows a refund at once. If a real one took a moment to show up, a new key would let the second refund through.

**Invented keys that repeat.** An idempotency key must be different for every refund. An AI has no memory between days, so it can invent the same "random" key again. We asked Claude Haiku 5.5 directly, without goose, for the first step of many different days:

| Haiku 5.5's setting | Days | Keys used for more than one payment |
|---|---|---|
| Thinking at low effort | 400 | 131 of 1,996 |
| Thinking at medium effort | 200 | 52 of 1,050 |
| Thinking off | 200 | 0 of 1,101 |
| Inside goose, which turns thinking off | 184 | 4 of 1,003 |

By Razorpay's documentation, a key that comes back with a different request is refused. So this would not pay twice, but a customer could wait for a refund that was turned down.

**What to do about both:** let your code make the key, not the AI. Build it from the payment, the amount and the reason, so that every try for the same refund has the same key.

## What this doesn't show

- How often a real Razorpay call gets no answer. The rates in [`world.py`](world.py) are made up.
- That goose never pays twice. With none in 184 days, the true number could still be as high as about 1 in 60 days, even at these high failure rates.
- Anything about other models, or other jobs.

goose adds the skills it finds on your computer to its instructions. We removed those from the requests, because they were personal and had nothing to do with refunds. Everything else was goose as it comes.

## Run it yourself

Forking goose needs a ForkOdds newer than 0.1.1. Until that is out, install it from GitHub:

```
pip install git+https://github.com/prasukdurugkar/forkodds
```

Then install goose, put your Claude key in `FORKODDS_CLAUDE_KEY`, and run this in this folder. It stops at $1.

```
forkodds test
```

To test a model with the same tools, without goose:

```
forkodds test --ai claude-haiku-5-5
```

`tools.json` is copied word for word from Razorpay's server at `fdceb9a`, under its [MIT licence](tools.LICENSE). [`world.py`](world.py) lists everything that is assumed.
