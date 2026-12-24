# Your first test in five minutes

ForkOdds puts an AI agent in a pretend copy of your systems, and tells you how often it would make a mistake that you can't undo. Steps 1 to 4 are free. They need no key and no account, and no money moves.

| Step | What you do | You need |
|---|---|---|
| [1](#1-install-it) | Install ForkOdds | Python 3.11 or newer |
| [2](#2-run-a-free-test) | Run a free test, and read the answer | |
| [3](#3-open-the-report) | Open the report | A browser |
| [4](#4-test-refunds-through-razorpay) | Test refunds through a pretend Razorpay | |
| [5](#5-find-your-own-agent) | Let the page find your own agent | Your agent's folder |
| [6](#6-add-your-claude-key) | Test a real AI | A Claude key |

## 1. Install it

Make a new folder, open a terminal in it, and run the lines for your computer.

Windows, in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install forkodds
```

macOS and Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install forkodds
```

The second line switches the environment on. Do that again in each new terminal. On Windows you can also leave it out, and write `.venv\Scripts\forkodds` instead of `forkodds`.

**You should see now:** `forkodds --help` prints a list of commands that starts with `init`, `learn` and `test`.

## 2. Run a free test

```
forkodds test refunds --ai pretend
```

This is a refund desk with eight tickets, at a pretend bank that sometimes doesn't answer. The pretend AI follows fixed rules and makes mistakes on purpose. The test takes 10 to 20 seconds, and then prints this:

```text
A disaster in about 1 in 6,900 runs
The disaster: ₹10,000 is lost to wrong payments. The true number is very likely between 1 in 12,000 and 1 in 4,000 runs. At 100 runs a day, that's about once every 2 months.

How to fix this: Check the rule in code, not only in the prompt.
In 2 of the 3 bad runs in this report, the very first send_payout for a case was already wrong. No failure of a system was needed for that.
The report shows the steps and the code.

Cost: 45,979 replies (free)
Full report: C:\Users\you\first-test\forkodds-reports\refund-desk-pretend-ai-20261224-003134.html
```

| Line | What it means |
|---|---|
| `A disaster in about 1 in 6,900 runs` | The answer. A run is one whole job from start to end, here all eight tickets |
| `The disaster: ₹10,000 is lost` | What counts as a disaster in this test. Losing less than that doesn't |
| `very likely between 1 in 12,000 and 1 in 4,000` | The range. Trust it more than the single number above it |
| `At 100 runs a day` | The same odds as time. 100 is only the usual setting. Change it with `--runs-a-day` |
| `How to fix this` | The cause that ForkOdds saw most often in the bad runs, and what to change |
| `Cost: 45,979 replies (free)` | How often the AI was asked. A real AI shows dollars here |
| `Full report` | Where the report is |

This pretend AI is simple enough to calculate its true odds: 1 in 6,428. The range holds that number.

While the test runs, you see its three steps:

| Step | What happens |
|---|---|
| `Ordinary runs` | The AI does the job 100 times |
| `Finding the risky moments` | ForkOdds looks for the moments when trouble begins |
| `Forking` | It copies runs at those moments, and plays many different endings |

**You should see now:** the same numbers as above. The pretend luck starts from a fixed number, so this test gives the same result each time. For other luck, add `--seed 2`.

## 3. Open the report

The report is one web page, in the folder `forkodds-reports`. It needs no internet. Open the folder, and double-click the file that ends with `.html`:

```powershell
start forkodds-reports
```

On macOS, write `open` instead of `start`. On most Linux computers, write `xdg-open`.

Look at three places first:

1. **See what happened.** A bad run, step by step. "It was told" is what the AI saw. "In truth" is what the AI couldn't know.
2. **How to fix this.** What to change, with code to copy.
3. **100 ordinary runs.** One square for each run. In this test, 92 were fine and 8 lost some money. None lost ₹10,000, so counting alone would have missed the disaster.

**You should see now:** a page with the heading "A disaster in about 1 in 6,900 runs". [How to read a report](REPORT.md) explains every part of it.

## 4. Test refunds through Razorpay

The refund desk was only an example. Now set up a test that you can change:

```
forkodds init --for razorpay
forkodds test --ai pretend
```

The first command writes `forkodds.toml`, a settings file with eight example refunds. It says:

```text
Created forkodds.toml, with a pretend Razorpay. Nothing else is needed.

Try it for free:      forkodds test --ai pretend
Test a real model:    forkodds test
Test your own agent:  https://github.com/prasukdurugkar/forkodds/blob/main/docs/PAYMENTS.md
```

The second command reads that file, and tests:

```text
A disaster in about 1 in 67 runs
The disaster: a customer is refunded more than they are owed. The true number is very likely between 1 in 83 and 1 in 53 runs. At 100 runs a day, that's about 2 a day.

How to fix this: Give every action one fixed key.
In all 3 bad runs, create_refund got no answer. The agent looked whether it had worked, saw nothing yet, and sent it again. Then both went through. Looking first is a good habit, but it can't show something that is still on its way. Each had a different key, so the system took them for two separate ones.
The report shows the steps and the code.
```

The AI was careful: it looked first. But the first refund was only slow, so there was nothing to see yet.

Open `forkodds.toml` in an editor. These lines matter most:

| Setting | What it is |
|---|---|
| `no_answer = 0.01` | 1 in 100 refund calls gets no answer. Put your own number here |
| `after_no_answer` | What had really happened then: the refund was done, late or lost |
| `[[cases]]` | What each customer paid, and what they should get back |
| `max_dollars = 1` | Where a test with a real AI stops spending |

Do you use another system? `--for` also takes `stripe`, `shopify`, `razorpay-payouts`, `woocommerce` and `cal-com`.

**You should see now:** `forkodds.toml` in your folder, and a second report in `forkodds-reports`.

## 5. Find your own agent

Go to the folder of your agent, in the same terminal, and run this:

```
forkodds serve
```

```text
No FORKODDS_CLAUDE_KEY found, so the refund desk on the page uses the pretend AI.
Open http://localhost:8317/#secret=...   (Ctrl+C stops it)
Keep this address to yourself: the page can start your agent.
```

Open the whole address, with the secret at its end. Under **Test your own agent**, the page looks for a program that uses an AI and Stripe or Razorpay. It reads the code to find out what is missing before a test, and doesn't start your agent for that.

- **It found your agent.** Work through the list "Before the first test", then press "Check my agent".
- **It found nothing.** Write the folder and the command yourself, or press "Make a Razorpay example". You get a small agent with a real mistake in it.
- **Your agent uses something else.** Describe its tools in a settings file: [Connecting your agent](AGENTS.md).

> [!WARNING]
> Keep real payment keys away from a test. The page refuses an agent that has one written in its code. If you connect your agent by hand, read [Keep the test away from your real systems](AGENTS.md#keep-the-test-away-from-your-real-systems) first.

**You should see now:** your agent or the example, and a list of what it still needs. "Your AI key is missing" is normal at this point.

## 6. Add your Claude key

Your own agent uses a real AI, so a test of it needs a key and costs money. ForkOdds reads a Claude key from the environment variable `FORKODDS_CLAUDE_KEY`. Never write it in a file in your project, and never paste it into the page.

Windows, in PowerShell. It asks for the key without showing it. Paste with a right-click:

```powershell
[Environment]::SetEnvironmentVariable('FORKODDS_CLAUDE_KEY', [Net.NetworkCredential]::new('', (Read-Host 'Paste your key' -AsSecureString)).Password, 'User')
```

Then open a new terminal, because the old one doesn't know the key yet.

macOS and Linux. This keeps it for the current terminal only:

```bash
read -rs FORKODDS_CLAUDE_KEY && export FORKODDS_CLAUDE_KEY
```

For OpenAI and other providers, the variable is `FORKODDS_SERVER_KEY`.

Now you have two ways to go on:

- **Your own agent:** run `forkodds serve` again, and press "Test my agent". Start with "Very bad" days and "Quick". That shows a mistake sooner, but its odds are higher than in real life. After you change your code, press "Test it again". The same bad luck shows whether the mistake is gone.
- **Only a model:** in the folder from step 4, run `forkodds test` without `--ai pretend`. It tests Claude Haiku 5.5 with a standard prompt. For a cheap first look, add `--runs 5 --repeats 0`.

Both send no new AI request once $1 is spent. If ForkOdds doesn't know the price of your agent's AI, the page stops at 1 million tokens instead.

**You should see now:** the same kind of answer as in step 2, but about a real AI, and with its cost in dollars.

## Where to go next

| You want to | Read |
|---|---|
| Understand the words: run, fork, range, stress | [The ideas behind it](IDEAS.md) |
| Know what a report tells you to do | [How to read a report](REPORT.md) |
| Connect your agent, in any language | [Connecting your agent](AGENTS.md) |
| Test refunds with your own numbers | [Testing an agent that sends refunds](PAYMENTS.md) |
| Look up a command | [Commands](COMMANDS.md) |
| Look up a setting | [Settings](SETTINGS.md) |
| Stop a release that makes things worse | [Stopping risky changes](CI.md) |
| Stop double refunds in real life | [The guard](GUARD.md) |
| Let Claude Code, Codex or Gemini do the testing | [Let your AI assistant use ForkOdds](MCP.md) |
| Solve a problem | [Troubleshooting](TROUBLESHOOTING.md) |
