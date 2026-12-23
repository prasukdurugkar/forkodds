# How it is built

This guide is for engineers who want to understand or change the code. You don't need it to use ForkOdds.

ForkOdds is a Python package with three jobs. It **tests** an agent in a pretend world and works out the odds of a disaster. It **guards** real refunds with a proxy. It **shows** results on a page, in a report and in a team dashboard. The test is the largest part, and most of this guide is about it.

- [The parts](#the-parts)
- [The path of one test](#the-path-of-one-test)
- [How a run is forked](#how-a-run-is-forked)
- [How an agent program talks to the gateway](#how-an-agent-program-talks-to-the-gateway)
- [How the guard stays safe when it crashes](#how-the-guard-stays-safe-when-it-crashes)
- [How the dashboard stores data](#how-the-dashboard-stores-data)
- [The web pages](#the-web-pages)
- [The tests](#the-tests)
- [Hard problems, and how each was solved](#hard-problems-and-how-each-was-solved)
- [Where to change what](#where-to-change-what)

## The parts

```text
 command line     local page      AI assistant
   cli.py         server.py       assistant.py
      |               |                |
      +---------------+----------------+
                      |
                 project.py          settings become objects
                      |
                  study.py           the whole test
                 /        \
     estimators.py         agent.py / live.py     plays runs
     statistics.py          |             |
     odds and ranges     world.py     gateway.py
                         pretend      the address that
                         systems      your program calls
                      |
          report.py, ci.py, team/client.py        the answer
```

It is one process with threads. A run waits for the AI most of the time, so threads are enough.

It needs Python 3.11 or newer, and seven packages: `anthropic`, `graphql-core`, `httpx`, `numpy`, `scipy`, `starlette` and `uvicorn`.

### Every file in `src/forkodds`

**Commands and settings**

| File | What it does |
|---|---|
| `cli.py` | All commands, and their exit codes |
| `project.py` | Turns settings and options into a world, an agent and a plan |
| `settings.py` | Reads TOML, and explains mistakes in it |
| `scenario.py` | Makes a world from a settings file, without Python code |
| `toolfiles.py` | Reads tool lists: OpenAI, Anthropic, MCP and OpenAPI |
| `wizard.py` | `forkodds init` |
| `files.py` | Loads a user's Python file |
| `learn.py` | `forkodds learn`: logs become failure rates |
| `myagent.py` | Finds an agent in a folder, and problems in its code |
| `words.py` | How numbers and odds are written |

**The method**

| File | What it does |
|---|---|
| `study.py` | Runs a whole test, and holds the `Report` |
| `process.py` | What a method needs from a problem: `start`, `step`, `fork` and so on |
| `estimators.py` | Ordinary runs, stratified runs, splitting, and the choice of levels |
| `statistics.py` | Error ranges |
| `randomness.py` | All luck comes from here, and can be recorded |
| `testbeds.py`, `desk/` | Small problems with exact answers, to check the method |
| `comparison.py` | `forkodds validate` |
| `versions.py` | `forkodds compare`: is the new version worse? |

**Agents and worlds**

| File | What it does |
|---|---|
| `world.py` | The base class of every pretend system |
| `worlds/` | The ready-made ones: `cloud`, `refunds`, `payments/`, `support/` |
| `agent.py` | ForkOdds' own conversation loop, and the check that a run can be repeated |
| `live.py` | Runs a separate program, a web address or a function as the agent |
| `gateway.py` | The web server that such an agent talks to |
| `watch.py` | Notices tool calls that went somewhere else |
| `models/` | Claude, other AIs, the pretend AI, and the pace of requests |
| `failures.py` | Saves bad luck, and plays it again |
| `advice.py` | Finds the cause in the steps, and names the fix |

**Results, guard and team**

| File | What it does |
|---|---|
| `report.py`, `assets/` | The HTML report |
| `ci.py` | JUnit, Markdown and the GitHub summary |
| `server.py` | The local page of `forkodds serve` |
| `mcp.py`, `assistant.py` | The MCP protocol, and what an AI assistant can do with it |
| `guard/` | The guard. `service.py` talks to the internet, `ledger.py` keeps the list, `companies.py` and `shopify.py` know the companies, `rehearsal.py` is for tests |
| `team/` | The dashboard: `store.py`, `server.py`, `client.py` |
| `page/` | The built web pages. Don't edit them by hand |

## The path of one test

What happens after you type `forkodds test`:

1. **Read.** `cli.py` calls `project.py`, which reads `forkodds.toml` and makes the world and the agent. A mistake in the file stops here, with exit code 3.
2. **Play saved failures.** Each file in `forkodds-failures` is played 10 times with the same bad luck.
3. **Play one run alone.** It shows whether the agent works at all. For a separate program, ForkOdds also starts it a second time and checks that it can be brought back.
4. **Play the ordinary runs**, several at a time. Each is checked: its tool calls are played again with the same luck and must give the same results. If the agent did nothing in the first 10 runs, the test stops.
5. **Were there 10 disasters or more?** Then counting is good enough, and the forking is left out.
6. **Raise the failure rate** for the forked runs, to about 2 failures in a run. Each run keeps a weight that corrects for this.
7. **Choose the levels.** A small pilot test with up to 40 forks in a stage finds good points at which to fork.
8. **Fork.** Each repeat is a complete estimate of its own, 10 by default. [The method](METHOD.md) explains the steps.
9. **Work out the odds and the range** from the repeats. The range is widened or replaced where the forks prove too little.
10. **Explain.** `advice.py` looks at the steps of the bad runs. If it knows the cause, it adds the fix. If not, it says nothing.
11. **Write.** The report as HTML and JSON, then the files for a build system, then the team dashboard if you asked for it. The exit code says how it ended.

**The money.** Ordinary runs may use half of the limit. The forks are then planned so that they need about 80% of what is left. If that is too little, only the ordinary runs count, and the report says so.

## How a run is forked

To fork a run means to have a second one that is in the same state, and then goes its own way. ForkOdds does it in two ways.

### ForkOdds runs the conversation

With `ai = "..."` or a function that gives the next message, ForkOdds holds everything: the list of messages, and the world. A fork is a copy of both. `World.fork` copies everything that you store on `self`.

### Your own program runs

Nobody can copy a running program with its variables and open connections. So ForkOdds records and replays:

```text
 first run     start --AI--tool--AI--tool--AI--> goes on
                       |    |    |    |    ^
                       v    v    v    v    |
 the tape             [ every answer it got ]
                       |    |    |    |
                       v    v    v    v
 fork          start --AI--tool--AI--tool--AI--> new answers
               the same answers, for free  | from here on
```

1. While a run plays, `live.py` writes down each request and each answer: the tape.
2. To fork, it copies the tape and the world. Nothing is started yet.
3. When the fork has to go on, ForkOdds starts your program from the beginning. It gives it the answers from the tape. The AI isn't asked again, so this costs nothing.
4. Each new request is compared with the one on the tape. It has to be the same.
5. At the end of the tape, the answers are new ones, and the fork goes its own way.

A fork always starts where the program waits for an answer of the AI.

**What may differ.** Dates and times, `metadata`, `user`, marks for the AI's cache, and the order of tool results that came back in parallel. A random key that your code makes is followed: ForkOdds learns which new one stands for which old one. Anything else that differs means that the program does something random, and it can't be forked. The test then uses ordinary runs only, and says why.

**If a program breaks down on the way back**, for example because the computer is busy, it is started again after 1, 5 and 30 seconds.

## How an agent program talks to the gateway

The gateway is one web server for all runs. Each run has an address with a random part:

```text
 your agent                gateway                     goes to
 ----------                -------                     -------
 AI request     -->  /run/<token>/v1/messages     -->  the real AI
                     /run/<token>/v1/chat/completions
                     /run/<token>/v1/responses

 tool call      -->  /run/<token>/api/...         -->  the world
                     /run/<token>/tools/<name>
                     /run/<token>/mcp
```

- **Calls are put in a queue.** The web server's threads only take requests in. `live.py` decides them one after the other, so that the order is known and can be repeated.
- **Some libraries take only a host**, such as Stripe's for Node. Then the token is in the made-up API key, and the gateway finds the run by it.
- **"No answer" looks like the real thing.** For the address of a company, the gateway cuts the connection. On the plain `/tools` addresses, it answers with status 504.
- **Streaming.** ForkOdds asks the AI for a whole answer. If your agent wanted a stream, the gateway turns the answer into one.
- **When a run is over**, its address answers with 410. Libraries don't repeat that, so a program that was left over stops soon.
- **OpenAPI.** With an `openapi` file, the gateway answers on the routes of your own backend.

`watch.py` reads along. When the AI asked for a tool and no call arrived, the call may have gone to a real system. The test then stops, but the call was already made.

## How the guard stays safe when it crashes

The danger is a crash between "sent" and "written down". Then nobody would know that money moved. So the order is the other way round:

```text
 ask --> write "sending" --> send --> write "done" or "refused"
             |                 |
             |                 +--> no answer: write "unknown",
             |                      then look it up
             +--> a crash after this point leaves "sending" behind,
                  and the guard finds out after a restart
```

- **Written before it is sent.** The list is a SQLite file, in a mode that waits until the disk has it.
- **The key can be made again.** It is a fingerprint of the account, the payment, the amount and the number of this refund on that payment. Even a guard that lost its data makes the same key, and the company sees a repeat.
- **One at a time.** Two requests for the same payment wait for each other. The database refuses the same entry twice, even from two guards that share the file.
- **The company's list wins** over the guard's own memory. If a refund shows up there, it counts.
- **It keeps looking.** Every 30 seconds it checks what isn't clear. It sends again only with the same key, and only while the company still remembers it. After that, a person decides.
- **It finishes what it started**, also when the agent hangs up in the middle.
- **If it can't write or can't look, it doesn't pay.** It answers with an error.

Each entry has one of seven states: `waiting`, `sending`, `unknown`, `unclear`, `done`, `refused` or `denied`.

**The log** can't be changed without notice by accident. Each line holds a fingerprint of the line before, and the end is sealed too. Somebody who knows the method and can write to the file could make a new one.

**In a test**, `guard/rehearsal.py` runs the same guard code in front of the pretend company. Only the clock and the pauses are pretend.

[What the guard does for its users](GUARD.md)

## How the dashboard stores data

One SQLite file, `forkodds.db`, in the folder `forkodds-team`. There is no other database to install.

| Table | What is in it |
|---|---|
| `people`, `invites`, `sessions`, `tokens` | Who may do what. Passwords and tokens only as fingerprints |
| `results` | Each report as JSON, with a few facts next to it for the lists |
| `history` | Who did what, for admins |
| `agents`, `refunds`, `guard_switch`, `guard_log`, `guard_log_end` | The guard |

- `team/store.py` is the only file with SQL for the dashboard, and `guard/ledger.py` the only one for the guard.
- What arrives is checked field by field, because a report can come from any computer with a token. The HTML is made on the dashboard from the JSON, and nobody can upload a page.
- `forkodds team --back-up FILE` uses SQLite's own way to copy a file that is in use.

SQLite allows one writer at a time. That fits one team on one server. It doesn't fit many servers with one shared list.

## The web pages

The folder `web/` holds two pages made with React, TypeScript and Vite:

| Page | What it is |
|---|---|
| `index.html` | The page of `forkodds serve` |
| `team.html` | The team dashboard |

- They are built into `src/forkodds/page` and committed, so that users need no Node.js. The build system checks that they are up to date.
- **The refund desk also runs in the browser.** It was written a second time in TypeScript, with its scripted robot, and runs in a worker. Tests compare it with the exact answers from Python.
- The report isn't part of this. `report.py` makes it as one HTML file that needs nothing from outside.

The folder `site/` is [the website](https://prasukdurugkar.github.io/forkodds/), made with Next.js. It isn't in the package.

- **It has no server and no database.** `pnpm --dir site build` writes plain files, and GitHub Pages serves them.
- **The guides on it are the files in `docs/`.** Change one there, and the website follows with the next push to `main`.
- **Its playground uses the simulation from `web/`**, so there is only one copy of it.
- The build fails if a link inside the website leads nowhere.

## The tests

Set it up once, then run what you need:

```powershell
git clone https://github.com/prasukdurugkar/forkodds
cd forkodds
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

| Command | What it checks |
|---|---|
| `pytest -m "not slow"` | The quick tests |
| `pytest` | All of them |
| `mypy` | Types, in strict mode |
| `ruff check .` | Style |
| `pnpm --dir web install`, then `pnpm --dir web test` | The web pages. Needs Node.js 22 or newer |
| `pnpm --dir web build` | Builds the pages into the package |

No test needs an API key or costs money. A small fake AI in `tests/fake_ai.py` takes the place of a real one.

What they look at:

- **The method** against exact answers: the odds, the ranges, and that forking doesn't shift the result.
- **Record and replay**, with real programs that are started and brought back.
- **The pretend companies**: keys, limits, slow refunds and refused requests.
- **The guard** with crashes at bad moments, two guards at once, and refunds in random order.
- **Traps** that once gave a wrong answer, so that they don't come back.

`tests/measure_ranges.py` isn't a test. It counts how often the ranges hold the true answer, and takes about 25 minutes. Run it if you change the statistics.

Every change is tested on Windows and Ubuntu, with Python 3.11 and 3.14. A Mac follows once a week.

## Hard problems, and how each was solved

**A program can't be copied.** Its state is in its memory. Solution: record the answers, start it again, and replay them. The price is one more start for each fork.

**A replay that is a little different gives wrong odds, and nobody notices.** Solution: compare every request, and every tool result. A difference stops the forking, or the test. It is never ignored silently.

**An agent that never fails leaves nothing to fork.** When systems fail 1 in 1,000 times, most runs are dull. Solution: make failures more common while forking, and give each run a weight that corrects the odds. [Rare tool failures](METHOD.md#rare-tool-failures)

**A range can look too good.** If few forks end in a disaster, the forks may have missed a whole way to fail. Solution: the forked upper end counts only with at least 40 forked disasters. Below that, the ordinary runs set it. [Error ranges](METHOD.md#error-ranges)

**An agent that does nothing is perfectly safe.** Solution: each world says when work was left undone. A test in which most runs did nothing gives no verdict, and one with too much left undone can't pass.

**Money that is still on its way.** A pretend company that answers at once hides the most common mistake. Solution: a call without an answer can also go through later. The agent looks, sees nothing, and is wrong.

**Limits of the AI provider.** Many runs at once lead to refusals. Solution: `models/pace.py` halves the number of requests at a time, and then slowly raises it again.

**A test that reaches a real system.** ForkOdds can't lock in a program. Solution in three steps: made-up keys, a look at the code before the start, and `watch.py` during the run. It lowers the risk, and [the guide](AGENTS.md#keep-the-test-away-from-your-real-systems) says what is left to you.

**Two refunds that look the same.** A guard can't know whether the second ₹240 is a repeat or a new claim. Solution: the agent names the claim. Without a claim, the guard goes by payment and amount, and asks a person when that isn't enough. [Which claim a refund is for](GUARD.md#tell-it-which-claim-a-refund-is-for)

## Where to change what

| You want to | Start here |
|---|---|
| Add a pretend payment company | `worlds/payments/`. `stripe.py` is a good model, with its tool list next to it |
| Add a system without a key, such as a shop or a calendar | `worlds/payments/placing.py`, then `woocommerce.py` |
| Know the prices of a new Claude model | `models/claude.py` |
| Explain another cause in the report | `advice.py` and `tests/test_advice.py` |
| Let the guard protect another company | `guard/companies.py` |
| Add a tool for AI assistants | `assistant.py` |
| Add a setting | `project.py` or `scenario.py`, then [SETTINGS.md](SETTINGS.md) |
| Change the statistics | `estimators.py` and `statistics.py`, then run `forkodds validate` |

Keep three rules when you change a world:

1. **All luck goes through** `self.chance`, `self.pick` or `self.fault`. A `random` or a clock breaks forking.
2. **Everything that can change is stored on `self`**, so that it is copied.
3. **`self.note` is for people.** The AI under test never sees it.

[PLAN.md](PLAN.md) holds the first plan. Its part on the architecture is older than the code, so use this guide for that.
