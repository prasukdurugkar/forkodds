# ForkOdds as a product

What a paying company needs, and what we build for it. [PLAN.md](PLAN.md) covers the method.

## Who it is for

Teams whose AI agent can do something costly and hard to undo: send refunds or payouts, cancel bookings, change orders, issue credit, delete data.

| Person | What they need to know |
|---|---|
| The engineer who owns the agent | Did my change make it worse, and what exactly went wrong? |
| The engineering lead | Can this release go out? |
| The risk or finance owner | How often will this cost us money, and what is the evidence? |

It is not for agents that only answer questions, or where a person approves every action.

## The first week at a customer

1. **Connect, day 1.** They run `forkodds init` in their agent's repository and give it the tool list they already have. They set their agent's AI address to ForkOdds. No agent code is rewritten.
2. **Describe the harm, day 1.** In one settings file they say which tools act, what each action may cost, and what the right outcome is for a few example cases.
3. **Use real failure rates, day 2.** `forkodds learn` reads their logs and fills in how often each tool times out or fails.
4. **First answer, day 2.** `forkodds test` gives the odds, a range, and the conversations that went wrong.
5. **Keep it, day 3.** Each disaster found is saved as a case that runs on every change.
6. **Guard releases, day 4.** Their CI runs ForkOdds. A change that breaks the limit, or is clearly worse than the main branch, is blocked.
7. **Share it, day 5.** The dashboard shows every test, who ran it, and how releases compare.

## What we build

| Part | Done when |
|---|---|
| **Settings file** (`forkodds.toml`) | A team can describe tools, cases and harm without writing Python. Every mistake names the setting to fix |
| **Tool import** | OpenAI, Anthropic, MCP and OpenAPI tool lists all load, and the agent sees the original names and descriptions |
| **Any agent** | An agent that runs its own loop, in any language, can be forked without code changes. If replaying it gives a different request, the test stops and says why |
| **Real failure rates** | Rates come from logs, with their uncertainty. The odds for rare faults match exact answers |
| **Saved cases** | A found disaster can be replayed with the same faults, in seconds |
| **History and comparison** | Two versions can be compared, and "worse" is a statistical statement, not a guess |
| **No false all-clear** | An agent that crashes, refuses or can't reach its tools gets no verdict. One that skips much of its work can't pass. A tool call that goes somewhere else stops the test |
| **Release gate** | Exit codes, a JUnit file and a pull request summary |
| **Team dashboard** | Sign-in, roles, access tokens, and a log of who did what |
| **Self-hosting** | One container. No data leaves the customer's network, except to the AI provider they choose |

## Why it is hard to replace

No software is impossible to copy. These are slow to copy, or costly to give up:

1. **Forking an agent that was not built for it**, by recording and replaying it, with a check that the replay is exact.
2. **Odds that are right.** Each method is tested against agents whose true odds can be calculated.
3. **The customer's own failure rates and cases.** They grow with use and stay on the customer's servers.

## What we do not claim

- A pretend system is a model. The odds are only as good as its cases and failure rates.
- Logs show how often a call timed out. They often do not show whether the action went through, so that split is a setting, and the report says so.
- Passing a test is evidence, not a guarantee.
- Single sign-on, Postgres and hosted accounts are not in this version.
