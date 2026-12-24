# Settings

Everything about a test goes in one file, `forkodds.toml`. `forkodds init` writes a first one. A mistake in it stops the test and names the setting.

ForkOdds uses the file to build a pretend copy of your systems, and your agent works in that copy. If ForkOdds starts your whole agent, make sure that its tools go to the copy: see [AGENTS.md](AGENTS.md#keep-the-test-away-from-your-real-systems).

## [job]

| Setting | What it is |
|---|---|
| `name` | The project's name in reports and on the dashboard |
| `disaster` | What goes wrong, in words: `"₹1,000 is lost to wrong refunds"` |
| `limit` | A run is a disaster once this much harm is done. With a ready-made system, that is a number of customers, and no more than there are |
| `tools` | Your agent's tool list. OpenAI, Anthropic, MCP (`tools/list`) and OpenAPI files work |
| `task` | The first message your agent gets. `{cases}` becomes the list of case ids. Only leave `{cases}` out if a tool lists them |
| `instructions` | A text file with your AI's instructions. Only needed when ForkOdds runs the conversation |
| `money` | A sign to put before amounts, such as `"₹"` |
| `unit` | A word to put after amounts, when they aren't money: `"bookings"` |
| `case_title` | A case field that names it for people, such as `"item"` |
| `leave_out` | Tools in the list that the agent doesn't get in the test |
| `rates` | Failure rates learned from your logs. They replace `no_answer` and `error` of the same tools. See [below](#real-failure-rates) |
| `remind` | `false` stops ForkOdds from telling the AI about cases it left open. Only matters when ForkOdds runs the conversation |
| `world` | A world written in Python, such as `"my_world.py"`, instead of everything else on this page except `[agent]` and `[test]`. Or `"stripe"`, `"razorpay"`, `"razorpay-payouts"`, `"shopify"`, `"woocommerce"` or `"cal-com"`, which take `[payments]` and their own `[[cases]]`: see [PAYMENTS.md](PAYMENTS.md). With a `[support]` section, the agent answers support tickets there: see [SUPPORT.md](SUPPORT.md) |

## [tools.*]

Every tool in the list needs a section that says what it does.

| `does` | Use it for | Needs |
|---|---|---|
| `"act"` | Something with an effect: a refund, a cancellation, an order | `case`, `right`, and `amount` or `cost` |
| `"look_up"` | Showing what is known about a case | `shows`, a list of case fields. `case`, unless it lists everything |
| `"check"` | Showing whether an action went through | `case`, and the same `right` as the action |
| `"close"` | Marking a case as handled | `case` |
| `"hand_over"` | Giving a case to a person, who settles it correctly | `case` |
| `"answer"` | Anything else. It always gives the same reply | |

| Setting | What it is |
|---|---|
| `case` | The input that says which case it is about, such as `"order_id"` |
| `amount` | The input that says how much. Leave it out for actions that are simply done or not |
| `right` | The case field with the right total. Doing more than this is a loss. For actions without an amount, it is how many times: 0 or 1 |
| `cost` | What one wrong action costs, when there is no `amount`. A number, or a case field that holds one |
| `reference` | An input that stops the same action from happening twice, such as an idempotency key. The same request with the same reference gets the first answer again, and another request with it is refused, as at Stripe and Razorpay. Tools that only look something up by it can name it too |
| `reply` | What the tool says when it works. `$case` and `$amount` are filled in |
| `nothing` | What a check says when it finds nothing |
| `no_answer` | How often a call times out: `0.02` is 2 in 100 |
| `error` | How often a call clearly fails, and nothing happens |
| `after_no_answer` | What really happened after a timeout: `{ done = 0.4, late = 0.4, lost = 0.2 }`. The shares are scaled to add up to 1. Without it, each is equally likely |
| `late_after` | How many tool calls it takes until a late action shows up in checks (3) |
| `timeout_text`, `error_text` | What the agent sees when a call fails |

**The dangerous case** is an action that went through although nobody answered. An agent that simply tries again does it twice. `late` is harder still: a check shows nothing at first, so even a careful agent can be fooled.

## [[cases]]

Example cases for each run. Use a few typical ones, and include some that deserve no action. With a ready-made system, such as `world = "stripe"`, every case needs at least 1. There, only the [support desk](SUPPORT.md) has customers who should get nothing. Each needs an `id`, the fields that `shows` names, and a number for every `right`.

```toml
[[cases]]
id = "ORD-203"
item = "Rice, 10 kg"
paid = 720
inspection = "delivered in good condition"
refund = 0
```

The agent only sees the fields that a tool shows. If your agent has to work out the right outcome, keep it out of `shows`, or you give away the answer.

Saved failures find a case by its `id`, so keep the ids once you have saved some. If you change what the failure depends on, such as the case's right total or the limit, the test says that it can't be checked any more.

## [agent]

Choose one. [AGENTS.md](AGENTS.md) explains each.

| Setting | What it is |
|---|---|
| `ai` | A model that ForkOdds talks to itself, or your own function: `"bot.py:answer"` |
| `start` | A command that starts your agent: `"python agent.py"` or `["node", "agent.js"]` |
| `webhook` | The address of your agent, if it is already running |
| `function` | A Python function that runs your whole agent: `"agent.py:run"` |

| More settings | For | What it is |
|---|---|---|
| `url` | `ai` | The address of an OpenAI-compatible server |
| `effort`, `temperature` | `ai` | How much Claude thinks (`"low"`), and variation for other models (0.7) |
| `max_replies` | all | A run is stopped after this many AI replies (80) |
| `name` | the others | What reports call it |
| `prices` | the others, and `ai` with a `url` | Dollars for a million tokens: `{ read = 0.1, write = 0.5, cached = 0.01 }`, or a Claude model's name. Needed for `max_dollars` |
| `environment` | `start` | Extra environment variables. `{api_url}`, `{tools_url}` and `{mcp_url}` are filled in, and so are `{api_host}`, `{api_port}`, `{api_token}`, `{openai_url}`, `{anthropic_url}` and `{task}` |
| `own_tools` | the others | Tools that never leave your agent, such as a note to itself. Not for tools that change something |
| `own_answers` | the others | Parts of what your agent tells its AI when it refuses a call by itself. At least 8 letters each |
| `folder` | `start` | Where the command runs |
| `patience` | the others | Seconds of silence before a run counts as stuck (120) |
| `openai_url`, `anthropic_url` | the others | Where AI requests are sent on to |
| `forkodds_address` | `webhook` | How your agent reaches ForkOdds, if it runs on another computer: `"http://10.0.0.5:8400"` |

## [test]

Each except `most_undone` is also an option of `forkodds test`, which wins over the file.

| Setting | What it is |
|---|---|
| `at_most` | The odds you accept: `"1/1000"`. Leave it out to only measure |
| `max_dollars` | No AI request is sent after this is spent (1). Needs known prices |
| `max_tokens` | The same, when prices aren't known. **There is no limit without one of these two**, and the report then says so |
| `runs` | Ordinary runs (100) |
| `forks`, `repeats` | Forked runs in each stage (100, at least 10), and separate estimates (10, at least 5). `repeats = 0` only counts |
| `runs_a_day` | How often your agent runs in real life, to say what the odds mean (100) |
| `most_undone` | The share of ordinary runs that may leave work undone in a test that passes (0.1). Raise it if that is normal for your agent |
| `failure_runs` | How often each saved failure is played again (10) |
| `workers` | Runs at the same time. Left out, ForkOdds chooses: 16 for a prompt with Claude, 4 to 12 for your own program, depending on your computer, and 4 for anything on your own server. If the AI's provider says that it's too much, ForkOdds slows down by itself. Lower it if your computer gets too busy |
| `seed` | A number that decides the pretend luck (1) |

## [guard]

Keeps your real agent from refunding twice, and asks a person when something looks unusual. Used by `forkodds guard`, and by `forkodds test` if your agent refunds through one of the pretend companies. See [GUARD.md](GUARD.md).

## [team]

`url` is the address of your [team dashboard](TEAM.md). `FORKODDS_TEAM_URL` does the same.

## A world in Python

When settings aren't enough, `forkodds new my_world.py` writes a world that already works, and `[job] world` names it. These are the parts:

| Part | What it is for |
|---|---|
| Methods marked `@tool` | What the agent can do. Their docstrings and type hints are what the AI sees |
| `limit` and `loss()` | How much harm is a disaster, and how much was done so far. It must never go down |
| `at_risk()` | Harm that looks likely but hasn't happened yet. It tells ForkOdds where to fork |
| `after_the_end()` | What still arrives after the agent has finished, such as a slow payment |
| `self.fault({...})` | Decides whether a call fails. Use it for failures that are rare in real life |
| `self.chance(p)`, `self.pick({...})` | Any other luck. Never use `random` or the clock |
| `self.note("...")` | What really happened, for the report. The AI doesn't see it |
| `problems()` | Work left undone at the end |
| `worked()` | Whether the agent did any of its work. By default, one tool call that didn't fail is enough. Make it stricter if looking around isn't work |
| `left_undone(luck)` | Whether a saved failure's own case was skipped. Without it, a saved failure counts as gone when it doesn't happen |
| `handed_over()` | Whether the agent passed work to a person. Comparisons say when this happens more often |
| `acts()` | The names of the tools that change something. ForkOdds watches these most closely |
| `facts(luck)` | What a saved failure depends on, as names and values. If one changes later, the failure is unclear |
| `finished()` | Ends a run early, such as at the end of a working day. Harm that the agent would do later isn't seen, so most worlds don't need it |
| `about(arguments)` | Which case a call is about. Saved failures find their case by it, so return an id that doesn't change |
| `reference_of(tool)` | The input that holds a random id against acting twice, for agents that run on their own |

## Real failure rates

`forkodds learn` counts how often each tool failed in your own logs:

```
forkodds learn logs.jsonl
```

It reads OpenTelemetry traces with `execute_tool` spans (one JSON object a line), or plain logs with one tool call a line:

```json
{"tool": "refund_order", "error": "timeout", "run": "a1", "arguments": {"order_id": "7"}, "at": 1766460000}
```

Only `tool` is needed. An empty or missing `error` means that it worked. With `run`, `arguments` and `at`, ForkOdds also counts how often your agent already sent the same call again after no answer. If your fields have other names, use `--tool-field` and `--error-field`.

Error texts are sorted into three groups. Timeouts, lost connections and statuses 408, 502 and 504 are `no_answer`. Statuses such as 404 and words such as "invalid" mean that the tool refused for a reason, which is not a failure. Everything else is `error`.

A tool that never failed doesn't get 0, because that wouldn't prove that it can't fail. It gets half a failure in all of its calls.

**What logs can't tell:** whether an action went through after a timeout. That is `after_no_answer`, and you have to estimate it, for example by comparing timeouts with your payment provider's records.
