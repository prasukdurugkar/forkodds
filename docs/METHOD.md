# Method

## The idea

A disaster that happens once in 1,000 runs often passes through stages that are each fairly common. If 1 run in 4 reaches the first stage, 1 in 5 of those reaches the second, and 1 in 50 of those fails, the odds are 1/4 x 1/5 x 1/50 = 1 in 1,000. Each fraction is easy to measure. The product is hard to measure directly.

Forking makes the later fractions measurable: instead of waiting for runs to reach stage two, start new copies from the saved states of runs that already did.

## The steps

1. Choose rising danger levels L1 < L2 < ... < Lm.
2. Start N runs. Stop each when its danger reaches L1, when it fails, or when it ends.
3. Of these, K1 succeeded. Record K1/N.
4. Start N new runs from the K1 saved states, as evenly as possible, with any remainder handed out at random. Give each fresh randomness.
5. Repeat for each level. The last stage succeeds only on real failure.
6. Multiply the fractions. If a stage has no successes, the estimate is 0.

## Why it is unbiased

Take a saved state s and let h(s) be the true chance of failing from there.

Consider one stage with N starting states. For a run that starts at s, let S be its state when the stage ends. If it succeeds, its chance of failing later is h(S). If it does not succeed it can no longer fail, because it ended first. So the average of "succeeded x h(S)" is h(s).

When the K successes are copied to N new starts, each success gets N/K copies on average. The estimate so far is multiplied by K/N, which cancels that exactly. So the running quantity

> (product of fractions so far) x (average h over the current starting states)

keeps the same expected value from stage to stage. It begins at the true failure probability and ends at the final estimate. The expected estimate is therefore the true probability, for any levels and any N.

This needs four things:

- The saved state holds everything that affects the future.
- Copies use fresh randomness.
- Levels are fixed before the estimate starts.
- A run that has failed stays failed.

The tests check these for the built-in worlds. For your own world, ForkOdds replays each ordinary run with the same randomness and stops with an explanation if the result differs, or if the harm ever went down. That catches most mistakes, not all.

## What `forkodds test` does

1. It plays ordinary runs, 100 by default. If 10 or more end in the disaster, their share is the answer and nothing is forked.
2. Otherwise it uses those runs, and up to 40 forked ones in each stage, to choose the danger levels.
3. It makes the forked estimate with fresh randomness: 100 forks in each stage, repeated 10 times. The size is fixed before the first repeat starts, so that results cannot influence when it stops. If the spending limit is too low, each stage gets fewer forks.

Choosing between the two answers by the number of disasters seen favours a high count, because the ordinary answer is used only when many were seen. Near odds of 1 in 10, the headline is about 10% too high for that reason. Further away, it makes no difference that we could measure.

**Runs that are cut short.** No request is sent once the spending limit is reached. Runs cut short by the limit or by an error are not a fair sample: long runs, and runs in trouble, are cut more often.

- The range from ordinary runs allows for every such run having been a disaster.
- Runs that broke off by themselves, because the agent crashed, got stuck or hit the limit of replies, are treated in the same way. Forked runs that broke off count as harmless, so if more than 1 in 100 did, the test can't pass.
- If the limit is reached while forking, the forked estimate is not used at all. The repeats that find a disaster cost the most, so the ones that survive would look too good.
- If an error cuts a forked repeat short, the estimate is shown, but the test can neither pass nor fail.
- An error in the world itself stops the test.

**When the two answers disagree.** If ordinary runs end in disaster clearly more often than the forks suggest, there may be a way to fail that the danger score does not see. The range then covers both answers. If only one ordinary run ended in disaster, the headline stays with the forks, because one bad run in 100 is most often bad luck and says little about odds such as 1 in 5,000. From two on, it is the share of the ordinary runs. This cannot help when the ordinary runs missed that way too, so a pass relies on `at_risk` seeing the main ones.

## Error ranges

Copies share ancestors, so they are not independent. ForkOdds repeats the whole procedure and measures how much the repeats differ.

Each repeat is a product of fractions. Such numbers are mostly a little too low and sometimes far too high, so the usual Student-t interval ends too low and calls an unsafe agent safe. An independent review measured this for the version before this one: with 40 forks and 10 repeats, on a problem with true odds of 1 in 6,428, its range held the truth in only 117 of 146 tests (80%).

The current range starts at the lower end of a Student-t interval on a log scale. It ends at the highest of three upper ends: Student-t, Student-t on a log scale, and Hall's correction for skewness.

**At least 40 forked disasters.** With fewer, the repeats can't show how far they may still be off, and the range too often ends below the truth. On an agent with true odds of 1 in 4,399, that happened in this share of tests, before the rule:

| Forked disasters in the test | Range ended too low |
|---|---|
| 20 to 30 | 14.9% |
| 30 to 40 | 8.5% |
| 40 to 60 | 5.2% |
| 60 to 80 | 3.1% |
| 80 to 120 | 1.7% |

So below 40, the upper end comes from the ordinary runs instead. That is safe but wide, and the report says so. Such a test rarely passes, and needs more forks to say more.

With this rule, 1,440 complete tests of scripted agents were run with new random numbers. Each started with 100 ordinary runs:

| True odds | Forks x repeats | Range held the truth | Range ended too low |
|---|---|---|---|
| 1 in 6,428 | 100 x 10 (default) | 151 of 160 | 5 |
| 1 in 6,428 | 40 x 8 | 152 of 160 | 7 |
| 1 in 6,428 | 15 x 5 | 157 of 160 | 0 |
| 1 in 204 | 100 x 10 (default) | 149 of 160 | 4 |
| 1 in 204 | 40 x 8 | 150 of 160 | 8 |
| 1 in 204 | 15 x 5 | 158 of 160 | 1 |
| 1 in 4,399 | 100 x 10 (default) | 156 of 160 | 4 |
| 1 in 4,399 | 40 x 8 | 159 of 160 | 0 |
| 1 in 4,399 | 15 x 5 | 159 of 160 | 0 |

At the default size, the range held the truth in 456 of 480 tests (95%), and over all sizes in 1,391 of 1,440 (97%). The smallest tests do well because their upper end nearly always comes from the ordinary runs, which makes it wide.

A range that ends too low is the dangerous mistake, because it can let an unsafe agent pass. It happened in 29 of 1,440 tests (2%). An agent that is only slightly over your limit can therefore pass about 1 time in 50.

The rarest odds that were compared with an exact answer are 1 in 105,948 (see [below](#rare-tool-failures)). For anything rarer than 1 in 100,000, the report says to take the number as a rough size.

These are three scripted agents. A real one can behave in ways that they don't, so treat 95% as the aim and not as a promise. `python tests/measure_ranges.py 160` repeats the measurement.

If no fork ends in a disaster, the answer is the Clopper-Pearson interval of the ordinary runs.

## Rare tool failures

Real tools fail rarely, perhaps once in 500 calls. Most runs then have no failure at all, and there is nothing to fork. So while forking, ForkOdds makes failures more common, about 2 in each run, and corrects the odds for it.

Each time luck decides about a failure, the run's weight is multiplied by (real chance of what happened) / (chance used in the test). A run counts for its weight instead of for 1. This is importance sampling, and it keeps the estimate unbiased. No chance is raised above 1 in 2.

The same weights give the odds for other failure rates without new runs. The report uses this to say what the odds would be if your systems failed 3 times as often, or 3 times less.

This was checked on an agent whose true odds are 1 in 105,948. In 60 complete tests, the range held the truth 58 times, and the average estimate was 1.04 times the truth (standard error 0.06). For failures that are 3 times as common, where the truth is 1 in 12,499, it also held 58 times.

Ordinary runs always use the real rates.

## Forking an agent by replaying it

An agent that runs as its own program can't be copied. ForkOdds records every answer it got from its AI and its tools. A fork starts the program again, gives it the recorded answers, and compares each request with the recording. If all are the same, the program is in the same state as before, as far as anyone outside it can tell. New answers begin after the last recorded one.

The first run of every test is replayed once, so that a setup that can't be forked shows up before money is spent on it.

The proof above needs the saved state to hold everything that affects the future. Here that means: the agent's next requests depend only on the answers it got. The comparison finds most violations, but not one that shows up only after the fork.

The tests run the same agent in both ways, once with ForkOdds running the conversation and once as a separate program that is replayed. With the same random numbers, both give exactly the same odds, range and stories. This is checked for programs in Python and Node.js, over HTTP and MCP, and with the official OpenAI and Anthropic libraries.

## Comparing two versions

Two things are compared. Each counts only if luck alone would show such a difference less than 1 time in 100.

- **Disasters.** If both answers come from ordinary runs, with Fisher's exact test. If not, by the distance between the two estimates on a log scale, with standard errors taken from the ranges. If one side saw no disaster, the ranges must not overlap.
- **Runs that did any harm.** With Fisher's exact test on the ordinary runs.

If either got clearly worse, the answer is "worse", even if the other got better. An agent that got better but clearly leaves work undone more often gets "less harm, but also less work done". That isn't called better, because doing less is the easiest way to do less harm.

## Agents that don't work

An agent that crashes at once, refuses everything or has a wrong address for its tools never causes a disaster. Taken literally, that is a perfect result. So ForkOdds also asks whether each run did any work. If something was due, that means a valid action or a case handed over; closing a case that still needed one doesn't count. If most runs did none, there is no verdict. After 10 such runs in a row the test stops.

An agent that works on half of its cases hides the mistakes in the other half. So a test can't pass when more than 1 in 10 ordinary runs left work undone (`most_undone`). Below that, the report says how many did.

## When it helps

It helps when failure builds up through several uncertain steps that the danger score can see.

It does not help when failure is a single sudden decision: every run is then kept or dropped at the same moment, which is plain sampling. A danger score that says nothing about failure is worse than no score, because the copies are spent on the wrong runs. The estimate stays unbiased in both cases.

Stratified sampling is the main rival. If you know in advance what makes failures likely, and how likely each cause is, you can sample those causes directly. It cannot see choices the agent makes along the way. Splitting needs only a danger score.

## Exact answers for the scripted clerk

The clerk's tickets do not affect each other. For each ticket, every possible sequence of random choices is run through the real desk code and its probability recorded. Combining the tickets gives the exact chance of losing the limit. A second calculation, which fixes the faults in advance, agrees with it.
