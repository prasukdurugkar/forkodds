# Connecting your agent

There are three ways, from the least work to the most realistic.

| | You need | ForkOdds tests |
|---|---|---|
| [1. Instructions and tools](#1-let-forkodds-run-the-conversation) | A prompt and a tool list | Your prompt with a model |
| [2. A function](#2-a-function-that-gives-the-next-message) | A Python function | Your prompt and your code around the model |
| [3. The whole agent](#3-your-whole-agent-unchanged) | A way to start it | Exactly what you ship, in any language |

## 1. Let ForkOdds run the conversation

```toml
[job]
instructions = "instructions.txt"

[agent]
ai = "claude-haiku-5-5"
```

Any server with an OpenAI-compatible chat API works too, with `url`. If it needs a key, put it in `FORKODDS_SERVER_KEY`.

## 2. A function that gives the next message

```toml
[agent]
ai = "bot.py:answer"
```

```python
def answer(messages, tools):  # both in OpenAI's chat format
    return {
        "content": "I will look up the order first.",
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "get_order", "arguments": '{"order_id": "ORD-201"}'},
            }
        ],
    }
```

`arguments` is JSON in a text, as OpenAI sends it. A message without `tool_calls` ends the run.

It must remember nothing between calls, because a forked run comes back with its own messages. ForkOdds can't see what it costs, so `max_dollars` doesn't work here. Set a spending limit in your own code.

## 3. Your whole agent, unchanged

### Keep the test away from your real systems

Your agent will send refunds, or whatever it does, hundreds of times. Before the first test:

- **Take real addresses and keys out of the environment you test in.** An agent that falls back to its real address when a setting is missing turns a typing mistake into real refunds.
- **Start with `--runs 1 --repeats 0`**, and look at the report.

ForkOdds compares every tool that the AI calls with the calls that reach it. It stops the test when one is missing, and when a call that failed here suddenly worked, which points to a second address. **It notices this after the call, not before it.** One real call can happen first, or a few if your agent makes several at the same time. So the two steps above still matter.

Some agents answer a call themselves. Tell ForkOdds, or it stops for that too:

```toml
[agent]
own_tools = ["think"]                     # tools that never leave your agent
own_answers = ["needs a manager's okay"]  # part of what your agent says when it refuses a call itself
```

`own_tools` can't name a tool that changes something, because that would hide a real payment. Use `own_answers` for those. Common refusals, such as "amount is required" and "not allowed", are understood without it, once a call of that tool has arrived.

An AI provider can also call a company's MCP server by itself (`mcp_servers`, or tools of type `mcp`). Those calls go past ForkOdds, so it stops before the request is sent. Let your agent connect to `{mcp_url}` instead.

### Connect it

ForkOdds starts your agent once for each run, and stands between it and the world. Your agent needs to do two things that most already can:

1. **Send AI requests to an address from its settings.** The libraries of OpenAI and Anthropic read `OPENAI_BASE_URL` and `ANTHROPIC_BASE_URL`. ForkOdds sets both, and the other names that LangChain and LiteLLM know. Chat Completions, Responses and Messages work, with and without streaming.
2. **Call its tools at an address from its settings.** See below.

```toml
[agent]
start = "python agent.py"
prices = "claude-haiku-5-5"                # so that max_dollars works
environment = { SHOP_URL = "{api_url}" }
```

[`examples/claude_agent`](../examples/claude_agent) is a complete one.

ForkOdds sends the AI requests on to the real AI. It uses the key in `FORKODDS_CLAUDE_KEY` or `FORKODDS_SERVER_KEY`, or else the one your agent sends.

### Popular agent tools

There is a small agent that works for three of them. This copies one, with its settings:

```
forkodds init --example langgraph       # or openai-agents, or vercel-ai
```

| Made with | What to know |
|---|---|
| **LangChain and LangGraph** | Works as it is. An error in a tool ends the whole run, so let your tools return errors as text. **`ToolRetryMiddleware()` runs a refund again by itself**, up to three times, each time with a new key. Name only tools that look something up: `ToolRetryMiddleware(tools=["show_refunds"])` |
| **OpenAI Agents SDK** | Works as it is, with your OpenAI key in `FORKODDS_SERVER_KEY`. It stops after 10 turns, which counts as a crash: use `max_turns=50`. `conversation_id` can't be tested, because all runs would share one conversation. WebSockets don't work, but they are off unless you turn them on |
| **Vercel AI SDK** | Works as it is. It stops after one step unless you set `stopWhen`. With Stripe's library, end your program with `process.exit()`. Otherwise a run can take 80 seconds longer |
| **Claude Agent SDK** | Works as it is. Use `setting_sources=[]`, or it loads your own Claude settings |
| **Pydantic AI** | Works as it is |

What we tried: the three examples with real Claude Haiku 5.5, the OpenAI one through [Anthropic's address for OpenAI libraries](https://platform.claude.com/docs/en/api/openai-sdk). The OpenAI Agents SDK with OpenAI's own Responses API, Pydantic AI and the Claude Agent SDK (Python) were tried with a pretend AI only.

**Tracing is off during a test.** LangSmith, the OpenAI Agents SDK, Claude Code and Pydantic AI can report to their makers. ForkOdds turns that off, because hundreds of pretend runs don't belong there. To keep one, set it under `[agent.environment]`, for example `LANGSMITH_TRACING = "true"`.

### How your agent gets its task

On standard input, and in `FORKODDS_TASK`. A run ends when the program ends. If it ends with an error code, the run counts as a crash. Nobody knows how a crashed run would have ended, so the range allows for a disaster in it. If the agent does no work in most runs, you get no verdict, and exit code 3.

`python` in `start` is the Python of your active environment, or else the one in your project's `.venv`, or else the one that runs ForkOdds. If your agent's packages are somewhere else, write the full path, or set `FORKODDS_PYTHON`.

### How your agent calls its tools

| Your tools are | Do this |
|---|---|
| Calls to your own backend, described by OpenAPI | Give the OpenAPI file as `tools`, and point your backend's address at `{api_url}`. ForkOdds answers on the same routes |
| Refunds through Stripe or Razorpay | Nothing to describe: ForkOdds has a pretend one. See [PAYMENTS.md](PAYMENTS.md) |
| On an MCP server | Connect to `{mcp_url}` instead. It speaks MCP over HTTP |
| Something else | Post the inputs as JSON to `{tools_url}/name_of_the_tool`. The answer is `{"result": "..."}` |

A timeout is answered with status 504 and an error with 503, so your agent's own handling of those is tested too.

If it is easier, your agent can read the same addresses from the environment: `FORKODDS_TOOLS_URL`, `FORKODDS_API_URL` and `FORKODDS_MCP_URL`.

### If your agent is already running

```toml
[agent]
webhook = "http://localhost:3000/run"
```

For each run, ForkOdds posts this, and waits for the answer:

```json
{
  "task": "Open tickets: ORD-201, ORD-202",
  "openai_url": "http://127.0.0.1:52100/run/x7Yp/v1",
  "anthropic_url": "http://127.0.0.1:52100/run/x7Yp",
  "tools_url": "http://127.0.0.1:52100/run/x7Yp/tools",
  "api_url": "http://127.0.0.1:52100/run/x7Yp/api",
  "mcp_url": "http://127.0.0.1:52100/run/x7Yp/mcp"
}
```

The answer ends the run, so only answer when the work is done. Every run has its own addresses, so your agent must use the ones it was given for that run. If `FORKODDS_WEBHOOK_SECRET` is set, it is sent as a bearer token.

A Python agent can also be a function: `function = "agent.py:run"`. It gets one object with the same names, such as `run.task` and `run.tools_url`. It runs in the Python that runs ForkOdds, so install both in the same environment.

## How a running agent is forked

ForkOdds can't copy the memory of a program it didn't write. Instead it records every answer that your agent got. To fork a run, it starts your agent again and gives it the same answers, up to the moment of the fork. From there, everything is new. Replayed answers cost nothing.

This is only right if **the same answers lead your agent to the same requests**. ForkOdds replays the first run once to check this, compares every request during each replay, and stops with an explanation if one is different.

| It changes because of | What to do |
|---|---|
| The current time or date in a prompt | Nothing. ForkOdds ignores differences in dates and times |
| Random ids in a prompt | Use the case id, or a fixed random seed. Labels that the AI never sees, such as `metadata` and `user`, may differ |
| Random ids that protect against acting twice | Nothing, if the tool's `reference` setting names them. ForkOdds follows them |
| Something remembered from earlier runs | Start each run with empty storage |
| Several AI requests at the same time | Send them one after another. Several *tool* calls at the same time are fine |

If a copy crashes while it is brought back, ForkOdds tries again three times. If a run still can't be brought back, the test goes on with its ordinary runs only, and the report says so.

If you can't change it, `--repeats 0` still works. It counts disasters in ordinary runs, without forking. That needs more runs for rare ones.
