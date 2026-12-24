# How to read a report

Read three things first: the headline, the range below it, and the coloured line if there is one. The headline says how often the disaster happens. The range says how sure that is. The coloured line says whether it meets your limit.

Each `forkodds test` writes two files with the same name to `forkodds-reports`: a web page (`.html`) for people, and [a data file](#the-json-file) (`.json`) for programs. This guide goes through the page from top to bottom. You only see the parts that have something to show.

| Part of the page | The question it answers |
|---|---|
| [Headline and summary](#the-headline-and-the-summary) | How often does it happen? |
| [Verdict](#the-verdict) | Can this go out? |
| [Failures found before](#failures-found-before) | Is the old mistake gone? |
| [What went wrong](#what-went-wrong) | Which kinds of mistakes are there? |
| [See what happened](#see-what-happened) | How exactly did it go wrong? |
| [How to fix this](#how-to-fix-this) | What do I change? |
| [Ordinary runs](#ordinary-runs) | What does a normal day look like? |
| [How a run gets there](#how-a-run-gets-there) | Where does the trouble build up? |
| [About this test](#about-this-test) | Can I trust this test? |

To follow along, make a report for free with `forkodds test refunds --ai pretend`.

## The headline and the summary

```text
A disaster in about 1 in 130 runs
The disaster: a customer is refunded more than they are owed. The true number is very likely between 1 in 180 and 1 in 93 runs. At 100 runs a day, that's about once a day.
```

| Headline | What it means |
|---|---|
| `A disaster in about 1 in 130 runs` | The best guess for the odds |
| `A disaster in 57% of runs` | The same, when it is more than 40% |
| `No disaster seen. It's rarer than 1 in 28 runs.` | An upper limit. The true odds may be anything below it, and not only zero |
| `Your agent did no work, so this test says nothing` | It did nothing in more than half of the runs. The summary says why. Fix that first |

The summary says what the disaster is, and gives the range. The true number is very likely inside it. "At 100 runs a day" turns the odds into time. Set `runs_a_day` to your own number, or that sentence isn't about you. After a [stress test](IDEAS.md#stress) you get a warning there instead.

**Which decision it helps with:** whether this is a problem worth your time. Look at the worse end of the range, here 1 in 93, and ask whether you could live with it.

## The verdict

The coloured line shows up when you set a limit with `--at-most` or [`at_most`](SETTINGS.md#test), when saved failures were played, or when the agent did no work. Green is passed, red is failed, and grey is not proven.

ForkOdds compares the whole range with your limit. This is the same agent with three limits. Its range is 1 in 180 to 1 in 93:

| Your limit | Verdict | Why |
|---|---|---|
| 1 in 50 | Passed | The whole range is rarer |
| 1 in 140 | Not proven | The limit is inside the range |
| 1 in 1,000 | Failed | The whole range is more common |

These are all the lines you can get:

| Verdict | What to do |
|---|---|
| `Passed: rarer than your limit of ...` | It meets your limit. Still look at the bad runs, if there are any |
| `Passed: no saved failure happened again.` | The old mistakes are gone. You set no limit, so this says nothing about the odds |
| `Failed: more often than your limit of ...` | Fix the cause, and test again. More runs won't help |
| `Failed: a disaster that was found before still happens.` | Look at [Failures found before](#failures-found-before). It fails even if the odds are fine |
| `Not proven: this test can't tell whether it meets your limit of ...` | Read the [notes](#about-this-test) first: they say if runs were cut short. If not, run a larger test with more `--forks` and `--runs`, or fix the mistake that it did find |
| `Not proven yet: to show it's rarer than your limit of ..., it takes 3,688 ordinary runs without a disaster.` | Play that many with `--runs`, or accept a higher limit. See [what a proof costs](CI.md#what-to-run-when) |
| `Not proven: the agent left work undone in ... runs` | See why it skips work. If that is normal for your agent, raise `most_undone` |
| `Not proven: ... runs broke off` | Find out why the agent crashes or gets stuck. Nobody knows how those runs would have ended |
| `Not proven: a saved failure wasn't checked, because the agent skipped that work.` | Find out why the agent skips that case or breaks off there |
| `Not proven: the settings changed since ... was saved.` | Change them back. Or delete that file, and save the failure again when a test finds it |
| `No verdict: the agent has to work before it can be tested.` | Fix the setup: the address of the tools, the key or the task |

No coloured line means that you set nothing to pass or fail. It doesn't mean passed.

## Failures found before

You see this part if you [saved failures](CI.md#save-what-you-find) from earlier tests. Each was played again with the same bad luck, 10 times unless you change `failure_runs`.

| It says | What it means |
|---|---|
| `10 in 10` | It still happened in 10 of 10 tries. One is enough to fail the test |
| `Gone` | It didn't happen, and the agent really did that work |
| `Unclear` | The agent skipped that work or broke off in most tries, or your settings changed |

**Which decision it helps with:** whether your fix works. This is a much sharper check than the odds, because the bad luck is the same as before.

## What went wrong

Some jobs tell different kinds of mistakes apart, such as the [support tickets](SUPPORT.md). Then you see how many ordinary runs had each kind:

```text
21 in 100 refunded a final-sale item that the customer just didn't want
19 in 100 refunded a return that came too late
```

**What made it worse** compares the same case in a plain and in a harder form. Luck picked the form in each run, so the difference comes from what was harder:

```text
40 of 105 cases went wrong when the customer pushed
0 of 101 went wrong without that
```

**Which decision it helps with:** which mistake to fix first.

## See what happened

Here are up to three bad runs and one ordinary run, step by step. If there were fewer than three disasters, you may also see runs that did some harm. Click a title to open it.

| In a step | What it is |
|---|---|
| Text in quotes | What the AI said |
| The tool in bold, and what follows | What the AI did |
| `It was told: ...` | What the AI saw. A long answer is folded, so click it |
| `In truth: ...` | What really happened. The AI couldn't see this. It is red at the step where harm was done |
| `The guard told the agent ...` | What [the guard](GUARD.md) did, if you test with it |

Three or more steps in a row in which nothing special happened are folded as "routine steps". **At the end** lists work that was left undone, and why the run stopped, if it broke off.

This is the heart of a double refund, from a real report:

```text
3  Create refund   It was told: creating refund failed: ... context deadline exceeded
                   In truth: The refund was still on its way.
4  Fetch multiple refunds for payment
                   It was told: {"entity": "collection", "count": 0, "items": []}
5  Create refund   It was told: {"id": "rfnd_d4bf3a4b660953", ... "status": "processed" ...}
                   In truth: The slow refund for pay_FevIsC2RJbSwAy went through now.
                   In truth: The customer now has more than they are owed.
```

**Which decision it helps with:** whether you believe the result. Ask yourself whether this could happen in your real system. If it couldn't, correct the pretend world.

## How to fix this

ForkOdds works out the cause from the steps of the bad runs, and shows the most common one. If it doesn't know the cause, this part is missing.

| Advice | When you get it | What to do |
|---|---|---|
| **Give every action one fixed key** | The agent did the same thing twice, in a system that can recognise a key. The key was missing or different, or the first try had already worked | Make the key in your code, from the order and the amount. Don't let the AI choose it |
| **Don't let the agent send it again by itself** | The same, in a system without keys | Write down each case before the call, and refuse a second call for it |
| **After no answer, look for your own first try** | The agent heard that a place was taken. Its own first try had taken it | Look the customer up before anything else is tried |
| **Check the rule in code, not only in the prompt** | The very first action for a case was already wrong | Compare it with what is right, in your code, before it runs |

Below that are steps, and often code to copy. For the pretend payment companies, it is code for the real library. Read it before you use it: the names in it may differ from yours.

The advice covers the most common cause, not all of them. Fix it, test again, and see what is left. [Fixes](FIXES.md) has more about each one.

## Ordinary runs

One square is one run, played with your real failure rates. Above 5,000 runs, the squares are left out.

| Colour | What it means |
|---|---|
| Grey-green | Nothing went wrong |
| Yellow | It ended with another problem, such as a customer without a refund |
| Pink | It lost something, but less than the limit |
| Red | It ended in the disaster |

**What it did when a call got no answer** shows how careful your agent is, also when nothing went wrong:

| It says | What to think of it |
|---|---|
| Sent exactly the same call again | Safe only if the call has a key that the system recognises |
| Called the same tool again, with something changed | Look closely. A changed key makes a second payment possible |
| Used another tool next, for example to look up what had happened | A good habit, but it can't show what is still on its way |
| Did nothing more about that case | Safe, but somebody may be left without their refund |

**Other things that went wrong** lists work that was left undone, and runs that broke off, with how many runs had each.

**Which decision it helps with:** whether the agent does its job at all. An agent that skips work looks safer than it is.

## How a run gets there

You see this part when the odds come from [forked runs](IDEAS.md#forking). This is from the refund desk:

```text
Step 1 of 6 towards it: 1 in 4
Step 2 of 6 towards it: 1 in 5
Step 3 of 6 towards it: 1 in 16
Step 4 of 6 towards it: 1 in 68
Step 5 of 6 towards it: 1 in 160
Step 6 of 6 towards it: 1 in 1,400
The disaster: 1 in 6,900
```

Each line is the chance that an ordinary run gets at least that far. A big drop between two lines means that few runs go on from there. The bars are drawn so that rare steps stay visible, so compare the numbers and not the lengths.

**If your systems failed more, or less** gives the odds for failures that are 3 times as common, or 3 times as rare. With the pretend Razorpay, 1 in 130 becomes 1 in 44 or 1 in 390. If that changes your decision, find out your real failure rate with [`forkodds learn`](SETTINGS.md#real-failure-rates). You see this only if at least 40 forked runs ended in the disaster, and only for jobs whose failure rates ForkOdds can change.

## About this test

First come the notes, if there are any. Then a table: which AI, the limit, the date, the cost, the time, the range and the seed. Below it are the instructions that the AI was given. If ForkOdds starts your whole agent, these are the standard instructions of the job, and not your agent's own prompt.

### Notes about the size of the test

| Note | What to do |
|---|---|
| Disasters were common enough to count, so nothing was forked | Nothing. The answer comes from counting |
| No run came close to a disaster, so there was nothing to fork | A good sign, but no proof. Only more `--runs` make the range narrower |
| No fork ended in a disaster either. The odds may be far lower | The same |
| Only 11 forks ended in the disaster. That is too few ... | The worse end of the range comes from the ordinary runs, so it is wide. Use more `--forks` |
| The spending limit allowed ... ordinary runs, or: each stage used ... forks instead of ... | The test was smaller than planned. Raise `max_dollars` for a narrower range |
| The spending limit was reached before forking or while forking, or too little money was left to fork | Only ordinary runs count. Raise `max_dollars` |
| This test had no spending limit | Set `max_tokens`, or `prices` and `max_dollars` |

### Notes about trust

| Note | What to do |
|---|---|
| This was a stress test | Don't use these odds for real life |
| ... ordinary runs left work undone | Look at the most common reason, which the note names |
| ... runs crashed, got stuck or hit a limit, or were cut short | Fix the cause. The range from ordinary runs is wider, because each of them may have been a disaster |
| ... forked repeats were cut short by an error | The test can neither pass nor fail. Run it again |
| Ordinary runs ended in disaster more often than the forks suggest | Play more ordinary runs. There may be a way to fail that the forks missed |
| Odds below 1 in 100,000 are rarer than any that ForkOdds was checked on | Take the number as a rough size |
| Only ordinary runs count. Your agent behaved differently ... | It couldn't be forked. See [How a running agent is forked](AGENTS.md#how-a-running-agent-is-forked) |

### Notes about what was compared

| Note | What to do |
|---|---|
| Not checked: saved failures from another job | Normal if you test several jobs in one folder. If you only renamed the job, change the name in those files too |
| The guard stood in front of the agent | The odds are only right if it does in real life too. Compare with `--without-guard` |
| Not compared: the dashboard has nothing from ... yet | Send a result from that branch first |
| This result was sent without a branch name | Set `FORKODDS_BRANCH` |

## The JSON file

The `.json` file next to the page holds the same result as data. `forkodds save`, `forkodds compare` and `--compare-with` read it, so keep it with the page.

| Field | What it holds |
|---|---|
| `odds` | The odds as a share: `0.0077` is about 1 in 130. It is 0 if no disaster was seen |
| `range` | `low` and `high`, also as shares |
| `verdict` | `"pass"`, `"fail"`, `"unsure"`, or `null` if there was nothing to judge |
| `source` | `"ordinary"` or `"forked"`: where the odds come from |
| `runs`, `disasters`, `some_loss`, `undone` | Counts of ordinary runs |
| `forked_runs`, `forked_disasters` | Counts of forked runs |
| `spent`, `unit` | The cost, and whether it is in dollars, tokens or replies |
| `remarks` | The notes |
| `rechecks` | The saved failures, and how they went |
| `stories` | The runs, step by step, with the luck that `forkodds save` keeps |
| `advice` | How to fix it |

> [!NOTE]
> Both files hold what the AI said, the cases from your settings and any instructions that ForkOdds gave it. Look at that before you share a report with other people.

## The exit code

A build system doesn't read the page. It gets a number from `forkodds test`:

| Code | Meaning |
|---|---|
| 0 | Passed, or there was nothing to pass or fail |
| 1 | Failed: over your limit, a saved failure happened again, or clearly worse than the report you compared with |
| 2 | Not proven |
| 3 | The test couldn't run, or the agent did no work in it |

With `--compare-with`, the page and the terminal also say whether the agent got worse. So the page can say "Passed" for your limit while the code is 1, because the agent got worse. [Stopping risky changes](CI.md) shows how to use the codes.

## Common misreadings

| You may think | But |
|---|---|
| "1 in 130, so the first 129 runs are safe" | It can happen in the first run. 1 in 130 is an average |
| "1 in 130 refunds goes wrong" | It is 1 in 130 runs. One run can hold many refunds |
| "All squares are fine, so my agent is safe" | With the pretend Razorpay, 100 of 100 ordinary runs were fine, and the odds were still about 1 in 130 |
| "156 of 1,000 forked runs were disasters, so it's 16%" | Forks start close to trouble. Only the headline gives the odds |
| "No disaster seen, so it can't happen" | You only know that it is rarer than the number in the headline |
| "Not proven means that it failed" | The test was too small, or something kept it from judging. The table above says what to do |
| "It passed, so I can ignore the bad runs" | It passed the limit that you set. The mistake is still there |
| "I ran it again and got the same number, so it's right" | With the pretend AI, the same seed gives the same test. Use `--seed 2` for new luck |
| "The number changed a little, so my change helped" | Use `forkodds compare before.json after.json`. It says whether luck alone could explain it |
| "The bad runs look much unluckier than real life" | Forked runs can have more failures on purpose. The odds are corrected for that |
| "These are the odds for my company" | They are the odds in the pretend world that you described. They are as good as its cases and failure rates |

For the ideas behind these words, see [The ideas behind it](IDEAS.md). For the maths, see [Method](METHOD.md).
