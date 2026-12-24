# Scan your code

`forkodds scan` reads your agent's code and points at the lines that let it pay, order or book twice. It takes seconds. It needs no key and no settings, starts nothing, and sends nothing anywhere.

```
pip install forkodds
forkodds scan
```

It looks like this:

```text
Read 1 file. Nothing was started, and nothing left this computer.

2 to fix.

1. LangChain can run pay_out twice
   agent.py:31  (sent-again)
   ToolRetryMiddleware runs every tool again after an error, and your AI never hears
   about it. pay_out makes a Stripe transfer (line 25). If the first one went through
   and only the answer got lost, the money goes out twice.
   Fix: Name only the tools that look something up.
      ToolRetryMiddleware(tools=["show_refunds"])

2. pay_out has no key against a second call
   agent.py:25  (no-key)
   pay_out makes a Stripe transfer, and we see no key. When a call gets no answer, an AI
   may call the tool again. If the first call went through, the money goes out twice.
   Fix: Send a key, made in your code from something that is the same for each try.
      stripe.Transfer.create(..., idempotency_key=f"transfer-{claim_id}")

What your AI can change:
   pay_out  a Stripe transfer  no key
   refund   a Stripe refund    key from the AI or caller
```

It reads Python, JavaScript and TypeScript. It follows a call from a tool through your own functions, also into other files.

## The mistake behind all of this

A program asks a payment company for a refund. The refund goes through, but the answer gets lost on the way. The program sees an error, and asks again. Now there are two refunds.

The cure is a **key**: a text that goes with the request, and is the same for each try. The company sees the same key again and doesn't pay twice. The scan finds code where something asks again and the key is missing, or new each time.

## What it finds

Each finding is one of two kinds:

- **To fix**: the code shows it, and we know what the other side does. Today that means Stripe, Razorpay refunds, and mistakes that are wrong everywhere, such as a key that is new each time. The command ends with 1, so a build stops.
- **Worth a look**: it depends on something the code doesn't show, such as whether the other side knows a repeated call. Many payment companies and shops do, some don't. A build goes on. If there is also something to fix, add `--all` to see these.

### sent-again

**Something sends it again by itself.** The AI isn't asked, so a better AI doesn't help. The scan knows:

| What | What it does by itself |
|---|---|
| LangChain's `ToolRetryMiddleware` | Runs every tool up to three times, unless you name some |
| LangGraph's `RetryPolicy` | Runs a node up to three times. That includes errors that it doesn't know, such as a timeout from Stripe's library or `httpx`. Python's own `TimeoutError`, and a timeout from `requests`, end the node at once |
| `tenacity`, `backoff`, `stamina`, `p-retry` and other retry helpers | Run your function again after any error, unless you say which |
| `axios-retry` | Also repeats a POST when the connection breaks |
| CrewAI with MCP servers | Sends a call again after 30 or 60 seconds without an answer, up to three times in all |
| `max_retry_attempts` in the OpenAI Agents SDK | Repeats every tool of an MCP server, if you set it. It is off at first |
| Your own loop | A `for` or `while` that goes on after an error. Only for money, orders and bookings |

A retry with one key for all tries is fine, and so is one that only waits after a rate limit. The scan leaves both alone.

**One trap:** Stripe's library adds a key by itself, but a new one for each call. If a retry helper stands around the call, each try is a new call with a new key.

[How to fix it](FIXES.md#a-framework-that-sends-it-again-by-itself)

### no-key

**A second call is a second payment.** An AI that gets no answer often calls its tool again. The scan reports tools that pay, order or book without a key. For calls it knows well (Stripe and Razorpay), that is something to fix. For others, it is worth a look.

For Razorpay, a key needs at least 10 characters. A shorter one is refused.

It leaves a full Stripe refund alone, because Stripe refuses a second one. A refund of a part has no such protection.

For a booking or an order in your own database, make a column unique instead, such as the ticket. Then the database refuses a second one.

[How to fix it](FIXES.md#a-refund-sent-twice-after-no-answer)

### new-key

**The key changes on each call.** A key from `uuid4()`, `randomUUID()` or the time looks right and does nothing: the second call has another one. Make it from something that is the same for each try, such as the number of the ticket.

[How to fix it](FIXES.md#a-key-that-changes-on-each-try)

### before-a-pause

**It happens again after a pause.** In LangGraph, `interrupt()` waits for a person. When they answer, the node starts again **from its first line**. If the node paid before it asked, it pays again. This needs no error and no bad luck: it happens each time.

Move the payment behind `interrupt()`, or into a node of its own.

### wrong-promise

**A tool promises that it is safe to repeat.** An MCP server can say `idempotentHint: true` (safe to repeat) or `readOnlyHint: true` (changes nothing). Programs may trust that, and repeat the call or skip the question to a person. The scan reports tools that promise it but send something without a fixed key.

### says-failed

**The AI hears that it failed, but nobody knows.** After a timeout, a tool that answers "The refund failed. Try again." makes the AI do exactly that. Say what is true: "No answer. It may have gone through. Look it up before you do anything else."

## What your AI can change

Below the findings is a list of the tools that change something, and what protects each from a second call:

| It says | It means |
|---|---|
| no key | Nothing in the code |
| a new key each time | A key that doesn't help |
| fixed key | A key that is made in your code |
| key from the AI or caller | The key is passed on as it came. If the AI invents it, it can invent another one |
| can't tell, it is made elsewhere | A part of the request comes from code that the scan can't see. It may hold a key |
| looks at its own list | Your code checks what was done before |

"a POST" means that the tool sends something, but the code doesn't say what. The list is meant for reading: it doesn't fail a build.

## Say that a line is fine

Write `forkodds: ok` in a comment on the line, or on the line above, and say why:

```python
# forkodds: ok - the bank refuses a second one with the same reference
bank.post("/refund", json=body)
```

The comment covers the whole call, also when it goes over several lines.

The scan still counts these lines, so nobody can hide one without a trace.

## On every pull request

GitHub. The result is on the summary page of the pull request:

```yaml
name: Scan
on: pull_request
permissions:
  contents: read
jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: prasukdurugkar/forkodds/scan@main
```

With `report-only: true` it shows everything and never fails. That is a good way to start. For steady results, replace `main` with a version, such as `v0.7.0`. For marks beside the lines, set `sarif: forkodds.sarif` and give that file to GitHub's code scanning.

With [pre-commit](https://pre-commit.com), before each commit:

```yaml
repos:
  - repo: https://github.com/prasukdurugkar/forkodds
    rev: v0.7.0
    hooks:
      - id: forkodds-scan
```

Anywhere else: `pip install forkodds`, then `forkodds scan`. All options are in [COMMANDS.md](COMMANDS.md#forkodds-scan).

Your AI assistant can use it too. [Connect it](MCP.md), and ask: "Scan my agent with ForkOdds, and fix what it finds."

## The scan or the test?

| | `forkodds scan` | `forkodds test` |
|---|---|---|
| Answers | Where **can** it happen twice? | How **often** does it? |
| Reads your code | Yes | Starts it, in a pretend world |
| Needs a key for an AI | No | Only for a real AI |
| Takes | Seconds | Seconds to an hour |
| Finds what an AI decides wrongly | No | Yes |

Start with the scan. Fix what it finds. Then test, because an AI can do harm with perfect code: it can refund the wrong order.

## How good is it?

Good enough to show you where to look, not good enough to trust blindly. We measured it on 24 December 2026.

We took 134 public projects (8,264 files), found with fixed searches for agents that handle payments, orders or bookings. We hadn't used any of them to build the scan. We did this in two rounds, of 79 and 55 projects, and improved the scan in between. In each round we ran it once, and read the code behind each finding ourselves:

| | |
|---|---|
| Projects where it said nothing | 111 of 134 |
| Findings | 41, in 23 projects |
| Marked "to fix" | 0 |
| Marked "worth a look" | 41 |
| Right | 25 |
| Wrong, or the code or the service already protected itself | 16 |

So about 6 in 10 were right, in both rounds. A typical right one: a tool that places an order in a shop, with no key and no other protection. A typical wrong one: a tool that may only be used once for each preview, which the scan didn't understand.

What you should know about these numbers:

- **"To fix" is rare, and not measured well.** In an earlier batch, two of three were wrong. We then made the rule strict: only calls whose behaviour we know. Since then we have seen too few to say how often they are right.
- **We don't know how many mistakes it misses.** It says nothing when it isn't sure what a call does.
- We judged the findings ourselves. Nobody else has checked them, and no maintainer has confirmed one.
- After each round we fixed the causes of some wrong findings. The table shows what it said before that. We haven't measured on new projects since.

It is quick: a project with 1,800 files took about 10 seconds on our laptop, and most take less than one.

## What it can't do

- **Prove that you are safe.** It only sees mistakes that show in the code, and only ways that it knows.
- **See inside other services.** If a shop's system refuses a second order by itself, the scan can't know. That is why such findings are only worth a look.
- **Read other languages**, or notebooks (`.ipynb`) and `.vue`, `.svelte` and `.astro` files. Those, and code files that it can't read or only in part, are named, so you know what is missing. Files in other languages aren't counted. If it could read none, it ends with 3, so that an empty result doesn't look like a clean one.
- **Follow everything.** It gives up when a function is chosen while the program runs, or when two functions in different files have the same name.
- It skips tests, `node_modules`, virtual environments, and folders for built code such as `dist`.

A finding that is wrong is a mistake of ours. [Tell us](https://github.com/prasukdurugkar/forkodds/issues) with the few lines that caused it.
