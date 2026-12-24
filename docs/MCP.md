# Let your AI assistant use ForkOdds

Claude Code, Codex, Gemini CLI, Cursor and other assistants can use ForkOdds by themselves. You connect it once. Then you can say:

> Crash-test my agent with ForkOdds. If it makes a mistake, fix my code and check it again.

The assistant finds your agent, sets up the test, runs it, reads what went wrong, and knows how to fix it. This works through MCP, the common language between assistants and tools. No page and no commands to learn.

## Connect it

First install ForkOdds: `pip install forkodds`. Then tell your assistant, in your agent's folder:

| Assistant | Command |
|---|---|
| Claude Code | `claude mcp add forkodds -- forkodds mcp` |
| Codex | `codex mcp add forkodds -- forkodds mcp` |
| Gemini CLI | `gemini mcp add forkodds forkodds mcp` |

Everybody else asks for a command and its arguments. The command is `forkodds`, and the argument is `mcp`. Most of them read a file like this. In a project, Claude Code and VS Code look for it under the name `.mcp.json`:

```json
{
  "mcpServers": {
    "forkodds": { "command": "forkodds", "args": ["mcp"] }
  }
}
```

An app that has no project open, such as Claude Desktop, needs to know the folder: `"args": ["mcp", "--folder", "C:/work/my-agent"]`.

If your assistant can't find `forkodds`, it is installed in an environment that isn't active. Run `forkodds mcp` in your terminal. It prints the commands with the full path.

## Keys

The free pretend AI needs no key. To test your real agent, ForkOdds needs your AI key in the environment variable `FORKODDS_CLAUDE_KEY` (Claude) or `FORKODDS_SERVER_KEY` (OpenAI and others). Set it before you start the assistant. **Never paste a key into the chat.**

Some assistants hide keys from the tools they start. Name the variable, and it gets through. The key itself is in none of these files:

Codex, in `~/.codex/config.toml`:

```toml
[mcp_servers.forkodds]
command = "forkodds"
args = ["mcp"]
env_vars = ["FORKODDS_CLAUDE_KEY"]
```

Gemini CLI, in `.gemini/settings.json`:

```json
{
  "mcpServers": {
    "forkodds": {
      "command": "forkodds",
      "args": ["mcp"],
      "env": { "FORKODDS_CLAUDE_KEY": "$FORKODDS_CLAUDE_KEY" }
    }
  }
}
```

## What it can do

| Tool | What it does |
|---|---|
| `check_project` | Finds your agent, and says what is missing. Changes nothing. |
| `scan_code` | Reads your code, and shows the lines that can do something twice. Free. [More](SCAN.md) |
| `set_up_test` | Writes `forkodds.toml`, or copies a small example agent. Never overwrites one. |
| `run_test` | Runs a test. `quick` is 20 runs under stress, `full` measures the odds. |
| `test_result` | Waits for a test that takes longer. |
| `stop_test` | Stops it. |
| `show_report` | Shows a bad run step by step, the cause, and the code that fixes it. |
| `save_failures` | Saves the mistakes, so that every later test plays them again. |

A quick test makes 1 in 4 calls time out, so that mistakes show soon. It can't tell how often they happen in real life. For ready-made jobs you can do the same in a terminal: `forkodds test --stress`.

## What it can't do

- **Spend more than you allow.** All real tests of one session together stop at $5. Change it with `forkodds mcp --max-dollars 2`. The assistant can lower the limit of a test, but never raise it. A test that breaks off counts as all it could have cost. If ForkOdds doesn't know the price of your agent's AI, it refuses to start until the settings have a price or `max_tokens`.
- **Leave your project.** It only reads and writes in the folder where it was started, or in `--folder`. Your agent itself is a normal program and can do what it always can. [Keep it away from your real systems](AGENTS.md#keep-the-test-away-from-your-real-systems).
- **Go on without you.** When you close the assistant, a running test is stopped.

The assistant's own work is billed by its own company, as always. That isn't in this limit.

Look at what your assistant changed before you trust it. It could make a test pass by changing `forkodds.toml` instead of the agent. ForkOdds asks it not to, but can't prevent it.

## What we tried

**Claude Code, the whole way.** We gave Claude Code (version 2.1.301, with Claude Sonnet 5.5) a folder with the small agent from [`examples/razorpay_agent`](../examples/razorpay_agent) and nothing else, and wrote one sentence: crash-test it, and if it makes a mistake, fix it and check. It took 3 minutes and 23 seconds:

1. It set up the test and ran 20 days under stress. On 2 of them, a customer was refunded twice.
2. It saved both mistakes, and gave every refund a fixed key: one change in `agent.py`.
3. It tested again. The same bad luck did no harm in 10 of 10 tries for each mistake, and 0 of 20 days went wrong.

The tests cost about $0.08, and Claude Code's own work about $0.04. This was one try on a small agent with a mistake that ForkOdds knows well. 0 of 20 doesn't prove that it never happens again.

**Codex** (0.180.0): it connected, found the tools, and ran a free test. We had no account for it, so we called the tools through Codex ourselves, and don't know how well its AI uses them.

**Gemini CLI** (0.46.0): it connected. We ran no test with it.

**The official MCP library for Python** (2.4.1): it ran tests with the newest version of MCP, 2026-07-28, and with the one before, 2025-11-25.

We didn't try Cursor, VS Code or Claude Desktop.

## If something doesn't work

- **"The test is still running."** That is normal. One call waits up to 45 seconds, because some assistants give up after 60. The assistant then asks again with `test_result`.
- **The assistant doesn't see ForkOdds.** Start it again after connecting. `claude mcp list`, `codex mcp list` and `gemini mcp list` show whether it is connected. Gemini CLI only starts tools in a folder that you trust.
- **"Not installed", but it is.** ForkOdds starts your agent with the Python of the active environment, or else with the one in your project's `.venv`. Set `FORKODDS_PYTHON` for another one.
