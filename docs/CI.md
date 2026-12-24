# Stopping risky changes

`forkodds test` ends with a code that build systems understand:

| Code | Meaning |
|---|---|
| 0 | Passed, or nothing was set to pass or fail |
| 1 | Failed: over your limit, clearly worse than before, or a saved failure happened again |
| 2 | Not proven: the test was too small to show that the odds are below your limit, the agent left too much work undone, or a saved failure couldn't be checked |
| 3 | The test couldn't run, or the agent did no work in it |

Before any test, [`forkodds scan`](SCAN.md#on-every-pull-request) reads the code. It is free and takes seconds.

## What to run when

| When | What | Why |
|---|---|---|
| On every pull request | `forkodds scan` | Finds code that can pay twice, in seconds and for free |
| On every pull request | A small test compared with main, and saved failures | Finds clear damage in minutes, for cents |
| Every night, or before a release | A large test with `at_most` | Gives the odds with a useful range |

**What a proof costs.** While an agent still fails now and then, forking finds the odds with few runs. Once it never fails, there is nothing to fork, and only ordinary runs can show that it is safe: 368 without a disaster for 1 in 100, 3,688 for 1 in 1,000, and 36,887 for 1 in 10,000. Multiply that by what one run costs before you choose `at_most`.

A small test can't prove rare odds, so leave `at_most` out of the settings and give it at night.

## Save what you find

When a test finds a disaster, keep it:

```
forkodds save forkodds-reports/my-report.json
```

This writes the bad luck of each disaster to `forkodds-failures/`. Commit that folder. From then on every test plays them again, and fails if one still ends in the disaster. The agent may take other steps than before, so a real fix passes. A saved failure is only gone if the agent really did that work. If it skipped the case or broke off, or if you changed settings that the failure depends on, the answer is "unclear", and the test doesn't pass. If you remove the case or the tool, the test stops and names the file.

## Is it worse?

`--compare-with` takes an earlier report, or a branch on the [team dashboard](TEAM.md). Two things are compared: the odds of a disaster, and how many runs did any harm. The second is more common, so it shows damage much sooner. A change counts only if luck alone would show it less than 1 time in 100. Otherwise the answer is "no clear change", which is not the same as "no change". If the agent does less harm but clearly leaves more work undone, the answer is "less harm, but also less work done", which doesn't count as better.

If the branch has no results yet, the test still runs, and its summary says that nothing was compared.

## GitHub

```yaml
name: Agent
on:
  pull_request:
  schedule: [{ cron: "0 2 * * *" }]

env:
  FORKODDS_CLAUDE_KEY: ${{ secrets.FORKODDS_CLAUDE_KEY }}
  FORKODDS_TEAM_URL: ${{ vars.FORKODDS_TEAM_URL }}
  FORKODDS_TEAM_TOKEN: ${{ secrets.FORKODDS_TEAM_TOKEN }}

jobs:
  small:
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: prasukdurugkar/forkodds@main
        with:
          arguments: --runs 60 --repeats 0
          compare-with: main
          send: true
  night:
    if: github.event_name == 'schedule'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: prasukdurugkar/forkodds@main
        with:
          arguments: --at-most 1/1000 --max-dollars 10
          send: true
```

For steady results, replace `main` with the commit you tested. The result appears on the pull request's summary page, and the report is kept as an artifact. If your agent needs its own Python packages or Node.js, install them in a step before. ForkOdds keeps its own packages apart, and starts your agent with the ones from your steps.

GitHub doesn't give secrets to pull requests from forks, so the test can't run for those.

## Other build systems

```
pip install forkodds
forkodds test --junit results.xml --markdown summary.md
```

GitLab, Jenkins, CircleCI, Azure and others read `results.xml`. It has one test for the odds, one for each saved failure, and one for the comparison. If the agent left too much work undone, "Work done" is a failed test of its own. A comparison that couldn't be made is marked as skipped.

The branch and commit are found by themselves on GitHub, on GitLab and in a git folder. Anywhere else, set `FORKODDS_BRANCH` and `FORKODDS_COMMIT`. Without a branch name, `--compare-with main` never finds the result again.
