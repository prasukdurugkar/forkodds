# Testing an agent that sends refunds

ForkOdds comes with a pretend Stripe and a pretend Razorpay. No money moves, and you need no account with either company.

```
forkodds init --for stripe        # or: --for razorpay
forkodds test --ai pretend        # free, no key
```

That already shows the problem. The pretend AI looks careful: when a refund gets no answer, it looks the refund up before it tries again. It still pays a customer twice in about 1 of 150 runs, although only 1 in 100 refund calls gets no answer. Now and then the first refund is only slow. The look shows nothing, and the second refund goes out too.

## What real Claude did

[`examples/razorpay_agent`](../examples/razorpay_agent) is a small, ordinary refund agent with Razorpay's own Python library. We gave it three Claude models. To see something in a few runs, 1 in 4 refund calls got no answer, and each of those refunds went through a little later. That is a stress test, not real life. All four rows had the same bad luck.

| | Days, of 8 refunds each | Refund calls without an answer | Days with a double refund |
|---|---|---|---|
| Claude Haiku 5.5 | 60 | 104 | 3 |
| Claude Sonnet 5.6 | 60 | 104 | 3 |
| Claude Opus 5.6 | 40 | 69 | 2 |
| Claude Haiku 5.5, and one more line of code | 60 | 104 | **0** |

**A better model didn't help.** In all 8 double refunds, Claude did what a careful person would do. It looked the refund up before trying again, saw nothing, and sent it again. One of them wrote: "The check shows no refund was recorded for that payment, so it's safe to retry." The first refund went through a moment later.

![Part of the report for Claude Opus 5.6: it looks up a refund, finds none, sends it again, and the customer is paid twice](opus-paid-twice.png)

**One line in the agent's code did.** It gives each refund a key, as shown in [How to make an agent safe](#how-to-make-an-agent-safe). Razorpay then recognises the second try.

These are few runs. They show that it happens with each of the three, not which model is best, and 0 of 60 doesn't mean never. The whole comparison cost $3.34.

**At a normal failure rate, ordinary testing saw nothing.** We ran the same example as it comes, with Haiku 5.5 and 1 in 100 refund calls without an answer. In 50 ordinary runs, nobody was refunded twice. ForkOdds then played 300 more with extra failures, many of them copied from moments when trouble had begun, and 7 ended in a double refund. Corrected for that extra bad luck, it is about 1 in 330 days. The range is wide, 1 in 5,000 to 1 in 14, because 7 is few. This took 23 minutes and $0.43.

**The library matters.** [`examples/stripe_agent`](../examples/stripe_agent) is the same agent with Stripe's library. In 50 ordinary and 420 forked runs, nobody was refunded twice. When a call gets no answer, Stripe's library sends it again by itself, with the same key, before the AI hears about it. Razorpay's Python library doesn't do that unless you turn it on, and it adds no key. This doesn't make Stripe's safe in every case: if the library gives up, the AI's next try gets a new key. That took 33 minutes and $0.50.

## Test your own agent

**The easy way: a page on your own computer.** In your agent's folder, run this and open the address it prints:

```
forkodds serve
```

Under "Test your own agent", it finds programs that use an AI and a payment company, reads their code, and says what is missing before a test. It doesn't start an agent whose code has a real payment key in it, or that can only reach the real Stripe or Razorpay. During a test, every payment setting it finds in the code or in `.env` gets a made-up value. It writes what it found to `forkodds.toml`, so `forkodds test` works from then on too. If that file is already there, the page uses it as it is.

The address ends with a secret, because the page can start a program on your computer. Don't share it. It changes each time.

**The same by hand:**

**It uses Stripe's or Razorpay's own library.** Change only the address. Nothing else in your agent changes.

| Library | Where the address goes |
|---|---|
| `stripe` for Python | `stripe.api_base` |
| `razorpay` for Python | `razorpay.Client(..., base_url=...)` |
| `stripe` for Node | `new Stripe(key, { host, port, protocol: "http" })`, see below |

Read it from the environment, and let ForkOdds fill it in:

```toml
[job]
world = "stripe"

[agent]
start = "python agent.py"
prices = "claude-haiku-5-5"       # so that max_dollars works

[agent.environment]
STRIPE_API_BASE = "{api_url}"     # the name your agent reads
STRIPE_API_KEY = "sk_test_pretend"  # made up, so that a mistake can't reach real money
```

Stripe's Node library takes a host and a port, but no address. ForkOdds then finds the run by the key:

```toml
[agent.environment]
STRIPE_HOST = "{api_host}"
STRIPE_PORT = "{api_port}"
STRIPE_API_KEY = "sk_test_{api_token}"
```

Complete ones: [`examples/stripe_agent`](../examples/stripe_agent) and [`examples/razorpay_agent`](../examples/razorpay_agent). Libraries in other languages should work if their address can be changed. Only the three above were tried. Razorpay's Node library has no setting for it.

**It uses tools over MCP.** Connect it to `{mcp_url}`. For Razorpay, the tools are those of its official MCP server, word for word. [`examples/razorpay`](../examples/razorpay) tests goose that way.

**You only have a prompt and a model.** Put the prompt in a file, name it as `instructions` under `[job]`, and run `forkodds test`.

## Use your own numbers

```toml
[payments]
currency = "EUR"                                    # INR, USD, EUR or GBP
no_answer = 0.004                                   # how often a refund call times out
after_no_answer = { done = 5, late = 1, lost = 4 }  # what had really happened, as shares
late_after = 3                                      # a late refund goes through within this many calls

[[cases]]
id = "pi_3Sqtvat9xIDfT5poBr9zSdWt"
paid = 184
refund = 24
reason = "two mugs missing"
```

`forkodds learn logs.jsonl` counts how often your calls really time out. Under `[job]` you can also set `task`, `instructions`, `disaster`, `name`, and `limit`: how many customers may be paid too much before it counts as a disaster.

## What the pretend companies do

| | Stripe | Razorpay |
|---|---|---|
| Refunds in parts, never more than was paid | Yes | Yes |
| Same key, same request | Refunds once | Refunds once |
| Same key, another request | Refused | Refused |
| Same key while the first is still running | Refused, status 409 | Refused, status 409 |
| Another refund while one is still running | Refused, status 429 | Refused |
| Same receipt twice | | Refused |
| Requests | Refunds, charges, PaymentIntents | Refunds, payments |

This follows [Stripe's](https://docs.stripe.com/api/refunds) and [Razorpay's](https://razorpay.com/docs/api/refunds/) public documentation, as read in December 2026. Neither company made or checked this.

Stripe's official MCP server has no tool of its own for refunds, and asks a person to confirm them. So the tool names for Stripe are ours.

## What is assumed

- **How often a call gets no answer, and what had really happened.** Nobody outside can know this. The usual numbers here are made up.
- **A slow refund can't be seen until it goes through.** This is where a careful agent gets fooled. If your payment company shows a refund the moment it arrives, set `late = 0`.
- Failures don't come in groups. In a real outage, several calls in a row fail, which is harder on an agent.
- Looking something up never fails.

## How to make an agent safe

Let your code make the key, not the AI, and make it from what is being refunded:

```python
key = f"refund-{order_id}-{amount}"
```

Every try for the same refund then has the same key, so the payment company can tell that it is the same one. An AI that makes up its own key may take a new one for the second try, or [the same one on another day](../examples/razorpay/README.md#two-things-to-watch). If one order can rightly get the same amount back twice, add the number of the claim.
