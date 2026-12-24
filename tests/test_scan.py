"""Reading code: every way to act twice that the scan knows, next to code that is fine."""

import json
import re
import time
from pathlib import Path

import pytest

from forkodds.cli import main
from forkodds.scan import RULES, Scan, scan, show
from forkodds.scan.show import as_markdown
from forkodds.world import WorldError

STRIPE = "import stripe\nfrom langchain.tools import tool\n"
REFUND = "stripe.Refund.create(payment_intent=payment, amount=amount{key})"


def look(folder: Path, code: str, name: str = "agent.py") -> Scan:
    (folder / name).write_text(code, encoding="utf-8")
    return scan(folder)


def found(folder: Path, code: str, name: str = "agent.py") -> list[tuple[str, str, int]]:
    return [(f.level, f.rule, f.line) for f in look(folder, code, name).findings]


def tool(call: str, before: str = "", decorator: str = "@tool") -> str:
    lines = f"{before}\nreturn {call}".strip().splitlines()
    body = "\n".join(f"    {line}" for line in lines)
    return f"{STRIPE}{decorator}\ndef refund(ticket, payment, amount):\n{body}\n"


BAD_PYTHON = {
    "a tool without a key": (tool(REFUND.format(key="")), ("fix", "no-key", 5)),
    "a new key in the call": (
        "import uuid\n" + tool(REFUND.format(key=", idempotency_key=str(uuid.uuid4())")),
        ("fix", "new-key", 6),
    ),
    "a new key made before the call": (
        tool(REFUND.format(key=", idempotency_key=key"), 'key = f"r-{time.time()}"'),
        ("fix", "new-key", 6),
    ),
    "a key from two steps": (
        tool(REFUND.format(key=", idempotency_key=key"), "part = uuid4()\nkey = f'r-{part}'"),
        ("fix", "new-key", 7),
    ),
    "tenacity": (
        "import stripe\nfrom tenacity import retry\n@retry(stop=stop_after_attempt(3))\n"
        f"def refund(payment, amount):\n    {REFUND.format(key='')}\n",
        ("fix", "sent-again", 3),
    ),
    "tenacity around a function that calls another": (
        "import stripe\nfrom tenacity import retry\n"
        f"def pay_back(payment, amount):\n    {REFUND.format(key='')}\n"
        "@retry\ndef work(payment):\n    pay_back(payment, 5)\n",
        ("fix", "sent-again", 5),
    ),
    "a key that is new for each try": (
        "import stripe, backoff\n@backoff.on_exception(backoff.expo, Exception)\n"
        "def refund(payment, amount):\n    key = str(uuid4())\n"
        f"    {REFUND.format(key=', idempotency_key=key')}\n",
        ("fix", "sent-again", 2),
    ),
    "a loop": (
        "import requests\ndef refund(payment):\n    for attempt in range(3):\n        try:\n"
        "            return requests.post(f'https://pay.example/v1/{payment}/refund', timeout=5)\n"
        "        except requests.Timeout:\n            time.sleep(2)\n",
        ("look", "sent-again", 3),
    ),
    "a while loop": (
        "import httpx\ndef order(items):\n    tries = 0\n    while tries < 3:\n        try:\n"
        "            made = httpx.post('https://shop.example/orders', json=items)\n"
        "            break\n        except Exception:\n            tries += 1\n",
        ("look", "sent-again", 4),
    ),
    "LangChain's middleware for every tool": (
        tool(REFUND.format(key=""))
        + "agent = create_agent(m, tools=[refund], middleware=[ToolRetryMiddleware()])\n",
        ("fix", "sent-again", 6),
    ),
    "LangChain's middleware for the wrong tool": (
        tool(REFUND.format(key="")) + 'x = ToolRetryMiddleware(tools=["refund"])\n',
        ("fix", "sent-again", 6),
    ),
    "LangGraph's retry policy": (
        "import stripe\nfrom langgraph.types import RetryPolicy\ndef pay(state):\n"
        f"    payment, amount = state\n    {REFUND.format(key='')}\n"
        "graph.add_node('pay', pay, retry_policy=RetryPolicy(max_attempts=3))\n",
        ("fix", "sent-again", 6),
    ),
    "money before a pause": (
        "import stripe\nfrom langgraph.types import interrupt\ndef pay(state):\n"
        f"    payment, amount = state\n    {REFUND.format(key='')}\n    ok = interrupt('Fine?')\n",
        ("fix", "before-a-pause", 5),
    ),
    "a message before a pause": (
        "from langgraph.types import interrupt\ndef ask(state):\n"
        "    slack.chat_postMessage(channel='x', text='May I?')\n    ok = interrupt('Fine?')\n",
        ("fix", "before-a-pause", 3),
    ),
    "a promise to be repeatable": (
        tool(REFUND.format(key=""), decorator="@mcp.tool(annotations={'idempotentHint': True})"),
        ("fix", "wrong-promise", 3),
    ),
    "a promise to only read": (
        tool(
            REFUND.format(key=", idempotency_key=ticket"),
            decorator="@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))",
        ),
        None,
    ),
    "a timeout that is called a failure": (
        "import httpx\n@function_tool\ndef refund(payment):\n    try:\n"
        "        return httpx.post(f'https://pay.example/{payment}/refund').text\n"
        "    except httpx.TimeoutException:\n        return 'The refund failed. Try again.'\n",
        ("fix", "says-failed", 6),
    ),
    "one function for all tools": (
        "import stripe\nTOOLS = [{'name': 'refund', 'input_schema': {}}]\n"
        "def use(name, payment, amount):\n    if name == 'refund':\n"
        f"        return {REFUND.format(key='')}\n",
        ("fix", "no-key", 5),
    ),
    "one function with match": (
        "import stripe\nTOOLS = [{'name': 'refund', 'input_schema': {}}]\n"
        "def use(name, payment, amount):\n    match name:\n        case 'refund':\n"
        f"            return {REFUND.format(key='')}\n",
        ("fix", "no-key", 6),
    ),
    "a list of tools": (
        f"import stripe\ndef give_back(payment, amount):\n    return {REFUND.format(key='')}\n"
        "agent = Agent(tools=[give_back])\n",
        ("fix", "no-key", 3),
    ),
    "a tool that is a class": (
        "import razorpay\nclass Refund(BaseTool):\n    name: str = 'refund'\n"
        "    def _run(self, payment, amount):\n"
        "        return client.payment.refund(payment, {'amount': amount})\n",
        ("fix", "no-key", 5),
    ),
}


@pytest.mark.parametrize("name", BAD_PYTHON)
def test_finds_it_in_python(name: str, tmp_path: Path) -> None:
    code, expected = BAD_PYTHON[name]
    if expected is None:
        assert found(tmp_path, code) == []
    else:
        assert expected in found(tmp_path, code)


GOOD_PYTHON = {
    "a fixed key": tool(REFUND.format(key=', idempotency_key=f"refund-{ticket}"')),
    "a key made before": tool(REFUND.format(key=", idempotency_key=key"), "key = f'r-{ticket}'"),
    "uuid5 is the same each time": tool(
        REFUND.format(key=", idempotency_key=key"), "key = str(uuid5(NAMESPACE_URL, ticket))"
    ),
    "a full refund, which Stripe makes once": tool("stripe.Refund.create(payment_intent=payment)"),
    "Razorpay with a key in the headers": (
        "import razorpay\n@tool\ndef refund(ticket, payment, amount):\n"
        "    headers = {'X-Refund-Idempotency': f'refund-{ticket}'}\n"
        "    return client.payment.refund(payment, {'amount': amount}, headers=headers)\n"
    ),
    "a retry with one key for all tries": (
        "import stripe\ndef refund(payment, amount):\n    key = str(uuid4())\n"
        "    for attempt in range(3):\n        try:\n"
        f"            return {REFUND.format(key=', idempotency_key=key')}\n"
        "        except stripe.APIConnectionError:\n            time.sleep(1)\n"
    ),
    "a retry of a model": (
        "import requests\nfrom tenacity import retry\n@retry\ndef ask(messages):\n"
        "    return requests.post('https://api.openai.com/v1/messages', json=messages)\n"
    ),
    "a retry of a lookup": (
        "import requests\nfrom tenacity import retry\n@retry\ndef find(order):\n"
        "    return requests.post('https://shop.example/orders/search', json=order)\n"
    ),
    "a retry only after a rate limit": (
        "import stripe\nfrom tenacity import retry\n"
        "@retry(retry=retry_if_exception_type(stripe.RateLimitError))\n"
        f"def refund(payment, amount):\n    return {REFUND.format(key='')}\n"
    ),
    "a loop that goes on only after an error that somebody chose": (
        "import httpx\ndef order(x):\n    while True:\n        try:\n"
        "            return httpx.post('https://x.example/orders', json=x)\n"
        "        except ShopError as e:\n            if not e.sold_out:\n"
        "                raise\n            x = other(x)\n"
    ),
    "a loop that waits when it was too fast": (
        "import httpx\ndef order(x):\n    for attempt in range(3):\n        try:\n"
        "            return httpx.post('https://x.example/orders', json=x)\n"
        "        except RetryAfter as e:\n            time.sleep(e.wait)\n"
    ),
    "the main loop of a chat": (
        "def chat(bot):\n    while True:\n        try:\n            text = listen()\n"
        "            if text == 'bye':\n                break\n"
        "            bot.send_message(answer(text))\n        except Exception:\n"
        "            continue\n"
    ),
    "a ticket to log in": (
        "import httpx\ndef enter(x):\n    while True:\n        try:\n"
        "            return httpx.post('https://x.example/stream/ticket')\n"
        "        except Exception:\n            pass\n"
    ),
    "a loop that goes on only after a rate limit": (
        "import httpx\ndef order(x):\n    for attempt in range(3):\n        try:\n"
        "            return httpx.post('https://x.example/orders', json=x)\n"
        "        except ShopError as e:\n            if not e.rate_limited:\n"
        "                raise\n            time.sleep(e.wait)\n"
    ),
    "a loop over different payments": (
        "import requests\ndef refund_all(payments):\n    for i in range(len(payments)):\n"
        "        try:\n            r = requests.post(f'https://x.example/{payments[i]}/refund')\n"
        "            if r.ok:\n                return r\n"
        "        except Exception:\n            pass\n"
    ),
    "a loop that gives up": (
        "import requests\ndef refund(payment):\n    for attempt in range(3):\n        try:\n"
        "            return requests.post('https://pay.example/refund')\n"
        "        except Exception:\n            raise\n"
    ),
    "a pause before the money": (
        "import stripe\nfrom langgraph.types import interrupt\ndef pay(state):\n"
        f"    ok = interrupt('Fine?')\n    payment, amount = state\n    {REFUND.format(key='')}\n"
    ),
    "money or a pause, but not both": (
        "import stripe\nfrom langgraph.types import interrupt\ndef pay(payment, amount):\n"
        f"    if amount < 50:\n        return {REFUND.format(key='')}\n    interrupt('Fine?')\n"
    ),
    "a middleware for lookups": (
        tool(REFUND.format(key=", idempotency_key=ticket"))
        + 'x = ToolRetryMiddleware(tools=["show_refunds"])\n'
    ),
    "an honest answer to a timeout": (
        "import httpx\n@function_tool\ndef refund(ticket, payment):\n    try:\n"
        "        return httpx.post(f'https://pay.example/{payment}/refund',"
        " headers={'Idempotency-Key': ticket}).text\n"
        "    except httpx.TimeoutException:\n        return 'It failed. Try again.'\n"
    ),
    "a web server that gets orders": "@app.post('/orders')\ndef order(items):\n    return {}\n",
    "a model that writes a message": (
        "@tool\ndef send_message(text):\n"
        "    return client.messages.create(model='claude', messages=[], max_tokens=5)\n"
    ),
    "a payment that isn't confirmed": (
        f"{STRIPE}@tool\ndef start_payment(amount):\n"
        "    return stripe.PaymentIntent.create(amount=amount, currency='inr')\n"
    ),
}


@pytest.mark.parametrize("name", GOOD_PYTHON)
def test_leaves_good_python_alone(name: str, tmp_path: Path) -> None:
    assert found(tmp_path, GOOD_PYTHON[name]) == []


JS = 'import Stripe from "stripe";\nimport { tool } from "ai";\n'
NODE_REFUND = "stripe.refunds.create({ payment_intent: payment, amount }"
BAD_JAVASCRIPT = {
    "a tool without a key": (
        f"{JS}const refund = tool({{\n  description: 'x', inputSchema: z.object({{}}),\n"
        f"  execute: async ({{ payment, amount }}) => {NODE_REFUND}),\n}});\n",
        ("fix", "no-key", 5),
    ),
    "a new key": (
        f"{JS}export const refund = tool({{\n"
        "  execute: async ({ payment, amount }) => {\n    const key = crypto.randomUUID();\n"
        f"    return {NODE_REFUND}, {{ idempotencyKey: key }});\n  }},\n}});\n",
        ("fix", "new-key", 6),
    ),
    "p-retry": (
        f"{JS}async function refund(payment, amount) {{\n"
        f"  return pRetry(() => {NODE_REFUND}), {{ retries: 2 }});\n}}\n",
        ("fix", "sent-again", 4),
    ),
    "axios-retry": (
        'import axios from "axios";\nimport axiosRetry from "axios-retry";\n'
        "axiosRetry(axios, { retries: 3 });\n"
        "async function pay(id) { return axios.post(`https://p.example/${id}/refund`, {}); }\n",
        ("look", "sent-again", 3),
    ),
    "a loop": (
        "async function order(items) {\n  for (let i = 0; i < 3; i++) {\n    try {\n"
        "      return await fetch('https://shop.example/orders', { method: 'POST' });\n"
        "    } catch (e) {\n      await sleep(1000);\n    }\n  }\n}\n",
        ("look", "sent-again", 2),
    ),
    "an MCP server that promises too much": (
        'import Stripe from "stripe";\nserver.registerTool("refund", {\n'
        "  annotations: { idempotentHint: true },\n"
        f"}}, async ({{ payment, amount }}) => {NODE_REFUND}));\n",
        ("fix", "wrong-promise", 3),
    ),
    "an older MCP server": (
        'import Stripe from "stripe";\n'
        f'server.tool("refund", {{}}, async ({{ payment, amount }}) => {NODE_REFUND}));\n',
        ("fix", "no-key", 2),
    ),
    "one function for all tools": (
        'import Stripe from "stripe";\n'
        "const tools = [{ name: 'refund', description: 'x', input_schema: {} }];\n"
        "async function use(name, { payment, amount }) {\n  switch (name) {\n"
        f"    case 'refund':\n      return {NODE_REFUND});\n  }}\n}}\n",
        ("fix", "no-key", 6),
    ),
    "money before a pause": (
        'import Stripe from "stripe";\nimport { interrupt } from "@langchain/langgraph";\n'
        f"async function pay({{ payment, amount }}) {{\n  await {NODE_REFUND});\n"
        "  const ok = interrupt('Fine?');\n}\n",
        ("fix", "before-a-pause", 4),
    ),
}


@pytest.mark.parametrize("ending", ["ts", "tsx", "mjs"])
@pytest.mark.parametrize("name", BAD_JAVASCRIPT)
def test_finds_it_in_javascript(name: str, ending: str, tmp_path: Path) -> None:
    code, expected = BAD_JAVASCRIPT[name]
    assert expected in found(tmp_path, code, f"agent.{ending}")


GOOD_JAVASCRIPT = {
    "a fixed key": (
        f"{JS}const refund = tool({{\n  execute: async ({{ ticket, payment, amount }}) =>\n"
        f"    {NODE_REFUND}, {{ idempotencyKey: `refund-${{ticket}}` }}),\n}});\n"
    ),
    "a key from outside": (
        f"{JS}const refund = tool({{\n  execute: async ({{ payment, amount, idempotencyKey }}) =>\n"
        f"    {NODE_REFUND}, {{ idempotencyKey }}),\n}});\n"
    ),
    "a retry with one key for all tries": (
        f"{JS}async function refund(payment, amount) {{\n  const key = crypto.randomUUID();\n"
        f"  return pRetry(() => {NODE_REFUND}, {{ idempotencyKey: key }}));\n}}\n"
    ),
    "axios-retry for lookups only": (
        'import axios from "axios";\nimport axiosRetry from "axios-retry";\n'
        "axiosRetry(axios, { retryCondition: axiosRetry.isIdempotentRequestError });\n"
        "async function pay(id) { return axios.post(`https://p.example/${id}/refund`, {}); }\n"
    ),
    "a web server that gets orders": "app.post('/orders', async (req, res) => { res.json({}); });",
    "a key without a name, for the team's own client": (
        "server.registerTool('pay_out', {}, async (input) => {\n"
        "  return api.request('POST', '/v1/payouts', JSON.stringify(input), input.batchId);\n"
        "});\n"
    ),
    "settings that come from somewhere else": (
        "import Stripe from 'stripe';\nserver.tool('refund', {}, async (input) => {\n"
        "  return run((options) => stripe.refunds.create({\n"
        "    payment_intent: input.payment, amount: input.amount,\n  }, options));\n});\n"
    ),
    "a signed transaction": (
        "server.tool('send', {}, async (input) => connection.sendRawTransaction(input.tx));\n"
    ),
    "a loop that goes on only after a rate limit": (
        "async function order(x) {\n  for (let i = 0; ; i++) {\n    try {\n"
        "      return await axios.post('/orders', x);\n    } catch (e) {\n"
        "      if (!e.isRateLimited) throw e;\n      await sleep(e.wait);\n    }\n  }\n}\n"
    ),
    "a retry of a model": (
        "const ask = () => pRetry(() => fetch('https://api.anthropic.com/v1/messages',"
        " { method: 'POST' }));\n"
    ),
}


@pytest.mark.parametrize("name", GOOD_JAVASCRIPT)
def test_leaves_good_javascript_alone(name: str, tmp_path: Path) -> None:
    assert found(tmp_path, GOOD_JAVASCRIPT[name], "agent.ts") == []


def test_follows_a_call_into_another_file(tmp_path: Path) -> None:
    (tmp_path / "shop.py").write_text(
        f"import stripe\ndef give_back(payment, amount):\n    return {REFUND.format(key='')}\n",
        encoding="utf-8",
    )
    code = "from shop import give_back\n@tool\ndef refund(p, a):\n    return give_back(p, a)\n"
    result = look(tmp_path, code)
    assert [(f.file, f.line, f.rule) for f in result.findings] == [("shop.py", 3, "no-key")]
    assert [(t.name, t.does, t.state) for t in result.tools] == [
        ("refund", "a Stripe refund", "no key")
    ]


def test_a_line_that_somebody_allowed(tmp_path: Path) -> None:
    code = tool(REFUND.format(key="")).replace("    return", "    # forkodds: ok\n    return")
    result = look(tmp_path, code)
    assert result.findings == ()
    assert result.allowed == 1


def test_code_that_keeps_a_list_is_only_worth_a_look(tmp_path: Path) -> None:
    before = "if already_refunded(ticket):\n    return 'Done before.'"
    assert found(tmp_path, tool(REFUND.format(key=""), before)) == [("look", "no-key", 7)]


def test_leaves_out_tests_libraries_and_broken_files(tmp_path: Path) -> None:
    bad = tool(REFUND.format(key=""))
    for place in ("tests/a.py", "node_modules/a.py", ".venv/a.py", "env/a.py", "test_a.py"):
        file = tmp_path / place
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(bad, encoding="utf-8")
    (tmp_path / "env" / "pyvenv.cfg").touch()
    (tmp_path / "old.py").write_text("print 'hello'\n", encoding="utf-8")
    result = look(tmp_path, "x = 1\n")
    assert (result.read, result.unread, result.findings) == (1, ("old.py",), ())


def test_a_folder_that_is_not_there(tmp_path: Path) -> None:
    with pytest.raises(WorldError, match="There is no folder or file"):
        scan(tmp_path / "nowhere")


def test_our_own_examples_are_understood() -> None:
    result = scan(Path(__file__).parents[1] / "examples")
    assert {f.file.split("/")[-2] for f in result.findings if f.rule == "no-key"} == {
        "claude_agent", "langgraph_agent", "openai_agents", "razorpay_agent", "stripe_agent",
        "vercel_ai",
    }  # fmt: skip
    assert json.dumps(sorted(RULES))


def test_a_tool_that_is_only_described(tmp_path: Path) -> None:
    code = (
        "export const tools = [\n"
        '  { method: "post", name: "createBooking", url: "https://x.example/v2/bookings" },\n'
        '  { method: "post", name: "cancel", url: "https://x.example/v2/bookings/{id}/cancel" },\n'
        '  { method: "get", name: "bookings", url: "https://x.example/v2/bookings" },\n];\n'
    )
    result = look(tmp_path, code, "tools.ts")
    assert [(f.level, f.rule, f.line) for f in result.findings] == [("look", "no-key", 2)]
    assert [(t.name, t.does) for t in result.tools] == [("createBooking", "a booking")]


def test_lists_a_post_that_it_does_not_understand_but_does_not_judge_it(tmp_path: Path) -> None:
    code = "import httpx\n@tool\ndef sync(x):\n    return httpx.post('https://x.example/sync')\n"
    result = look(tmp_path, code)
    assert result.findings == ()
    assert [(t.name, t.does, t.state) for t in result.tools] == [("sync", "a POST", "no key")]


def test_a_client_that_may_know_better_is_only_worth_a_look(tmp_path: Path) -> None:
    code = "from tenacity import retry\n@retry\ndef buy(broker, x):\n    broker.create_order(x)\n"
    assert found(tmp_path, code) == [("look", "sent-again", 2)]


def run(monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int:
    monkeypatch.setattr("sys.argv", ["forkodds", "scan", *arguments])
    with pytest.raises(SystemExit) as end:
        main()
    assert isinstance(end.value.code, int)
    return end.value.code


def test_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "agent.py").write_text(tool(REFUND.format(key="")), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert run(monkeypatch) == 1
    said = capsys.readouterr().out
    assert "1 to fix." in said
    assert "agent.py:5  (no-key)" in said
    assert "forkodds init --for stripe" in said
    assert run(monkeypatch, "--report-only") == 0
    (tmp_path / "agent.py").write_text(GOOD_PYTHON["a fixed key"], encoding="utf-8")
    capsys.readouterr()
    assert run(monkeypatch) == 0
    said = capsys.readouterr().out
    assert "doesn't prove" in said
    assert "fixed key" in said


def test_the_files_for_other_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "agent.py").write_text(tool(REFUND.format(key="")), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert run(monkeypatch, "src", "--json", "--sarif", "o/a.sarif", "--markdown", "o/a.md") == 1
    said = json.loads(capsys.readouterr().out)
    assert said["findings"][0]["file"] == "src/agent.py"  # GitHub needs it from the top folder.
    sarif = json.loads((tmp_path / "o" / "a.sarif").read_text(encoding="utf-8"))
    [ran] = sarif["runs"]
    [result] = ran["results"]
    assert result["ruleId"] in {rule["id"] for rule in ran["tool"]["driver"]["rules"]}
    where = result["locations"][0]["physicalLocation"]
    assert where == {"artifactLocation": {"uri": "src/agent.py"}, "region": {"startLine": 5}}
    assert "ForkOdds scan: 1 to fix." in (tmp_path / "o" / "a.md").read_text(encoding="utf-8")


def test_markdown_cannot_be_written_by_the_code_that_is_read(tmp_path: Path) -> None:
    code = tool(REFUND.format(key=""), decorator='@tool(name="<img src=x>|[a](b)")')
    said = as_markdown(look(tmp_path, code))
    assert "<img" not in said
    assert "[a](b)" not in said


def test_a_folder_without_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, str(tmp_path)) == 3
    assert "no Python or JavaScript code" in capsys.readouterr().err


def test_a_call_in_another_thread(tmp_path: Path) -> None:
    code = (
        "import asyncio, stripe\n@tool\nasync def refund(payment, amount):\n"
        "    return await asyncio.to_thread(stripe.Refund.create, charge=payment, amount=amount)\n"
    )
    assert found(tmp_path, code) == [("fix", "no-key", 4)]


def test_a_server_with_its_own_way_to_add_tools(tmp_path: Path) -> None:
    code = (
        'registerCheckedTool(server, "refund", { description: "x" },\n'
        "  handle(async ({ id }) => fetch(`https://x.example/${id}/refund`,"
        " { method: 'POST' })));\n"
    )
    assert [(t.name, t.does) for t in look(tmp_path, code, "a.ts").tools] == [
        ("refund", "a refund")
    ]


def test_says_when_the_ai_chooses_the_key(tmp_path: Path) -> None:
    result = look(tmp_path, tool(REFUND.format(key=", idempotency_key=ticket")))
    assert [t.state for t in result.tools] == ["key from the AI or caller"]


def test_a_tool_named_like_the_function_that_it_calls(tmp_path: Path) -> None:
    (tmp_path / "orders.ts").write_text(
        "export async function createOrder(a) {\n  return axios.post(`/orders`, a);\n}\n",
        encoding="utf-8",
    )
    code = "server.registerTool('createOrder', {}, async (a) => createOrder(a));\n"
    assert [f.file for f in look(tmp_path, code, "index.ts").findings] == ["orders.ts"]


STORES = {
    "agent.py": "@tool\ndef book(at):\n    supabase.table('bookings').insert(at).execute()\n",
    "sql.py": "@tool\ndef book(at):\n    db.execute('INSERT INTO bookings VALUES (?)', (at,))\n",
    "a.ts": "server.tool('book', {}, async ({ at }) => prisma.booking.create({ data: { at } }));\n",
    "b.ts": "server.tool('book', {}, async (x) => supabase.from('bookings').insert(x));\n",
}


@pytest.mark.parametrize("name", STORES)
def test_a_booking_in_the_teams_own_database(name: str, tmp_path: Path) -> None:
    [finding] = look(tmp_path, STORES[name], name).findings
    assert (finding.level, finding.rule) == ("look", "no-key")
    assert "unique" in finding.fix


def test_a_database_that_refuses_a_second_booking(tmp_path: Path) -> None:
    code = STORES["sql.py"].replace("(?)'", "(?) ON CONFLICT DO NOTHING'")
    assert found(tmp_path, code) == []


def test_sending_the_details_of_an_order_is_a_message(tmp_path: Path) -> None:
    code = "@tool\ndef remind(i):\n    shop.post(f'/orders/{i}/send_order_details')\n"
    result = look(tmp_path, code)
    assert result.findings == ()
    assert [t.does for t in result.tools] == ["a message"]


def test_reads_the_projects_own_client_instead_of_guessing_by_its_name(tmp_path: Path) -> None:
    client = (
        "class Shop:\n    def create_order(self, items, ticket):\n"
        "        return self.http.post('/orders', headers={'Idempotency-Key': f'o-{ticket}'})\n"
    )
    (tmp_path / "shop.py").write_text(client, encoding="utf-8")
    code = "@tool\ndef order(items, ticket):\n    return shop.create_order(items, ticket)\n"
    result = look(tmp_path, code)
    assert result.findings == ()
    assert [(t.does, t.state) for t in result.tools] == [("an order", "fixed key")]


def test_settings_made_here_have_no_key_if_we_see_none(tmp_path: Path) -> None:
    code = (
        "import Stripe from 'stripe';\nserver.tool('refund', {}, async (input) => {\n"
        "  const options = { stripeAccount: input.shop };\n"
        "  return stripe.refunds.create({ charge: input.id, amount: input.sum }, options);\n});\n"
    )
    assert found(tmp_path, code, "agent.ts") == [("fix", "no-key", 4)]


def test_a_loop_that_stops_after_some_tries_still_repeats(tmp_path: Path) -> None:
    code = (
        "import httpx\ndef order(x):\n    for attempt in range(3):\n        try:\n"
        "            return httpx.post('https://x.example/orders', json=x)\n"
        "        except Exception:\n            if attempt == 2:\n                raise\n"
    )
    assert found(tmp_path, code) == [("look", "sent-again", 3)]


def test_an_order_that_nobody_has_paid_is_only_worth_a_look(tmp_path: Path) -> None:
    code = (
        "import httpx\nfrom tenacity import retry\n@retry\ndef create(x):\n"
        "    return httpx.post('https://api.razorpay.com/v1/orders', json=x)\n"
    )
    assert found(tmp_path, code) == [("look", "sent-again", 3)]


def test_a_loop_around_stripe_is_something_to_fix(tmp_path: Path) -> None:
    code = (
        "import stripe\ndef pay_back(payment, amount):\n    for attempt in range(3):\n"
        "        try:\n"
        "            return stripe.Refund.create(payment_intent=payment, amount=amount)\n"
        "        except Exception:\n            pass\n"
    )
    assert found(tmp_path, code) == [("fix", "sent-again", 3)]


def test_a_client_with_its_own_way_to_send(tmp_path: Path) -> None:
    code = (
        "class Shop:\n    def create_refund(self, order, amount):\n"
        "        return self._make_request('POST', f'orders/{order}/refunds.json', amount)\n"
        "@tool\ndef refund(order, amount):\n    return shop.create_refund(order, amount)\n"
    )
    assert found(tmp_path, code) == [("look", "no-key", 3)]


def test_an_order_with_its_own_id_is_refused_the_second_time(tmp_path: Path) -> None:
    code = (
        "@tool\ndef order(basket):\n    db.execute('insert into orders (id, item) values (?, ?)',"
        " (basket.id, basket.item))\n"
    )
    assert found(tmp_path, code) == []
    code = code.replace("basket.id", "uuid.uuid4()")
    assert found(tmp_path, code) == [("look", "no-key", 3)]


@pytest.mark.parametrize(
    ("name", "does"),
    [
        ("create_payment_policy", "a POST"),
        ("create_order_task", "a POST"),
        ("withdraw_offer_by_group", "a POST"),
        ("create_order_for_customer", "an order"),
        ("process_refund_request", "a refund"),
        ("refund_order", "a refund"),
        ("pay_invoice", "a payment"),
        ("submitOrder", "an order"),
    ],
)
def test_the_last_word_says_what_it_is(name: str, does: str, tmp_path: Path) -> None:
    code = f"@tool\ndef {name}(x):\n    return requests.post(URL, json=x)\n"
    assert [tool.does for tool in look(tmp_path, code).tools] == [does]


def test_a_browser_that_is_steered_sends_no_mail(tmp_path: Path) -> None:
    code = "@tool\ndef search(x):\n    session.send('Page.navigate', x)\n    server.send(x)\n"
    assert look(tmp_path, code).tools == ()


def test_an_offer_that_is_withdrawn_moves_no_money(tmp_path: Path) -> None:
    code = "@tool\ndef end(x):\n    return requests.post('https://x.example/offer/1/withdraw')\n"
    assert [tool.does for tool in look(tmp_path, code).tools] == ["a POST"]
    code = code.replace("/offer/1", "/account/1")
    assert [tool.does for tool in look(tmp_path, code).tools] == ["a withdrawal"]


@pytest.mark.parametrize("key", ["clientOrderId", "external_id", "confirmation_id"])
def test_other_names_for_a_key(key: str, tmp_path: Path) -> None:
    code = f"@tool\ndef buy(x, {key}):\n    return shop.create_order(x, {key}={key})\n"
    assert found(tmp_path, code) == []
    assert found(tmp_path, code.replace(f", {key}={key}", "")) == [("look", "no-key", 3)]


BAD = tool(REFUND.format(key=""))
SAMPLES = re.findall(
    r"^=== (.+?) === (.+)\n((?:(?!=== ).*\n?)*)",
    (Path(__file__).parent / "scan_samples.txt").read_text(encoding="utf-8"),
    re.MULTILINE,
)


@pytest.mark.parametrize(("name", "expected", "code"), SAMPLES, ids=[s[0] for s in SAMPLES])
def test_samples(name: str, expected: str, code: str, tmp_path: Path) -> None:
    result = found(tmp_path, code, f"agent.{name.rsplit('.', 1)[1]}")
    said = ", ".join(f"{level} {rule} {line}" for level, rule, line in result)
    assert (said or "good") == expected


PAY = "@tool\ndef pay(a):\n    stripe.Payout.create(amount=a)"
ALLOWED = {
    "at the end": (f"import stripe\n{PAY}  # forkodds: ok\n", 0),
    "above": (f"import stripe\n{PAY}\n".replace("    s", "    # forkodds: ok\n    s"), 0),
    "above, with a reason in two lines": (
        f"import stripe\n{PAY}\n".replace("    s", "    # forkodds: ok, since\n    # x\n    s"),
        0,
    ),
    "after a call in many lines": (
        f"import stripe\n{PAY}  # forkodds: ok\n".replace(
            "(amount=a)", "(\n        amount=a\n    )"
        ),
        0,
    ),
    "only for the line before": (
        f"import stripe\n{PAY}  # forkodds: ok\n    stripe.Transfer.create(amount=a)\n",
        1,
    ),
    "in a text": (
        f"import stripe\n{PAY}\n".replace("    s", "    x = '# forkodds: ok'\n    s"),
        1,
    ),
    "after a strange line break": (f"import stripe\n\x0c\n{PAY}  # forkodds: ok\n", 0),
}


@pytest.mark.parametrize("name", ALLOWED)
def test_where_the_comment_counts(name: str, tmp_path: Path) -> None:
    code, left = ALLOWED[name]
    result = look(tmp_path, code)
    assert (len(result.findings), result.allowed) == (left, 0 if name == "in a text" else 1)


def test_the_comment_in_javascript(tmp_path: Path) -> None:
    call = "stripe\n  .refunds\n  .create({ payment_intent: payment, amount })"
    code = (
        "import Stripe from 'stripe';\n// forkodds: ok, our own list\n"
        f"server.tool('refund', {{}}, async ({{ payment, amount }}) => {call});\n"
    )
    assert look(tmp_path, code, "agent.ts").allowed == 1
    assert look(
        tmp_path, code.replace("//", "x = '//").replace("list", "list'"), "agent.ts"
    ).findings


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("big.PY", BAD.encode()),
        ("wide.py", BAD.encode("utf-16")),
        ("marked.py", b"\xef\xbb\xbf" + BAD.encode()),
        ("old.py", BAD.replace("\n", "\r").encode()),
    ],
)
def test_reads_files_from_every_editor(name: str, data: bytes, tmp_path: Path) -> None:
    (tmp_path / name).write_bytes(data)
    assert [f.rule for f in scan(tmp_path).findings] == ["no-key"]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("broken.py", "def ("),
        ("broken.ts", "const = = {{{"),
        ("deep.py", "x = " + "-" * 20_000 + "1"),
        ("zero.js", "a\0b"),
        ("notes.ipynb", "{}"),
        ("page.vue", "<script></script>"),
        ("README.md", "# Hello"),
    ],
)
def test_never_says_fine_about_code_it_did_not_understand(
    name: str,
    text: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / name).write_text(text, encoding="utf-8")
    assert run(monkeypatch, str(tmp_path)) == 3
    assert run(monkeypatch, str(tmp_path / name)) == 3
    assert "Nothing to fix" not in capsys.readouterr().out


def test_names_the_files_it_could_not_read(tmp_path: Path) -> None:
    (tmp_path / "broken.py").write_text("def (", encoding="utf-8")
    (tmp_path / "half.ts").write_text("const x = 1;\nconst = = {", encoding="utf-8")
    result = look(tmp_path, "x = 1\n")
    assert (result.unread, result.partly) == (("broken.py",), ("half.ts",))
    for text in (show.as_text(result), show.as_markdown(result)):
        assert "broken.py" in text
        assert "half.ts" in text


def test_a_link_that_leads_back_is_read_once(tmp_path: Path) -> None:
    (tmp_path / "inside").mkdir()
    try:
        (tmp_path / "inside" / "again").symlink_to(tmp_path, target_is_directory=True)
        (tmp_path / "link.py").symlink_to(tmp_path / "agent.py")
    except OSError:
        pytest.skip("This computer allows no links.")
    assert len(look(tmp_path, BAD).findings) == 1
    assert len(scan(tmp_path / "link.py").findings) == 1


def test_functions_that_call_each_other_take_no_time(tmp_path: Path) -> None:
    code = "import stripe\ndef f0(a):\n    stripe.Payout.create(amount=a)\n"
    for n in range(1, 40):
        code += f"def f{n}(a):\n" + f"    f{n - 1}(a)\n" * 4
    started = time.monotonic()
    look(tmp_path, f"{code}@tool\ndef pay(a):\n    f39(a)\n")
    assert time.monotonic() - started < 10


def test_names_in_sarif_are_addresses(tmp_path: Path) -> None:
    result = look(tmp_path, BAD, "my agent #1.py")
    assert '"uri": "my%20agent%20%231.py"' in show.as_sarif(result)


def test_a_result_that_cannot_be_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    look(tmp_path, BAD)
    assert run(monkeypatch, str(tmp_path), "--sarif", str(tmp_path)) == 3


@pytest.mark.parametrize(
    ("code", "fix"),
    [
        (BAD, 'stripe.Refund.create(..., idempotency_key=f"refund-{claim_id}")'),
        (
            "from stripe import StripeClient\nclient = StripeClient('x')\n@tool\n"
            "def refund(p, a):\n"
            "    client.v1.refunds.create({'payment_intent': p, 'amount': a})\n",
            'client.v1.refunds.create({...}, options={"idempotency_key": f"refund-{claim_id}"})',
        ),
        (
            "import razorpay\n@tool\ndef refund(p, a):\n"
            "    client.refund.create({'payment_id': p, 'amount': a})\n",
            'headers={"X-Refund-Idempotency": f"refund-claim-{claim_id}"})',
        ),
    ],
)
def test_the_fix_fits_the_client(code: str, fix: str, tmp_path: Path) -> None:
    finding = look(tmp_path, code).findings[0]
    assert fix in f"{finding.fix} {finding.code}"


PROGRESS = """
server.registerTool("wait", {annotations: {readOnlyHint: true}}, async ({id}, extra) => {
  await extra.sendNotification({method: "notifications/progress", params: {progress: 1}});
  return client.wait(id);
});
"""


def test_telling_a_program_how_far_it_is_sends_no_message(tmp_path: Path) -> None:
    assert found(tmp_path, PROGRESS, "server.ts") == []
    assert found(tmp_path, PROGRESS.replace("notifications/progress", "sms"), "server.ts")


IN_TABLE = 'db.table("orders").insert({"items": ctx.cart, "address": address}).execute()'


def test_a_key_that_is_only_made_when_none_was_given(tmp_path: Path) -> None:
    helper = "import uuid\ndef new_id():\n    return str(uuid.uuid4())\n"
    refund = tool(REFUND.format(key=", idempotency_key={}")).replace("amount)", "amount, key=None)")
    given = found(tmp_path, helper + refund.format("key or new_id()"))
    assert "new-key" not in [rule for _, rule, _ in given]
    assert "new-key" in [rule for _, rule, _ in found(tmp_path, helper + refund.format("new_id()"))]


@pytest.mark.parametrize(
    ("order", "emptied", "count"),
    [
        (IN_TABLE, "ctx.cart = []", 0),
        (IN_TABLE, "ctx.cart.clear()", 0),
        (IN_TABLE, "ctx.done = []", 1),
        # Without an answer, the basket is still full.
        ('requests.post("https://shop.example/orders", json=dict(x=1))', "ctx.cart = []", 1),
    ],
)
def test_an_order_that_uses_up_the_basket(
    order: str, emptied: str, count: int, tmp_path: Path
) -> None:
    code = f"""
import requests
@tool
def place_order(ctx, address):
    if not ctx.cart:
        return "Your basket is empty."
    {order}
    {emptied}
    return "Ordered."
"""
    assert len(found(tmp_path, code)) == count


def test_an_ai_that_is_told_to_stop_does_not_try_again(tmp_path: Path) -> None:
    code = """
import requests
@tool
def create_booking(slot):
    try:
        requests.post("https://desk.example/bookings", json=dict(slot=slot))
    except Exception:
        return "The booking failed. {then}"
    return "Booked."
"""
    stop = code.replace("{then}", "Apologise and say that the team will call.")
    again = code.replace("{then}", "Try again.")
    assert "says-failed" not in [rule for _, rule, _ in found(tmp_path, stop)]
    assert "says-failed" in [rule for _, rule, _ in found(tmp_path, again)]


def test_a_file_with_a_broken_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    try:
        look(tmp_path, tool(REFUND.format(key="")), "caf\udce9.py")
    except (OSError, ValueError):
        pytest.skip("This computer allows no such names.")
    out = tmp_path / "out"
    files = ("--sarif", str(out / "a.sarif"), "--markdown", str(out / "a.md"))
    assert run(monkeypatch, str(tmp_path), *files) == 1
    assert "caf?.py" in capsys.readouterr().out
