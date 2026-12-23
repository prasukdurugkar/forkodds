# Changes

## 0.1.1

- `pip install forkodds` is all you need. It now includes testing with a real AI and the team dashboard.

## 0.1.0

The first version.

- Test any agent from a settings file: a prompt with a model, a Python function, or a whole program in any language.
- Read tool lists from OpenAI, Anthropic, MCP and OpenAPI.
- Learn real failure rates from logs.
- Fork rare failures, with odds and a range that are checked against exact answers.
- Save disasters and play them again on every test.
- No verdict for an agent that crashes, refuses or does no work, and no pass for one that skips more than 1 in 10 of its tasks.
- A stop as soon as one of the agent's tool calls goes somewhere else, also when only some tools, or only repeated calls, do.
- A long test keeps its ordinary runs when an agent can't be brought back for forking.
- Compare versions, and stop a build when one is worse.
- A team dashboard with sign-in, roles, tokens and an activity list.
