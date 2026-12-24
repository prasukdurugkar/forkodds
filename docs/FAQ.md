# Questions people ask

Short answers first. Each one links to the guide with the details.

## Doesn't Stripe or Razorpay already stop double refunds?

Yes, when the same key is sent again. Both accept an idempotency key with a refund. If the same request comes twice with the same key, only one refund goes out.

The problem is the agent that sends no key, or a new one for each try. The company then can't know that both are the same refund.

- **A full refund can't go out twice.** Both companies refuse to pay back more than was paid.
- **A partial one can.** ₹240 of a ₹1,840 payment, sent twice, is ₹480.
- **A payout has no such limit.** At RazorpayX, a second payout with a new key is a second payment.

[How to add a fixed key](FIXES.md#a-refund-sent-twice-after-no-answer)

## I have keys already. Do I still need a test?

Maybe not for this one mistake. Check that the key is the same when your agent tries again, and not made new inside the function. Your framework, your job queue and your AI can each start a second try. A test shows what your whole agent really sends.

A key also doesn't help when the refund itself is wrong, such as one that isn't owed. [What the support desk finds](SUPPORT.md#what-it-finds)

## Is there something quicker than a test?

Yes: `forkodds scan` reads your code in seconds and needs no key. It finds places where something **can** happen twice. It doesn't say how often, and it can't see what an AI decides wrongly. [More](SCAN.md)

## Isn't this the same as unit tests or evals?

No, and you need those too.

| | It answers |
|---|---|
| Unit test | Does this function do what I expect, in the cases I thought of? |
| Eval | How good are the agent's answers on average? |
| ForkOdds | How often does a whole day end in a disaster, when systems fail at bad moments? |

A mistake that happens once in 1,000 days doesn't show in 100 test runs. ForkOdds copies the runs that get into trouble and plays them on many times, then corrects the odds for it. [The method](METHOD.md)

## How is it different from mocks?

A mock gives the answer that you wrote down. The pretend Stripe in ForkOdds keeps track of the money. It remembers keys, refuses what the real one refuses, and lets a slow refund arrive three calls later.

That last part matters. The usual double refund needs a refund that is still on its way while the agent looks. Few people write a mock for that.

ForkOdds also counts. It doesn't only say "this can happen", but how often.

## Does a better model fix it?

Not this mistake. In a stress test we gave the same small agent three models, Claude Haiku 5.5, Sonnet 5.6 and Opus 5.6. Each of them refunded somebody twice. Every time, the model had looked first and had seen nothing yet. It lacked a fact, not intelligence.

One more line of code brought it to 0 of 60 days with the same bad luck. [The numbers](PAYMENTS.md#what-real-claude-did)

A better model may help with other mistakes, such as giving in to a customer who pushes. Test yours to find out.

## Does my agent touch real money in a test?

It shouldn't. The refunds go to a pretend company on your own computer. But ForkOdds can only answer calls that come to it. If your agent has a real key and a real address, it can still use them.

So take real payment keys out of the environment before the first test. ForkOdds stops when a tool call goes somewhere else, **but it notices that after the call, not before**. [Keep the test away from your real systems](AGENTS.md#keep-the-test-away-from-your-real-systems)

## What does it cost?

ForkOdds is free. You pay your AI provider for the AI that your agent uses. A whole test of one example agent with Claude Haiku 5.5 cost us $0.38 to $0.50, and $2.89 for the largest. Unless you change it, a test with a known price stops at $1. Tests with the pretend AI cost nothing.

[All measured costs and times](COSTS.md)

## Which languages and frameworks work?

Any language, if you can start your agent with a command and change two addresses: that of its AI and that of its tools.

- **Tried with a real AI:** plain Python, LangGraph, the OpenAI Agents SDK, the Vercel AI SDK (Node.js), and goose.
- **Tried with a pretend AI only:** Pydantic AI, the Claude Agent SDK, and the OpenAI Agents SDK with OpenAI's own Responses API.

The AI requests can use OpenAI's Chat Completions or Responses, or Anthropic's Messages. [How to connect your agent](AGENTS.md)

## Which AI models can I test?

ForkOdds knows the prices of Claude Haiku 5.5, Sonnet 5.6 and Opus 5.6. Any other model works through an OpenAI-compatible address, or inside your own agent. Give its prices in the settings, so that the spending limit works. Without prices, use a limit in tokens. [Settings](SETTINGS.md#agent)

## Can it prove that my agent is safe?

No. Nothing can, for an AI in the real world. You get odds and a range, for the pretend world that you described.

- With no disaster seen, you get an upper limit, never zero. After 60 clean days, it is very likely rarer than 1 in 17.
- If a real failure isn't in the pretend world, ForkOdds can't find it.
- The range holds the true answer about 95% of the time. That was measured on scripted agents whose true odds are known.

[What the odds do and don't mean](../README.md#what-the-odds-do-and-dont-mean)

## Where do the failure rates come from?

At first, from us. "1 in 100 calls gets no answer" is made up, because nobody outside a company knows the real number. Use your own logs: `forkodds learn` counts how often each of your tools failed. [Real failure rates](SETTINGS.md#real-failure-rates)

One thing isn't in most logs: whether the action went through after a timeout. You have to estimate that part.

## My agent did nothing wrong in the test. Is that suspicious?

It can be. An agent that does no work can't do harm. ForkOdds checks that, and gives no verdict when most runs did nothing. It also can't pass if more than 1 in 10 runs left work undone.

If the work was done, try a harder day: `forkodds test --stress` makes 1 in 4 calls time out. It works with the ready-made jobs.

## What if my problem isn't payments?

It is made for anything that is costly and hard to undo, and that your agent does through tools: orders, bookings, deleted servers, credit. You describe your tools and what a mistake costs in a settings file, without code. If that isn't enough, write the pretend system in Python.

- [Orders and bookings](ORDERS_AND_BOOKINGS.md), ready to use
- [A settings file for your own tools](SETTINGS.md)
- [An example agent with tools of its own](EXAMPLES.md#claude_agent)

It isn't useful for an agent that only answers questions, or one where a person approves every action.

## Should I use the test, the guard, or both?

The test tells you what your agent does wrong, before it is live. [The guard](GUARD.md) stands in front of the real Stripe, Razorpay or Shopify and stops a second refund while your agent works.

Start with the test, and fix the cause. Add the guard if you refund parts of payments, if several programs or people refund, or if you want a person to agree to large amounts.

## Do my data and my customers' data go anywhere?

ForkOdds sends nothing to us. Your agent's AI requests go to the AI provider that you chose, as they do today. Reports stay on your computer unless you send them to your own team dashboard.

Treat a report as confidential, because it holds your prompt and conversations. [Keys and data](KEYS_AND_DATA.md)

## Do I need an account or a database?

No account, and nothing to install next to it. The team dashboard and the guard keep their data in one SQLite file, which comes with Python.

## Is it free, and can a company use it?

Yes to both. The licence is Apache 2.0: you can use it at work, change it and pass it on. Keep the licence text and the notices when you do. It comes without a warranty. [LICENSE](../LICENSE)

## Who has used it?

We know of no company that uses it yet. The results in these guides are our own tests, with real AI models and pretend companies. The guard was tested with pretend companies too, and not yet with a real account of RazorpayX or a real Shopify shop.

## Did Stripe, Razorpay or Anthropic take part?

No. The pretend companies follow their public documentation, as read in December 2026. None of the companies made, checked or approved them.

## Is the method new?

The method is old. Splitting runs to measure rare events comes from particle physics in the 1950s. Others have applied it to language model text, or have forked agent environments to find failures. ForkOdds joins the two for agents that use tools. [How it works, with sources](../README.md#how-it-works)

## Was it made with AI help?

Yes. ForkOdds was built with AI assistance, and the README says so. That is one more reason to check it: the code is open, and the method is tested against problems whose exact answer is known. `forkodds validate` repeats that on your computer in a few minutes.
