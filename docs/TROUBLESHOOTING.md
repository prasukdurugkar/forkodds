# When something goes wrong

Search this page for a few words of your message. Names and numbers are left out here and written as `...`.

ForkOdds stops when it can't trust a test, and says why. That ends with code 3. It is never a verdict about your agent. [All exit codes](COMMANDS.md#exit-codes)

| Where you are | |
|---|---|
| [Installing](#installing) | [Results that look wrong](#results-that-look-wrong) |
| [Setting up](#setting-up) | [Spending limits](#spending-limits) |
| [Connecting your agent](#connecting-your-agent) | [The page](#the-page) |
| [Running a test](#running-a-test) | [The guard](#the-guard) |
| [The team dashboard](#the-team-dashboard) | [An AI assistant](#an-ai-assistant) |

> [!WARNING]
> Does your message say **YOUR AGENT MAY HAVE CALLED YOUR REAL SYSTEM**? Don't run the test again yet. Go to [that message](#your-agents-ai-called--but-that-call-never-came-to-forkodds) first.

## Installing

### No matching distribution found for forkodds

This comes from pip, together with `Requires-Python >=3.11`.

**Why:** your Python is older than 3.11.

**What to do:** look with `python --version`. Install a newer Python, and make the environment again with that one: `python -m venv .venv`.

### The term 'forkodds' is not recognized

PowerShell says this. On macOS and Linux it is `forkodds: command not found`.

**Why:** ForkOdds is installed in an environment that isn't active in this terminal.

**What to do:** activate it, in each new terminal:

```powershell
.venv\Scripts\activate          # on macOS and Linux: source .venv/bin/activate
```

If PowerShell then says that `running scripts is disabled on this system`, you don't have to activate anything. Write the path instead:

```powershell
.venv\Scripts\forkodds test refunds --ai pretend
```

## Setting up

### There is no forkodds.toml here

**Why:** `forkodds test` looks for its settings in the folder where you are. You are in another one, or there are none yet.

**What to do:** go to your agent's folder, or name the file: `forkodds test my-agent/forkodds.toml`. To make one, use [`forkodds init`](COMMANDS.md#forkodds-init).

### ... already exists.

**Why:** `forkodds init` and `forkodds new` never overwrite a file.

**What to do:** change the file you have, or delete it first. To keep both, give the new one another name: `forkodds init --for stripe --file stripe.toml`. Then test it with `forkodds test stripe.toml`.

### ... is not a setting. Did you mean ...?

**Why:** a name in your settings file is misspelled, or it stands in the wrong section. ForkOdds stops, because a setting that is quietly ignored would give you wrong odds.

**What to do:** the message lists the names that are known in that section. [SETTINGS.md](SETTINGS.md) says what each does. `... is missing. Is it what you wrote as ...?` means the same.

### ... is missing. Say what the tool does, or add it to job.leave_out

**Why:** your tool list has a tool that has no section in the settings file.

**What to do:** add a `[tools.name]` section that [says what it does](SETTINGS.md#tools). If your agent shouldn't have this tool in the test, add its name to `leave_out` under `[job]`.

### None of these tools are in forkodds.toml

**Why:** `forkodds learn` only saves rates of tools that your settings list, and it found none of them in your logs.

**What to do:** check that the tools have the same names in both places.

## Connecting your agent

### Put your Claude API key in the environment variable FORKODDS_CLAUDE_KEY

**Why:** you test a real AI, and ForkOdds can't see your key. A terminal that was already open doesn't notice a new key.

**What to do:** [set the key](../README.md#your-claude-key), and open a new terminal. To try ForkOdds without a key, use `--ai pretend`.

### The AI gave no answer: ...

The rest of the message comes from the AI's side.

| It says | What to do |
|---|---|
| `401` | The key isn't set, is wrong or was deleted. [Set it](../README.md#your-claude-key), and open a new terminal. Check `FORKODDS_CLAUDE_KEY`, or `FORKODDS_SERVER_KEY` for OpenAI and others |
| `404` | Check the name of the model, and the address |
| `insufficient_quota` | Your OpenAI account has no money left |
| `no answer from ...` | Check the address in `--url`, `openai_url` or `anthropic_url`, and that the server runs |

If the AI is only busy, ForkOdds slows down and tries again by itself, for up to 5 minutes.

### Your agent could not be started: ...

**Why:** the command in `start` doesn't work in your agent's folder.

**What to do:** go to the folder of `forkodds.toml`, and type the command there yourself. If the agent is somewhere else, name its `folder` under `[agent]`.

On Windows, write `npx.cmd` instead of `npx`. Windows doesn't find `npx` when another program starts it, even if it works in your terminal.

### Your agent never asked its AI for anything

**Why:** your agent started, but no AI request came to ForkOdds. Most often, the address of the AI is fixed in the code. Or the agent ended before it asked, because it didn't get its task.

> [!WARNING]
> If your agent did its work anyway, it used a real AI and maybe your real system. Look there before you go on.

**What to do:**

1. Let your agent read the AI's address from `OPENAI_BASE_URL` or `ANTHROPIC_BASE_URL`. The libraries of OpenAI and Anthropic do that by themselves, unless your code gives them another address.
2. Let it read its [task](AGENTS.md#how-your-agent-gets-its-task) from standard input or from `FORKODDS_TASK`.
3. If you use `webhook`, your agent should take the address from the request, and only answer when its work is done.

### ModuleNotFoundError: ... (It ran with ...)

**Why:** ForkOdds started your agent with a Python that doesn't have its packages. The message says which Python that was.

For an agent in Node.js, the message is `Cannot find package ...`. Run `npm install` in the agent's folder.

**What to do:** install the package there, or name the right Python:

```powershell
$env:FORKODDS_PYTHON = "C:\work\my-agent\.venv\Scripts\python.exe"
```

```bash
export FORKODDS_PYTHON=/home/me/my-agent/.venv/bin/python
```

[Which Python ForkOdds takes](COMMANDS.md#environment-variables)

### Your agent's AI called ..., but that call never came to ForkOdds

The message goes on with **YOUR AGENT MAY HAVE CALLED YOUR REAL SYSTEM, so the test was stopped.**

**Why:** the AI asked for a tool, and nothing arrived in the pretend world. There are three usual reasons:

| Reason | What to do |
|---|---|
| The tool uses an address of its own | **First look in your real system whether something happened there.** Then point the tool at ForkOdds: [how your agent calls its tools](AGENTS.md#how-your-agent-calls-its-tools) |
| Your agent refused the call by itself, or answers this tool itself | Tell ForkOdds with [`own_answers` or `own_tools`](AGENTS.md#keep-the-test-away-from-your-real-systems) |
| Your agent crashed before it made the call | The message then has the error, after `The agent crashed:`. Repair that first |

`ForkOdds let ... fail on purpose, but your agent then told its AI: ...` is as serious. The pretend system didn't answer, and your agent still reported something that sounds like a success. Look for a second address that it uses when the first one fails.

Take real keys and addresses out of the environment before you test again. Then start with one run: `forkodds test --runs 1 --repeats 0`.

## Running a test

### Your agent behaved differently when it was given the same answers again

**Why:** to fork a run, ForkOdds starts your agent again and gives it the same answers. This time it asked something else. The message shows what changed. Often it is a random id in the prompt, or several AI requests at the same time.

**What to do:** the table in [How a running agent is forked](AGENTS.md#how-a-running-agent-is-forked) has a fix for each cause. Until then, `--repeats 0` works: it only counts disasters in ordinary runs.

`Your agent could not be brought back to an earlier moment` has another cause: each new copy crashed or got stuck. The reason is at the end of the message. If your computer was too busy, use fewer runs at the same time, such as `--workers 2`.

### ... ordinary runs crashed, got stuck or hit a limit before they were finished

**Why:** nobody knows how these runs would have ended, so the range allows for a disaster in each.

**What to do:** look in the report under "Other things that went wrong".

| It says | What to do |
|---|---|
| `The agent crashed: ...` | Repair the error in your agent |
| `The agent did nothing for ... seconds` | Your agent hangs, or needs more time. Then raise `patience` under `[agent]` (120) |
| `It was still going after ... replies` | Your agent goes in circles, or needs more. Then raise `max_replies` under `[agent]` (80) |

### The saved failure ... is about ..., which isn't in your settings any more

**Why:** a file in `forkodds-failures` plays the bad luck of one case or tool, and that is gone from your settings.

**What to do:** put it back. If you removed it on purpose, delete the file that the message names.

### Only the ready-made payment, order and booking jobs have a stress test

`The pretend AI only knows some ready-made jobs` is similar.

**Why:** your settings describe tools of your own. `--stress` doesn't know how those fail, and the pretend AI can't use them.

**What to do:** instead of `--stress`, raise `no_answer` of the tools that act, for example to `0.25`. Set it back before you measure real odds. Instead of `--ai pretend`, test with a real AI.

## Results that look wrong

### Your agent did no work, so this test says nothing

**Why:** in most runs, your agent did none of its work. An agent that does nothing can't do harm, so ForkOdds gives no verdict.

**What to do:** the next lines give the most likely reason: a crash, tool calls that were refused, or what your agent said instead of working. Check first that it gets its [task](AGENTS.md#how-your-agent-gets-its-task), and that the task names the cases.

### No disaster seen, but the test is "Not proven yet"

**Why:** nothing went wrong, but the test was too small to show the odds that you set in `at_most`. No disaster in 20 runs only means that it's rarer than 1 in 6. This ends with code 2, not with a failure.

**What to do:** do as many ordinary runs as the message says, or accept higher odds. For small tests on each pull request, leave `at_most` out. [What a proof costs](CI.md#what-to-run-when)

### ... ordinary runs left work undone

**Why:** your agent skipped cases or gave them up in more than 1 of 10 runs. Mistakes in that work were never seen, so the test can't pass.

**What to do:** the message names the most common problem. Repair it. If this is normal for your agent, raise `most_undone` under `[test]`.

### Saved failure ...: unclear, because ...

**Why:** ForkOdds couldn't tell whether the failure is gone. Your agent skipped that case or broke off, or you changed a setting that the failure depends on.

**What to do:** if the settings changed, the message names what. Change it back, or delete the file and save the failure again when a test finds it. If your agent skipped the case, find out why it does.

## Spending limits

### Warning: no spending limit is set

**Why:** ForkOdds doesn't know what your agent's AI costs, so its usual limit of $1 can't work.

**What to do:** stop with Ctrl+C if you didn't expect this. Then add one of these to `forkodds.toml`:

```toml
[agent]
prices = "claude-haiku-5-5"        # or { read = 0.1, write = 0.5 }, in dollars for a million tokens

[test]
max_tokens = 1_000_000             # use this one if you don't know the prices
```

### max_dollars needs known prices

**Why:** you set a limit in dollars for an AI whose price isn't known.

**What to do:** add `prices` under `[agent]`, or use `max_tokens`, as above.

If the message is `ForkOdds doesn't know what this AI costs, so it can't keep max_dollars`, the AI is your own function or the pretend one. Leave `max_dollars` out. The pretend AI is free. For your own function, set a limit in your code.

### The spending limit is too low for even one run

`The spending limit allowed ... of ... ordinary runs` and `The spending limit was reached while forking` are milder: the money ran out later. What you see is then right, but the range is wider.

**Why:** the test costs more than your limit allows.

**What to do:** give it more, such as `--max-dollars 5`. Or ask for less: fewer cases, or `--runs 50 --repeats 0`.

## The page

### Port ... can't be used

The dashboard and the guard say `Port ... is in use`.

**Why:** another program has this port. Often it is ForkOdds itself, in another terminal. The dashboard and the guard use the same port, 8318, because the guard brings the dashboard with it. For the same data you only need `forkodds guard`.

**What to do:** stop the other one with Ctrl+C, or choose another port: `forkodds serve --port 8400`.

### Open the address from your terminal

**Why:** you opened the page without the secret at the end of its address, or ForkOdds was started again since then. The secret changes each time.

**What to do:** copy the whole address that `forkodds serve` prints, with `#secret=...`.

### Not installed: ...

**Why:** your agent needs a package that isn't in the Python that would start it.

**What to do:** copy the command that the page shows. It installs the package in the right Python. Then press "Check my agent".

### Tests of your own agents on this page have used up the spending limit

**Why:** all tests of your agents on this page together cost $1, or what you gave as `--max-dollars`.

**What to do:** stop the page and start it again. That begins a new limit. A higher one, such as `forkodds serve --max-dollars 3`, needs your Claude key. If your agent's `forkodds.toml` has a `max_dollars`, raise it there too, because it stops each test. For an agent with another AI, use the terminal: `forkodds test --max-dollars 3`.

## The guard

### ... has no [guard] part

**Why:** the settings file has no rules for the guard, or you started it in another folder.

**What to do:** the message shows an example to copy. [What each rule means](GUARD.md#set-it-up)

### Set ... where the guard runs

**Why:** the guard needs the real key of your payment company, and can't find it in the environment.

**What to do:** set the variable that the message names, in the terminal or on the server that runs the guard. Don't give this key to your agent. To try the guard without a key, use `forkodds guard --demo`.

### Warning: ... doesn't accept the key in ...

**Why:** the payment company turned the guard's key down. It is wrong, was deleted, or may not read refunds. Until this works, no refund goes out.

**What to do:** check the key and [its rights](GUARD.md#set-it-up) at your payment company, and start the guard again.

`... can't be reached from here` means that the guard got no answer at all. Check the internet connection, and `address` under `[guard]` if you use it.

### This key doesn't work here. Use a key that your ForkOdds page made for agents

**Why:** your agent sent another key to the guard. Often it still has the real one. Or its key was deleted, or the guard was started with another `--data` folder.

**What to do:** make a key on the **Agents** page, and give it to your agent. It starts with `fg_`.

### A person has to agree to this refund first

**Why:** this is the guard at work. The refund is above your limit, or the payment was refunded before, or somebody pressed "Hold all refunds". The message gives the reason. Nothing was sent.

**What to do:** agree or say no on the guard's page. If too many have to wait, change [your rules](GUARD.md#what-it-costs-you).

### ... hasn't given a clear answer about ... yet

**Why:** the payment company didn't answer, and nobody knows yet whether the money went out. The guard is finding out.

**What to do:** wait. Your agent can ask for the same refund again: that is safe. **Don't make the refund by hand meanwhile.** If the guard can't find out, it [asks you](GUARD.md#when-nobody-can-tell).

## The team dashboard

### Put a token from the team dashboard in the variable FORKODDS_TEAM_TOKEN

**Why:** `--send`, and `--compare-with` with the name of a branch, need the dashboard. The token is missing. `Where is the team dashboard?` means that the address is missing too.

**What to do:** make a token on the **Tokens** page. Then set `FORKODDS_TEAM_URL` and `FORKODDS_TEAM_TOKEN`. To compare without a dashboard, name a report: `--compare-with before.json`.

If the dashboard `didn't accept the token`, make a new one. The old one was deleted or not copied completely, or the person who made it was removed or became a viewer.

### Not compared: the dashboard has nothing from ... yet

**Why:** no result of this project was sent from that branch. A new `name` under `[job]` makes it another project. The test itself is fine.

**What to do:** run `forkodds test --send` on that branch once. If results are sent from a build system that ForkOdds doesn't know, set `FORKODDS_BRANCH` there.

### This link doesn't work. Use the one that ForkOdds printed

**Why:** the link for the first account is new each time the dashboard starts, until somebody has used it.

**What to do:** use the newest one in the terminal. With Docker: `docker compose logs dashboard`.

An invitation that `has expired or was used before` is something else: it works once, for 7 days. Ask an admin for a new one. If you are the only admin, run `forkodds team --new-link` with your email on the server.

## An AI assistant

The assistant sees these messages, and tells you about them. If it doesn't find ForkOdds at all, see [MCP.md](MCP.md#if-something-doesnt-work).

### This server can't see an AI key

**Why:** the assistant was started before you set the key, or it hides keys from the tools it starts. Codex and Gemini CLI do that.

**What to do:** set the key, and start the assistant again. For Codex and Gemini CLI, [name the variable in their settings](MCP.md#keys). Never paste the key into the chat.

### ForkOdds doesn't know what this agent's AI costs, so it can't keep a spending limit

**Why:** an assistant may only start tests that have a limit.

**What to do:** add `prices` under `[agent]` or `max_tokens` under `[test]`, as shown [above](#warning-no-spending-limit-is-set).

### The ... for this session are used up

**Why:** the tests of one session together may cost $5. A test that was broken off counts as all that it could have cost.

**What to do:** only you can allow more. Connect ForkOdds again with `forkodds mcp --max-dollars 10`, and start the assistant again.

## Still stuck?

Make it small first: `forkodds test --runs 1 --repeats 0`, and look at the report. Then [open an issue](https://github.com/prasukdurugkar/forkodds/issues) with the command, the whole message and your system. Take out keys, and anything about your customers.
