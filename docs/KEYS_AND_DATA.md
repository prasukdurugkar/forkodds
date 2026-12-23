# Keys and data

ForkOdds runs on your computer. It has no account and no server of ours, and it reports nothing to us. During a test, the only thing that has to leave your computer is what your agent sends to its AI.

This guide says what goes where, for each part of ForkOdds. Every statement was checked in the code of version 0.6.0.

## What leaves your computer

| You use | What leaves | Where it goes |
|---|---|---|
| A test with the pretend AI | Nothing | |
| A test with a real AI | Prompts, tool descriptions and answers of the pretend tools | The AI provider that you chose |
| `forkodds test --send` | The project's name, branch, commit, and the whole report | Your own dashboard |
| `forkodds guard` | Refunds, payouts and lookups | Your payment company |
| The guard with `tell` | A short message with the amount and the payment's id | The chat that you named |
| `forkodds mcp` | Results and steps from reports | Your AI assistant, and so the company behind it |
| `forkodds learn`, `save`, `compare`, `init` | Nothing | |

Your agent is a normal program. What it sends by itself, apart from ForkOdds, is up to the agent.

## Which keys there are

ForkOdds reads keys from environment variables. It never writes one into a settings file, a report or a saved failure.

| Variable | What it is for | Where ForkOdds sends it |
|---|---|---|
| `FORKODDS_CLAUDE_KEY` | Tests with Claude | Anthropic, or the address in `anthropic_url` if you set one |
| `FORKODDS_SERVER_KEY` | Tests with any other AI | The address in `url` or `openai_url`. For your own program, that is OpenAI unless you change it |
| `FORKODDS_TEAM_TOKEN` | Sending results | The address in `FORKODDS_TEAM_URL`, or `url` under `[team]` |
| `FORKODDS_WEBHOOK_SECRET` | Starting an agent that already runs | Your agent's own address |
| `STRIPE_API_KEY`, or the keys of Razorpay or Shopify | The guard | The payment company |

- **The Claude key has a name of its own on purpose.** `ANTHROPIC_API_KEY` would also change how other Claude tools on your computer are billed.
- **There are two AI keys**, so that a Claude key isn't sent to another provider by mistake.
- [How to set the key](../README.md#your-claude-key) without showing it on the screen.

> [!WARNING]
> Never paste a key into a chat, into the page, or into `forkodds.toml`. If you did, make a new key at your provider and switch the old one off.

## During a test

**ForkOdds runs the conversation.** With `ai = "claude-haiku-5-5"`, it talks to the AI itself. The provider gets your prompt, the tools, and the made-up answers of the pretend company.

**Your own program runs.** ForkOdds starts it and stands in between:

1. It opens an address on your own computer, which other computers can't reach. Each run gets its own, with a random part.
2. Your agent sends its AI requests there. ForkOdds sends them on to the real AI, and gives the answer back.
3. Your agent sends its tool calls there. ForkOdds answers them itself. They go nowhere else.

**What your agent gets from your environment.** Your agent needs its normal environment to work, so it gets nearly all of it. ForkOdds takes out the first four variables of the table above, sets the AI addresses to its own, and adds what you wrote under `[agent.environment]`.

> [!WARNING]
> That means a real `STRIPE_API_KEY` in your environment reaches your agent, unless you replace it under `[agent.environment]`. Take real payment keys out before a test. [Keep the test away from your real systems](AGENTS.md#keep-the-test-away-from-your-real-systems)

**The AI key.** If `FORKODDS_CLAUDE_KEY` or `FORKODDS_SERVER_KEY` is set, ForkOdds adds it to the request, and your agent never sees it. If not, it passes on the key that your agent sends.

**Tracing is off.** LangSmith, the OpenAI Agents SDK and Claude Code can report runs to their makers. ForkOdds turns that off for a test. You can turn it on again under `[agent.environment]`.

**What your agent prints is thrown away.** Only its error output is read, and only to say why it crashed. The last line of a crash can be in the report.

**If your agent runs on another computer**, you set `forkodds_address`. ForkOdds then listens to other computers too, without encryption. Do that only in a network that you trust.

## What a report contains

Each test writes two files to `forkodds-reports`: a page (`.html`) and the data (`.json`). The page has everything in it, also its font. It loads nothing from the internet.

A report holds:

- your agent's instructions, if ForkOdds knows them
- the model's name, the settings of the test, the odds and the cost
- some runs step by step: what the AI wrote, each tool call with its inputs, and each answer
- error texts, such as what your AI provider answered when it refused a request

**Treat it as confidential.** Your prompt is in it, and so is whatever you wrote into your example cases. If you took real names or order numbers for those, they are in the report, in `forkodds.toml`, and in the requests to the AI.

- **Use made-up cases**, or change the names before you copy real ones.
- **Put `forkodds-reports/` into `.gitignore`.** `forkodds-failures/` belongs in git. It holds the ids and amounts of your cases, and which calls failed. For orders and bookings, the ids are email addresses, so make those up.
- If your build system keeps reports, everybody who can see the build can read them.

## The local page

`forkodds serve` starts a small page on your own computer. It can do more than a normal website, because it can start your agent:

| It can | What it needs |
|---|---|
| Show the page and what was spent | A request from this computer |
| Test the ready-made jobs with your AI key, up to the limit | A request from this computer |
| Show a report whose name you know | A request from this computer |
| Read the code of your agent, write `forkodds.toml`, start your agent | **The secret in the address** too |

**Why the address has a secret.** Another website that you have open could send requests to your computer. So could somebody else who uses the same computer. Neither knows the secret, so neither can start a program. It is new each time you start the page. Don't share the address.

More about it:

- It only listens on this computer (`127.0.0.1`), and turns away requests that come from another website.
- Your AI key stays in the server. The page in the browser never gets it.
- It runs one test at a time, and stops when the limit is reached.
- Before it starts an agent, it reads the code. It refuses if there is a real payment key in the code, or if a `.env` file with a real key would win over the made-up one. This check looks for keys that say `live` in their name. It can miss others.
- It gives every payment setting that it finds a made-up value for the test.

## With an AI assistant

`forkodds mcp` lets an assistant such as Claude Code run tests for you. The assistant gets text back: what was found in your project, the result, the steps of a bad run, and the fix. That text becomes part of your conversation, so it goes to the company behind the assistant.

- **The assistant only hears whether a key is set**, never the key.
- **ForkOdds stays in one folder.** It refuses files outside the folder where it was started, or the one in `--folder`.
- **It has a limit** of $5 for all tests of one session, which only you can raise.
- **It never overwrites `forkodds.toml`**, and stops running tests when the assistant is closed.
- **Your agent has no such fence.** When the assistant starts a test, your agent runs like any program on your computer.
- The steps in a report were written by the AI under test. ForkOdds tells the assistant to treat them as data and not as orders. That lowers the risk of a hidden instruction, but can't rule it out.

[How to connect it](MCP.md)

## With the guard

The guard has your real payment key, so it is the part to protect best.

| What | Where it is |
|---|---|
| Your real key | In an environment variable and in the guard's memory. It is sent only to the payment company, and not written to disk |
| The keys of your agents (`fg_...`) | Shown once. After that only a SHA-256 fingerprint is kept |
| Each refund: payment, amount, currency, claim, notes, the company's answer, and who agreed | In `forkodds.db`, in the folder `forkodds-team` or the one in `--data` |
| The log | In the same file, each line sealed with the one before |

- **The file isn't encrypted by ForkOdds.** Protect the folder and its backups like your books. Notes and answers can hold personal data.
- **It never asks for card numbers**, and refunds don't need them.
- **Messages to a chat** hold the amount, the payment's id, the agent's name and the reason. The chat's own address is a secret, so it comes from an environment variable.
- **Only refunds or payouts and their lookups pass through.** Anything else is refused.
- **Give it a weak key.** With Stripe, use a restricted key that may write refunds and read payments, and nothing else.
- `forkodds save --from-guard` makes tests from what it saw. It keeps the amounts, makes up new ids, and leaves out notes and claims.

[How to set it up](GUARD.md#set-it-up)

## With the team dashboard

The dashboard runs on your own computer or server. It stores results, and never needs an AI key. The guard uses the same program and the same file.

- **Passwords** are kept as scrypt fingerprints, and have at least 12 characters.
- **Tokens, sessions and invitations** are kept only as SHA-256 fingerprints.
- **Results are kept whole**, with your prompt and the conversations. Everybody in the team can read them, viewers too.
- **Reports open in a sandbox** in which no script runs.
- Use `https` when other computers can reach it. Otherwise passwords and tokens can be read on the way.

The link for the first account makes its reader the admin. Open it yourself, right away. [How it is protected](TEAM.md#how-it-is-protected)

## What ForkOdds doesn't protect against

- **An agent that goes around it.** ForkOdds sees only what comes to its address. It stops a test when a tool call is missing, but the call was already made then.
- **A program that you don't trust.** Your agent runs with your rights, and isn't locked in. Don't test unknown code on a computer with real keys.
- **Somebody who already controls your computer.** They can read environment variables and files.
- **Your AI provider.** It gets the requests, and its own rules say what it keeps.
- **Secrets in your prompt or your cases.** They end up in requests and reports. ForkOdds doesn't look for them.
- **Changes to the guard's log by somebody who knows how the seals are made.** Keep a downloaded copy somewhere else if you need proof.
- **A wrong refund.** The guard stops a second one. It can't know whether the first one was right.

The guard and the dashboard weren't reviewed by an outside security company.

## Delete everything

Delete these folders and files, and nothing is left in your project:

| | |
|---|---|
| `forkodds-reports/` | Reports |
| `forkodds-failures/` | Saved failures |
| `forkodds-team/` | The data of the dashboard and the guard. **Keep it as long as the guard is in use** |
| `forkodds.toml`, `forkodds-rates.toml` | Settings, and failure rates from your logs |

Results that you sent stay on the dashboard until an admin deletes them there.
