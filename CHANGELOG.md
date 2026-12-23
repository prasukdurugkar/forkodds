# Changes

## Next version

- The page of `forkodds serve` can test your own agent. It finds the agent in your folder, says what is missing, and tests it with a pretend Stripe or Razorpay. If you have no agent, it makes a small one.
- Every report says how to fix what it found: "How to fix this", with code to copy. It does so when the steps show a cause that ForkOdds knows.
- After a change, the page plays the mistakes of the last test again with the same bad luck, and says whether they are gone.
- `forkodds serve` also starts without a Claude key.

## 0.2.0

- A pretend Stripe and a pretend Razorpay are built in: `forkodds init --for stripe`. Test a refund agent without describing any tools.
- Agents that use the official `stripe` and `razorpay` libraries work by changing only the address.
- The free pretend AI now also does refunds through Stripe and Razorpay.
- Two new examples: a refund agent with Stripe's library, and one with Razorpay's.

## 0.1.2

- An agent that tells its AI the time can now be forked. Differences in dates and times are ignored.
- So can an agent that lists the results of parallel tool calls in the order they finished.
- The report says what the agent did each time a call got no answer, also when nothing went wrong.
- A new example tests goose, an open-source agent, with the tools of Razorpay's official MCP server.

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
