# ForkOdds engineering plan

Fork the future, measure the odds.

ForkOdds estimates how often an AI agent makes a rare, costly mistake. It saves the agent and its whole world at risky moments, forks many copies, and turns the results into a probability with an honest error range.

## 1. The question we answer

> How likely is this agent to wrongly pay out more than a set limit during one shift at a refund desk, and does forking measure that better than simpler methods at the same cost?

A negative answer to the second half is a valid result and gets published too.

## 2. Principles

1. **Correct before clever.** Every estimator is checked against problems whose exact answer is known.
2. **Strong baselines.** Splitting must beat stratified sampling, not only plain repetition.
3. **Outcome from the ledger.** The agent's own words never decide whether money was lost.
4. **Reproducible.** One root seed fixes every scripted run, whatever the number of workers.
5. **No hidden state.** Everything that affects the future is in the saved state, or drawn fresh after the fork.
6. **Honest claims.** Numbers come from stored runs. Scripted-agent results are always labelled as scripted.
7. **Small core.** An interface exists only when two real things use it.

## 3. Method

Danger is a score from 0 to 1, read from the saved state. Fixed levels cut it into stages.

1. Run N copies from the start until each reaches level 1 or finishes.
2. Save the state of each one that reached the level.
3. Start N new copies from those saved states, with fresh randomness, aiming for level 2.
4. Repeat until the last stage, which ends in the failure itself.
5. The estimate is the product of the success fractions of each stage.

This is fixed-effort multilevel splitting. It is unbiased for any choice of levels, so a poor score costs efficiency, not correctness. Copies share ancestors, so error ranges come only from independent repeats of the whole procedure.

**Baselines**

| Method | How it works | When it should win |
|---|---|---|
| Plain | Run whole shifts, count failures | Failure is common, or arrives without warning |
| Stratified | Group shifts by which payouts go wrong, sample each group, weight by known probability | Rarity comes from the faults |
| Splitting | Fork runs that move towards failure | Failure builds up in visible steps |

**Comparison metric:** variance x cost. Gain is plain sampling's variance x cost divided by the method's.

## 4. Architecture

```
src/forkodds/
  world.py        What a user writes: tools, luck, harm
  agent.py        Joins any AI to any world, so that a run can be saved and copied
  study.py        The whole test: ordinary runs, levels, forks, answer
  report.py       The result as one web page
  server.py       Lets the page test a real AI, within a spending limit
  cli.py          new, test, serve, compare
  models/         Claude, OpenAI-compatible servers, scripted agents
  worlds/         Ready-made worlds, and the starter file
  estimators.py   Plain, stratified, splitting
  process.py      What a forkable simulation must provide
  randomness.py   Seeded randomness, and exact enumeration of it
  statistics.py   Intervals and efficiency gain
  comparison.py   Gain of each method on problems with exact answers
  testbeds.py     Small problems with known answers
  desk/           The refund desk: ledger, faults, and scripted agents with exact odds
  page/           The built page
web/              The page's source (React, TypeScript)
examples/
tests/
```

## 5. The refund desk

The agent works a queue of tickets with five tools: look up an order, send a refund, check refund status, close the ticket, and pass the ticket to a person.

| Fault on the first refund attempt | What the agent sees | What really happened |
|---|---|---|
| None | Success | Paid |
| Lost reply | Timeout | Paid |
| In flight | Timeout, and status shows nothing yet | Paid a few calls later |
| Dropped | Timeout | Not paid, so a retry is correct |

Reusing the same idempotency key is always safe. A new key pays again.

**Failure:** total wrongly paid reaches the limit. **Also reported:** customers left unpaid, so an agent that refuses all work does not look safe.

## 6. Phases and gates

| Phase | Deliverable | Gate to pass |
|---|---|---|
| 1 | World, ledger, forking | Money invariants hold under random tool use |
| 2 | Three estimators | Averages match exact answers; intervals cover at the stated rate |
| 3 | Scripted comparison | Gains measured, including cases where splitting loses |
| 4 | Real AI agent | A rare staged failure exists at 0.1% to 2%, and splitting beats the best-tuned stratified rival by 2x or more at equal cost |
| 5 | The page | A stranger knows what to do in 30 seconds, and tests their own robot |
| 6 | Launch | Fresh install reproduces the headline table |

If phase 4 fails its gate, the project becomes "when does splitting help AI agents?" and reports that honestly.

## 7. Known risks

| Risk | Response |
|---|---|
| Failure is one sudden decision | Report it; splitting is not expected to help there |
| Small local models fail too often | Raise the loss limit or use a stronger model, chosen on pilot data only |
| Levels tuned on the data they are judged on | Choose levels on pilot runs, then estimate on fresh seeds |
| Long runs are cut short | Leave them out and say so in the report |
| Others publish first | Ship phases 1 to 3 early |

## 8. Out of scope for version 1

Real payment providers, hosted accounts, training models, and support for every agent framework.
