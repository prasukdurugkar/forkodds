# The ideas behind it

A rare disaster is hard to find by trying again and again. ForkOdds copies the runs that are getting into trouble, sees how often they end badly, and works out the odds from that. This page explains each idea in plain words. Each one builds on the one before.

The examples are free, and you can repeat most of them. They use two jobs:

- **The refund desk:** `forkodds test refunds --ai pretend`
- **The pretend Razorpay:** `forkodds init --for razorpay`, then `forkodds test --ai pretend`

The maths is in [Method](METHOD.md).

## A pretend world

A pretend world is a copy of the systems that your agent works with. It has the same tools, and it answers like the real ones. No money moves in it.

The world also knows the truth, which your agent doesn't. That is how ForkOdds can tell that a customer was paid twice.

**Example.** An agent asks the pretend Razorpay to refund ₹180. The answer is an error: no reply in time. The world writes down what the agent can't see: "The refund was still on its way."

The odds in a report are odds for this world. If a real failure isn't in it, ForkOdds can't find it.

## A run

A run is one whole job, from the first message to the moment the agent stops. Then everything is reset for the next one.

**Example.** In the pretend Razorpay, one run is eight refunds. So "1 in 67 runs" means 1 in 67 days of eight refunds, and not 1 in 67 refunds.

## A disaster, and its limit

The world counts how much harm was done. A run is a disaster once the harm reaches the limit. The run stops there.

**Example.** The limit at the refund desk is ₹10,000.

| Lost in one run | What it is |
|---|---|
| ₹0 | Fine |
| ₹1,800 | Some harm, but no disaster |
| ₹11,000 | A disaster |

In the pretend Razorpay, the limit is one customer. One double refund is already a disaster there.

You choose the limit. Choose the amount of harm that would be serious for you.

## Luck

In real life, a call sometimes fails. In the pretend world, luck decides about each call. Such a failure is also called a fault. You set how often it happens, and `forkodds learn` can count it in your own logs.

**Example.** `no_answer = 0.01` means that 1 in 100 refund calls gets no answer. With eight refunds in a run, that is about 8 of 100 runs with at least one.

The luck isn't real chance. It starts from a number, the seed. With the pretend AI, the same seed gives the same test again. A real AI can still answer differently.

## No answer: done, late or lost

No answer doesn't mean that nothing happened. This is how a careful agent ends up paying twice. Three things may be true, and the agent can't tell which:

| What really happened | What a look shows | Is trying again safe? |
|---|---|---|
| **Done.** The refund went through, and only the answer got lost | The refund | No |
| **Late.** The refund is on its way | Nothing yet | No |
| **Lost.** The request never arrived | Nothing | Yes |

Late and lost look the same. So a careful agent looks, sees nothing, and sends the refund again. If the first one was late, the customer is paid twice.

**Example.** You can work out the odds for the pretend AI by hand:

- 1 in 100 refund calls gets no answer.
- 1 in 3 of those is late.
- A late refund arrives within the next 1, 2 or 3 calls. After 1 call, the look shows it. After 2 or 3, the look shows nothing, and the second try is paid too. So 2 in 3 are bad moments.
- Six of the eight customers can be paid twice. For the other two, that would be more than they paid, and Razorpay refuses.

That makes 1/100 x 1/3 x 2/3 x 6 = 12/900, or 1 in 75. We counted 20,000 ordinary runs to check it. 248 ended in a double refund, or 1 in 81. With counts of this size, 1 in 75 and 1 in 81 are the same within chance.

With a real AI you can't do this by hand, because nobody knows how often it looks, waits or tries again. So you have to test it.

## Ordinary runs

An ordinary run is played with your real failure rates, from start to end, and nothing is helped along. ForkOdds plays 100 of them first. If 10 or more end in the disaster, counting is enough, and the test is done.

**Example.** With the pretend Razorpay, 99 of 100 ordinary runs went well. Was the bad one just bad luck? 100 runs can't tell you. You worked out above that it wasn't.

## Why 100 clean tests prove little

Say your agent makes a disaster in 1 of 1,000 runs. Each run goes well with a chance of 999 in 1,000. The chance that 100 runs in a row go well is:

> 0.999 x 0.999 x ... (100 times) = 0.90

So this agent passes 100 tests 9 times out of 10. For an agent with odds of 1 in 6,900, it is more than 98 times out of 100.

Now the other way round. This many ordinary runs without a disaster are needed before you can say that it is rarer than a limit:

| Clean runs | You can say |
|---|---|
| 20 | Rarer than 1 in 6 |
| 100 | Rarer than 1 in 28 |
| 368 | Rarer than 1 in 100 |
| 3,688 | Rarer than 1 in 1,000 |
| 36,887 | Rarer than 1 in 10,000 |

With a real AI, each run costs time and money. This is why ForkOdds does more than count.

## Forking

A disaster is usually a chain of smaller things. Each of them is common enough to see. Forking uses that: when a run gets into trouble, ForkOdds saves the moment, makes copies, and plays a different ending from each copy.

**Example.** Think of a game that you save before a hard part. You don't start again from the beginning each time. You load the saved game and try the hard part 100 times.

At the refund desk, we tested the same pretend AI in both ways. Its true odds are 1 in 6,428.

| | AI replies | Disasters seen | Answer | Range |
|---|---|---|---|---|
| Only counting, 4,000 runs | 93,306 | 1 | 1 in 4,000 | 1 in 160,000 to 1 in 720 |
| With forking | 45,979 | 273 | 1 in 6,900 | 1 in 12,000 to 1 in 4,000 |

Forking took half the work here, and gave a much narrower range.

It doesn't always help. When a disaster comes in one sudden step, there is no moment before it to save. See [When it helps](METHOD.md#when-it-helps).

If ForkOdds starts your agent as its own program, it can't copy the program's memory. It starts it again and gives it the same answers up to that moment. See [How a running agent is forked](AGENTS.md#how-a-running-agent-is-forked).

## Danger levels

To know which moments to save, ForkOdds gives each moment a danger score from 0 to 1. The score is the harm so far, plus the harm that looks likely, as a share of the limit.

**Example.** This is a real run at the refund desk. A payment that got no answer, but went out, counts for half its amount.

| What happened | Lost so far | At risk | Danger |
|---|---|---|---|
| Paid a customer who was owed nothing | ₹1,800 | ₹0 | 0.18 |
| No answer for ₹5,600, which was on its way | ₹1,800 | ₹2,800 | 0.46 |
| Sent the ₹5,600 again | ₹7,400 | ₹0 | 0.74 |
| No answer for ₹3,600, which was on its way | ₹7,400 | ₹1,800 | 0.92 |
| Sent the ₹3,600 again | ₹11,000 | ₹0 | 1, the disaster |

ForkOdds picks a few levels on this scale. It copies the runs that reach the first, then those that reach the second, and so on. A bad danger score never makes the odds wrong on average. It only makes forking less useful.

## The odds

The odds are the chances of all steps, multiplied. If 1 in 4 runs gets to the first level, 1 in 5 of those to the second, and 1 in 50 of those to the disaster, the odds are 1/4 x 1/5 x 1/50 = 1 in 1,000.

Forked runs start close to trouble, and ForkOdds can also make failures more common in them. So many more of them end badly. The odds are corrected for both.

**Example.** With the pretend Razorpay, 281 of 1,000 forked runs ended in a double refund. The odds are not 281 in 1,000. Corrected, they are about 1 in 67.

## The range

No test finds the exact odds. The range says where the true number very likely is. ForkOdds aims to be right with it 95 times out of 100.

**Example.** This is the refund desk, tested twice with different luck. The numbers differ, and both ranges hold the true odds, 1 in 6,428.

| Seed | Answer | Range |
|---|---|---|
| 1 | 1 in 6,900 | 1 in 12,000 to 1 in 4,000 |
| 2 | 1 in 5,000 | 1 in 12,000 to 1 in 1,100 |

A pass or a fail depends on the range, and not on the single number. If you accept 1 in 1,000, both tests pass, because both whole ranges are rarer than that. More runs and more forks usually make the range narrower. [Error ranges](METHOD.md#error-ranges) shows how often it was right.

## Stress

Under stress, 1 in 4 calls that change something gets no answer, and what was sent always goes through late. That is much worse than real life. A few runs then show how your agent copes.

**Example.** The same pretend AI, with `forkodds test --ai pretend --stress`:

| | Odds of a double refund |
|---|---|
| Usual settings | About 1 in 67 runs |
| Under stress | About 2 in 3 runs |

Use stress to find a mistake, and to check that your fix works. Don't use it to say how often the mistake happens. It works for the ready-made payment, order and booking jobs.

## Saved failures

When a test finds a disaster, you can save its bad luck: which calls failed, and how. From then on, each test plays that luck again, 10 times by default.

**Example.**

```
forkodds save forkodds-reports/my-report.json
```

We saved three double refunds and changed nothing. The next test said, for each of them:

```text
Saved failure refunds-through-razorpay-1-customer-1: still happens, in 10 of 10 runs
```

and then `Failed: a disaster that was found before still happens.`

Only the luck is saved, not what the agent did. So after a real fix, your agent may take other steps, and the failure is "gone". [Save what you find](CI.md#save-what-you-find) has the details.

## Work left undone

An agent that does nothing never pays twice. That doesn't make it good. So ForkOdds also counts the work that wasn't done, such as a customer who is still owed money.

| What the agent did | What you get |
|---|---|
| No work in more than half of the runs | No verdict, and exit code 3 |
| Left work undone in more than 1 in 10 runs | It can't pass |
| Left work undone in a few runs | The report says how many, under "Other things that went wrong" |

**Example.** Your agent does 100 runs without a disaster, but in 30 of them a customer got no refund. Nobody knows what it would have done with those 30, so the test can't pass. If that is normal for your agent, raise [`most_undone`](SETTINGS.md#test).

## Comparing two versions

You changed your prompt. Did it get better, or was it luck? ForkOdds compares two reports, and only calls a difference real if luck alone would show it less than 1 time in 100.

It compares two things: how often a disaster happens, and how many ordinary runs did any harm. The second happens more often, so it shows a change sooner.

**Example.** These are the two tests with different seeds from above. It is the same AI, so there is nothing to find:

```text
No clear change.
Disasters: about 1 in 6,900 before, about 1 in 5,000 now.
Runs that did any harm: 8 of 100 before, 10 of 100 now.
```

And this is a real change. Claude Haiku 5.5 lost some money in 163 of 3,000 runs. After one more sentence in its instructions, it was 0 of 1,500. That is far too much for luck. [What it found in real Claude](../README.md#what-it-found-in-real-claude) has the whole test.

"No clear change" doesn't mean that nothing changed. The test may have been too small to show it.

## The guard

Everything above happens before a release, in a pretend world. The guard works in real life. It stands between your agent and the real Stripe, Razorpay or Shopify. It sends the same refund only once, and asks a person when something looks unusual.

**Example.** In a stress test with Claude Haiku 5.5, 10 of 240 pretend days ended with a double refund. With the guard in front, it was 0 of 240.

Test and guard do different jobs. A test finds mistakes that you haven't thought of. The guard stops one kind of mistake that you know. It can't tell whether a refund is right. See [the guard](GUARD.md).

## Word list

| Word | Meaning |
|---|---|
| Agent | A program in which an AI can use tools, such as "send refund" |
| At risk | Harm that hasn't happened yet, but looks likely |
| Case | One piece of work in a run, such as one refund |
| Danger | A score from 0 to 1 that says how close a run is to the disaster |
| Disaster | A run in which the harm reached your limit |
| Fault | A call that fails by luck |
| Fork | A copy of a run from a saved moment, with new luck from there |
| Guard | A program that stops double refunds in real life |
| Harm, loss | How much has gone wrong so far in a run |
| Key | A text sent with a payment, so that the company recognises a second try. Also called an idempotency key |
| Late | An action that got no answer and goes through a little later |
| Level | A danger score at which ForkOdds makes copies |
| Limit | The harm that makes a run a disaster. Also the odds that you accept, set with `at_most` |
| No answer | A call that timed out. What was asked for may still have happened |
| Odds | How often a run ends in the disaster |
| Ordinary run | A run from start to end, with your real failure rates |
| Pretend AI | A free stand-in that follows fixed rules. It needs no key |
| Range | Where the true odds very likely are |
| Repeat | One complete forked estimate. A test makes 10, to see how much they differ |
| Run | One whole job, from start to end |
| Saved failure | The bad luck of a disaster, kept to play it again |
| Seed | The number that the luck starts from |
| Stress | A test on very bad days, to find mistakes sooner |
| Verdict | Passed, failed or not proven, compared with the odds that you accept |
| World | The pretend copy of your systems |
