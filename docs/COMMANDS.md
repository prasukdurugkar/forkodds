# Every command

Start with `scan`: it reads your code in seconds. After that, most people need three: `init` once, `test` after each change, and `save` when a test finds a disaster. If you like a page better than a terminal, you only need `serve`.

| Command | What it is for |
|---|---|
| [`forkodds scan`](#forkodds-scan) | Find code that lets an AI do something twice |
| [`forkodds init`](#forkodds-init) | Set up a test for your agent |
| [`forkodds test`](#forkodds-test) | Test an agent and write a report |
| [`forkodds serve`](#forkodds-serve) | Do the same on a page in your browser |
| [`forkodds save`](#forkodds-save) | Keep the disasters that a test found, and play them again in every later test |
| [`forkodds compare`](#forkodds-compare) | Compare two reports |
| [`forkodds learn`](#forkodds-learn) | Count in your own logs how often your tools fail |
| [`forkodds new`](#forkodds-new) | Start a pretend system in Python, when settings aren't enough |
| [`forkodds guard`](#forkodds-guard) | Keep your real agent from paying twice |
| [`forkodds team`](#forkodds-team) | Run the dashboard that a team shares |
| [`forkodds mcp`](#forkodds-mcp) | Let an AI assistant run tests |
| [`forkodds validate`](#forkodds-validate) | Check the method against exact answers |

`forkodds --help` lists the commands, and `forkodds test --help` the options of one. `forkodds --version` says which version you have. `python -m forkodds` does the same as `forkodds`.

Something went wrong? Look the message up in [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## forkodds scan

Reads your code and points at the lines that let an AI pay, order or book twice. Starts nothing, and needs no key. [What it finds](SCAN.md)

```text
forkodds scan [PLACE] [--all] [--json] [--sarif FILE] [--markdown FILE] [--report-only]
```

| Option | Meaning |
|---|---|
| `place` | A folder or a file. Without it, the folder you are in. |
| `--all` | Also show what is only worth a look, and every tool that changes something |
| `--json` | Print the result for other programs |
| `--sarif` | Write it for GitHub's code scanning and for editors |
| `--markdown` | Add a summary to the end of a file, such as `$GITHUB_STEP_SUMMARY` |
| `--report-only` | Always end with 0, so that a build goes on |

It ends with 1 if there is something to fix, with 0 if not, and with 3 if it found no code, or none that it could read.

## forkodds init

Writes a first settings file, `forkodds.toml`. It never overwrites one.

```text
forkodds init [--for SYSTEM [--tickets] | --tools FILE | --example NAME] [--file FILE]
```

```bash
forkodds init --for stripe               # a pretend Stripe, ready to use
forkodds init --tools tools.json         # your own tools, from the list your agent already has
forkodds init --example langgraph        # a small agent that works, in a new folder
```

| Option | What it does | Default |
|---|---|---|
| `--for` | Uses a pretend system that is ready: `razorpay`, `stripe`, `razorpay-payouts`, `shopify`, `woocommerce` or `cal-com`. It brings its own tools, so leave out `--tools` | None |
| `--tickets` | The agent also answers support tickets, and decides what to refund. Needs `--for stripe` or `--for razorpay`. See [SUPPORT.md](SUPPORT.md) | Off |
| `--tools` | Your agent's tool list, as a JSON file in the form of OpenAI, Anthropic, MCP or OpenAPI. ForkOdds guesses what each tool does, and marks with `CHECK` what you have to look at | None |
| `--example` | Copies a small agent with its settings: `stripe`, `razorpay`, `langgraph`, `openai-agents` or `vercel-ai`. The folder is called `forkodds-example-` and the name. The other options are then ignored | None |
| `--file` | Where to write the settings. The name must end with `.toml` | `forkodds.toml` |

Without any option you get an example of an AI that pays refunds, in three files: `forkodds.toml`, `tools.json` and `instructions.txt`. It needs a real AI. The free pretend AI doesn't know this job.

## forkodds test

Tests an agent, prints the odds and writes a report. This is the command for your [build system](CI.md) too.

```text
forkodds test [WORLD] [options]
```

```bash
forkodds test refunds --ai pretend                              # free, and needs no settings file
forkodds test --stress --runs 20 --repeats 0                    # a first look at your own agent
forkodds test --compare-with main --at-most 1/1000 --send       # for a build system
```

**What to test**

| Option | What it does | Default |
|---|---|---|
| `world` | A settings file (its name ends with `.toml`), your own world in Python (`my_world.py`, or `my_world.py:Name` if the file has several), or a ready-made job: `refunds`, `refunds-no-reference`, `cloud-cleanup`, `razorpay`, `stripe`, `razorpay-payouts`, `shopify`, `woocommerce`, `cal-com` or `support` | `forkodds.toml` in this folder |
| `--ai` | Which AI to test: a Claude model, your own function such as `my_agent.py:answer`, or `pretend` for the free one. It is used instead of everything under `[agent]`, so your own program isn't started | What `[agent]` says, or else `claude-haiku-5-5` |
| `--url` | The address of an OpenAI-compatible server, for the model that `--ai` names | None |
| `--instructions` | A text file to use as the AI's instructions. Not for the pretend AI, and not for an agent that runs as its own program | What the settings name |
| `--effort` | How much Claude thinks: `low`, `medium`, `high`, `xhigh` or `max` | `low` |
| `--temperature` | How much the answers of a model at `--url` vary. Claude doesn't use it | 0.7 |
| `--stress` | 1 in 4 of the calls that change something get no answer, and all of those go through late. A few runs then show how your agent copes, but not how often it goes wrong in real life. Only for the ready-made payment, order and booking jobs | Off |
| `--without-guard` | Leaves out the `[guard]` part of the settings, to see what your agent does [without it](GUARD.md#test-it-together-with-your-agent) | Off |

The pretend AI knows `refunds`, `refunds-no-reference`, the ready-made payment, order and booking jobs, and `support`. It doesn't know your own tools.

**How much to test**

These win over [`[test]` in the settings file](SETTINGS.md#test). The default is what the file says, or else this:

| Option | What it does | Default |
|---|---|---|
| `--runs` | Ordinary runs | 100 |
| `--forks` | Forked runs in each stage. At least 10 | 100 |
| `--repeats` | How many separate estimates to make by forking. At least 5. With 0, ForkOdds only counts disasters in ordinary runs | 10 |
| `--at-most` | The odds you accept, such as `1/1000` or `0.001`. The test then passes, fails or proves nothing. See [exit codes](#exit-codes) | Only measures |
| `--failure-runs` | How often each [saved failure](CI.md#save-what-you-find) is played again | 10 |
| `--runs-a-day` | How often your agent runs in real life. It only changes the sentence that says how soon a disaster would happen | 100 |
| `--seed` | A number that decides the pretend luck | 1 |
| `--workers` | Runs at the same time | Chosen for you, 4 to 16 |

**What it may cost**

| Option | What it does | Default |
|---|---|---|
| `--max-dollars` | No AI request is sent once this much is spent. Needs an AI whose price ForkOdds knows: a Claude model, or an agent with `prices` in the settings | What the file says, or else 1 |
| `--max-tokens` | The same in tokens, for an AI whose price isn't known | What the file says, or else no limit |

> [!WARNING]
> If the price isn't known and you set no `max_tokens`, there is no limit. The test then says `Warning: no spending limit is set.`

**What happens with the result**

| Option | What it does | Default |
|---|---|---|
| `--report` | Where to save the page. The numbers go next to it, in a `.json` file with the same name | A new file in `forkodds-reports` |
| `--junit` | Also writes results that build systems read | None |
| `--markdown` | Also writes a short summary for a pull request | None |
| `--compare-with` | An earlier report (`.json`), or the name of a branch on the [team dashboard](TEAM.md). The test fails if your agent got clearly worse | None |
| `--send` | Sends the result to the team dashboard. The access is checked before the test starts | Off |

## forkodds serve

Opens a page on your own computer. It finds your agent, says what is still missing, tests it, and shows how to fix what went wrong. You can also change a prompt there and test it.

```text
forkodds serve [WORLD] [options]
```

```bash
forkodds serve                           # in your agent's folder
forkodds serve --max-dollars 3           # spend more, with your Claude key set
forkodds serve --port 8400
```

Open the address it prints. It ends with a secret, because the page can start a program on your computer. Don't share it.

Without a Claude key the page works too. The refund desk on it then uses the pretend AI.

| Option | What it does | Default |
|---|---|---|
| `world` | A ready-made job, or your own world in Python, to test on the page. A settings file isn't possible here: use `forkodds test` | The ready-made jobs |
| `--port` | The page's port | 8317 |
| `--reports` | The folder for reports | `forkodds-reports` |
| `--ai` | The AI for the jobs on the page, as in `forkodds test`. With `pretend`, only the refund desk is there. Your own agent keeps its own AI | `claude-haiku-5-5`. A plain `forkodds serve` without a Claude key uses `pretend` |
| `--url` | The address of an OpenAI-compatible server for that AI | None |
| `--effort` | How much Claude thinks | `low` |
| `--temperature` | How much the answers of a model at `--url` vary | 0.7 |
| `--max-dollars` | What the jobs on the page may cost together, and once more the same for tests of your own agent. It counts until you stop the page. It only works with a Claude model, so it needs your Claude key | 1 |
| `--max-tokens` | The limit for a model at `--url`. For your own agent, the page uses `max_tokens` from its settings, or else 1,000,000 for each test, if the price isn't known | No limit |
| `--workers` | Runs at the same time, for the jobs on the page | Chosen for you |

## forkodds save

Keeps the bad luck of each disaster in a report. From then on, `forkodds test` plays it again every time, and fails if it still ends in the disaster. [More about saved failures](CI.md#save-what-you-find)

```text
forkodds save REPORT.json [--folder FOLDER]
forkodds save --from-guard DATA [--folder FOLDER]
```

```bash
forkodds save forkodds-reports/my-report.json
forkodds save --from-guard forkodds-team          # what the guard saw in real life
```

| Option | What it does | Default |
|---|---|---|
| `report` | The `.json` file next to a report. Give this or `--from-guard`, not both | None |
| `--from-guard` | The guard's `--data` folder. Makes tests from refunds that an agent asked for twice, with made-up ids, and adds a pretend case for each to `forkodds.toml`. See [GUARD.md](GUARD.md#turn-what-it-saw-into-tests) | None |
| `--folder` | Where to keep them. `forkodds test` only looks in folders with the usual name, in this folder and next to the settings file | `forkodds-failures` |

## forkodds compare

Says whether the second report is better or worse than the first, or whether there is no clear change. It runs no test.

```text
forkodds compare BEFORE.json AFTER.json
```

```bash
forkodds compare forkodds-reports/monday.json forkodds-reports/tuesday.json
```

To test and compare in one step, use `forkodds test --compare-with BEFORE.json`.

| Argument | What it is |
|---|---|
| `before` | The `.json` file of the earlier report |
| `after` | The `.json` file of the later one |

It ends with code 1 if the agent got clearly worse, and otherwise with 0. [What counts as worse](CI.md#is-it-worse)

## forkodds learn

Counts how often each tool really times out or fails, and whether your agent sends the same call again. It only reads the file.

```text
forkodds learn LOGS [--tool-field NAME] [--error-field NAME] [--save FILE]
```

```bash
forkodds learn logs.jsonl
forkodds learn calls.jsonl --tool-field function --error-field status
```

| Option | What it does | Default |
|---|---|---|
| `logs` | OpenTelemetry traces, or plain logs with one JSON object on each line. [What they have to look like](SETTINGS.md#real-failure-rates) | You have to give it |
| `--tool-field` | The field that holds the tool's name, in plain logs | `tool` |
| `--error-field` | The field that says what went wrong, in plain logs | `error` |
| `--save` | Where to save the rates | `forkodds-rates.toml` |

To use the file, put `rates = "forkodds-rates.toml"` under `[job]`. If there is a `forkodds.toml` in the folder, only the tools that it lists are saved.

> [!NOTE]
> The ready-made systems, such as `world = "stripe"`, don't use this file, so none is saved. The command prints the `no_answer` line to write under [`[payments]`](PAYMENTS.md#use-your-own-numbers).

## forkodds new

Writes a pretend system in Python that already works. Change it until it is like yours. Use this only when [settings](SETTINGS.md) can't describe your system.

```text
forkodds new FILE
```

```bash
forkodds new my_world.py
forkodds test my_world.py --ai my_world.py:pretend_ai      # free
```

| Argument | What it is |
|---|---|
| `file` | The new file. It gets the ending `.py`. A file that is already there isn't overwritten |

[The parts of such a file](SETTINGS.md#a-world-in-python)

## forkodds guard

Stands between your agent and the real Stripe, Razorpay or Shopify, so that no refund or payout goes out twice. [How it works](GUARD.md)

```text
forkodds guard [SETTINGS] [options]
forkodds guard --demo [COMPANY] [--port PORT]
```

```bash
forkodds guard --demo                    # with a pretend Razorpay: no key, no money
forkodds guard --demo shopify
forkodds guard                           # the real one, with [guard] in forkodds.toml
```

| Option | What it does | Default |
|---|---|---|
| `settings` | The file with your [`[guard]` rules](GUARD.md#set-it-up) | `forkodds.toml` |
| `--demo` | Tries it with a pretend company: `razorpay`, `stripe`, `razorpay-payouts` or `shopify`. Only `--port` works together with it, and nothing is kept | Off. Without a name, `razorpay` |
| `--data` | The folder where it keeps what went out, who agreed, and the accounts | `forkodds-team` |
| `--host` | Which address it listens on. `0.0.0.0` lets other computers in | `127.0.0.1`, only this computer |
| `--port` | The port | 8318 |
| `--https` | Say that people reach it over https, through a server of yours in front of it. Read [this](TEAM.md#start-it) first | Off |

The guard brings the team dashboard with it, so you don't start both for the same data.

## forkodds team

Runs the dashboard where a team sees all results. [How to set it up](TEAM.md)

```text
forkodds team [options]
```

```bash
forkodds team
forkodds team --back-up copy.db          # works while the dashboard runs
forkodds team --new-link anna@example.com
```

| Option | What it does | Default |
|---|---|---|
| `--data` | The folder where it keeps everything | `forkodds-team` |
| `--host` | Which address it listens on. `0.0.0.0` lets other computers in | `127.0.0.1`, only this computer |
| `--port` | The port | 8318 |
| `--https` | Say that people reach it over https, through a server of yours in front of it. Read [this](TEAM.md#start-it) first | Off |
| `--back-up` | Copies all data to a new file, and ends | None |
| `--restore` | Puts such a copy back, and ends. Stop the dashboard first. What was there before is kept in the same folder | None |
| `--new-link` | Prints a link with which this person can choose a new password, and ends | None |

## forkodds mcp

Lets an AI assistant such as Claude Code, Codex or Gemini CLI set up, run and read tests. The assistant starts this command itself. If you run it in a terminal, it prints how to connect one. [More about it](MCP.md)

```text
forkodds mcp [--folder FOLDER] [--max-dollars DOLLARS]
```

```bash
forkodds mcp                                                      # prints how to connect
claude mcp add forkodds -- forkodds mcp
claude mcp add forkodds -- forkodds mcp --max-dollars 2
```

| Option | What it does | Default |
|---|---|---|
| `--folder` | The project. The assistant can't use ForkOdds outside of it | The folder it is started in. In Claude Code, the open project |
| `--max-dollars` | What all tests of one session may cost together | 5 |

## forkodds validate

Checks ForkOdds itself: it runs its method on problems whose exact odds are known, and compares it with simpler methods. It uses scripted agents, so it is free. It takes several minutes, and uses most of your processor. You don't need it to test an agent. [What the table means](../README.md#does-it-work-better-than-simpler-methods)

```text
forkodds validate [--repeats N] [--workers N] [--seed N]
```

```bash
forkodds validate
forkodds validate --repeats 40           # quicker, only to see that it works
```

| Option | What it does | Default |
|---|---|---|
| `--repeats` | How often each problem is solved. At least 2. Some problems are solved fewer times. With under 100, the comparison with other methods can be far off | 400 |
| `--workers` | How many processes work at the same time | Two fewer than your processor has threads |
| `--seed` | A number that decides the pretend luck | 1 |

## Environment variables

Set these where you start ForkOdds. Keys belong here, and never in a file that you commit.

**Keys for a real AI**

| Variable | What it does |
|---|---|
| `FORKODDS_CLAUDE_KEY` | Your Claude key. Used when ForkOdds tests a Claude model, and for the Claude requests of your own agent. [How to set it](../README.md#your-claude-key) |
| `FORKODDS_SERVER_KEY` | The key for OpenAI and OpenAI-compatible servers: the one at `--url`, and the one that your own agent uses |

ForkOdds has its own names, so that it never uses a key that you set for something else. If your own agent sends a key and the ForkOdds one isn't set, the agent's key is used for its requests.

**Your own agent**

| Variable | What it does |
|---|---|
| `FORKODDS_PYTHON` | The full path of the Python that starts your agent, when `start` begins with `python`. Without it: the one of the active environment, or else the one in your project's `.venv` or `venv`, or else the one that runs ForkOdds |
| `FORKODDS_WEBHOOK_SECRET` | Sent as a bearer token to an agent that you reach through `webhook` |

> [!WARNING]
> ForkOdds keeps its own keys and tokens away from an agent that it starts. It hands on everything else in your environment, a real `STRIPE_API_KEY` too. [Take real keys out first](AGENTS.md#keep-the-test-away-from-your-real-systems).

ForkOdds also sets some variables for your agent in each run. You read these, and don't set them:

| Variable | What it holds |
|---|---|
| `FORKODDS_TASK` | The task, which also comes on standard input |
| `FORKODDS_TOOLS_URL`, `FORKODDS_API_URL`, `FORKODDS_MCP_URL` | The addresses for [tool calls](AGENTS.md#how-your-agent-calls-its-tools) |
| `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` | The addresses for AI requests |

**Build systems and the team dashboard**

| Variable | What it does |
|---|---|
| `FORKODDS_TEAM_URL` | The address of the dashboard. It wins over `url` under `[team]` |
| `FORKODDS_TEAM_TOKEN` | A token from the dashboard's **Tokens** page |
| `FORKODDS_BRANCH`, `FORKODDS_COMMIT` | What is being tested. You only need them outside of GitHub, GitLab and git folders |

On GitHub, the summary of a test is also added to the page of the run. You don't have to set anything for that.

**The guard**

| Variable | What it does |
|---|---|
| `STRIPE_API_KEY` | Your Stripe key |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Your Razorpay key, for refunds and for payouts |
| `SHOPIFY_CLIENT_ID`, `SHOPIFY_CLIENT_SECRET` | The key of a newer Shopify app |
| `SHOPIFY_ACCESS_TOKEN` | The key of an older Shopify app. It wins if both are set |
| The name that you write as `tell` | The web address of a chat that gets a message when a person is needed |

[Which rights these keys need](GUARD.md#set-it-up). With Docker, `FORKODDS_ADDRESS` in the file `.env` is the [address of your dashboard](TEAM.md#start-it).

## Files it writes

Commit what describes the test. Leave out what a test produces.

| File | Written by | Commit it? |
|---|---|---|
| `forkodds.toml` | `init`, or the page of `serve` | Yes |
| `tools.json`, `instructions.txt` | `init` | Yes |
| `my_world.py` | `new` | Yes |
| `forkodds-rates.toml` | `learn` | Yes. It holds the names of your tools and how often they fail |
| `forkodds-failures/` | `save` | Yes. Then every test plays them, on every computer |
| `forkodds-example-.../` | `init --example`, or the page | As you like. It is only an example |
| `forkodds-reports/` | `test`, `serve` and the assistant | No. Reports hold your agent's instructions and its conversations |
| What you name with `--junit` and `--markdown` | `test` | No |
| `forkodds-team/` | `team` and `guard` | **Never.** It holds accounts, results, and the guard's list of refunds |

So put this into your `.gitignore`:

```text
forkodds-reports/
forkodds-team/
.env
```

`forkodds-reports` is made in the folder where you run the command, and not next to the settings file.

## Exit codes

`forkodds test` ends with one of these:

| Code | Meaning |
|---|---|
| 0 | Passed, or nothing was set to pass or fail |
| 1 | Failed: over your limit, clearly worse than the report in `--compare-with`, or a saved failure happened again |
| 2 | Not proven: the test was too small, the agent left too much work undone, or a saved failure couldn't be checked |
| 3 | The test couldn't run, the agent did no work in it, or you stopped it with Ctrl+C |

Without `--at-most` or `at_most`, a test that only finds bad odds ends with 0. Set a limit if it should stop a build. [More for build systems](CI.md)

`forkodds compare` ends with 1 if the agent got worse. All commands end with 3 when something is wrong with what you typed or with your settings. The message says what.
