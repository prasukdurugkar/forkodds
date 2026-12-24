"""What an AI assistant sees when it uses ForkOdds."""

import io
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from forkodds import cli
from forkodds.assistant import INSTRUCTIONS, MOST_TEXT, TOOLS, Assistant, Running
from forkodds.mcp import META, NEWEST, Asked, Protocol, talk

ECHO = {"name": "echo", "description": "Says it back", "inputSchema": {"type": "object"}}
MODERN = {f"{META}protocolVersion": NEWEST, f"{META}clientCapabilities": {}}


def echo(name: str, given: Mapping[str, Any], asked: Asked) -> tuple[str, bool]:
    if given.get("wait"):
        asked.tell("waiting")
        asked.cancelled.wait(5)
    if given.get("crash"):
        raise RuntimeError("broken")
    return str(given.get("text")), bool(given.get("fail"))


def ask(method: str, **params: Any) -> dict[str, Any]:
    answer = Protocol([ECHO], echo, "How to").answer(
        {"jsonrpc": "2.0", "id": 7, "method": method, "params": params}
    )
    assert answer is not None
    assert answer["id"] == 7
    return answer


def test_an_older_client_says_hello_first() -> None:
    hello = ask("initialize", protocolVersion="2025-06-18", capabilities={})["result"]
    assert hello["protocolVersion"] == "2025-06-18"
    assert hello["capabilities"] == {"tools": {}}
    assert hello["serverInfo"]["name"] == "forkodds"
    assert hello["instructions"] == "How to"
    # One that asks for a version nobody knows gets the newest one that has a hello.
    assert ask("initialize", protocolVersion="1999")["result"]["protocolVersion"] == "2025-11-25"
    assert ask("ping")["result"] == {}
    assert ask("tools/list")["result"] == {"tools": [ECHO]}


def test_a_new_client_sends_its_version_with_every_request() -> None:
    found = ask("server/discover", _meta=MODERN)["result"]
    assert found["supportedVersions"][0] == NEWEST
    assert found["resultType"] == "complete"
    assert found["_meta"][f"{META}serverInfo"]["name"] == "forkodds"
    tools = ask("tools/list", _meta=MODERN)["result"]
    assert tools["tools"] == [ECHO]
    assert {"resultType", "ttlMs", "cacheScope"} <= tools.keys()
    said = ask("tools/call", name="echo", arguments={"text": "₹5"}, _meta=MODERN)["result"]
    assert said == {
        "resultType": "complete",
        "content": [{"type": "text", "text": "₹5"}],
        "isError": False,
    }


def test_a_request_that_makes_no_sense_gets_the_right_error() -> None:
    assert ask("server/discover")["error"]["code"] == -32602
    old = ask("tools/list", _meta=MODERN | {f"{META}protocolVersion": "1900-01-01"})["error"]
    assert old["code"] == -32022
    assert old["data"]["requested"] == "1900-01-01"
    assert NEWEST in old["data"]["supported"]
    no_capabilities = {f"{META}protocolVersion": NEWEST}
    assert ask("tools/list", _meta=no_capabilities)["error"]["code"] == -32602
    assert ask("ping", _meta=MODERN)["error"]["code"] == -32601  # It is gone in this version.
    assert ask("prompts/list")["error"]["code"] == -32601
    assert ask("tools/call", name="other")["error"]["code"] == -32602
    assert ask("tools/call", name="echo", arguments=[1])["error"]["code"] == -32602
    protocol = Protocol([ECHO], echo)
    assert protocol.answer({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert protocol.answer({"jsonrpc": "2.0", "id": 1, "result": {}}) is None
    nonsense: tuple[Any, ...] = ([], "text", 5, {}, {"id": 1})
    for strange in nonsense:
        answer = protocol.answer(strange)
        assert answer
        assert answer["error"]["code"] == -32600


def conversation(*lines: bytes) -> list[dict[str, Any]]:
    said = io.BytesIO()
    done = threading.Event()

    def read() -> Iterator[bytes]:
        yield from lines
        done.wait(1.0)  # Tools answer from their own threads.

    talk(Protocol([ECHO], echo), read(), said)  # type: ignore[arg-type]
    return [json.loads(line) for line in said.getvalue().splitlines()]


def use(id: int, token: str = "", **inputs: Any) -> bytes:
    params: dict[str, Any] = {"name": "echo", "arguments": inputs}
    if token:
        params["_meta"] = {"progressToken": token}
    request = {"jsonrpc": "2.0", "id": id, "method": "tools/call", "params": params}
    return json.dumps(request).encode() + b"\n"


def test_one_slow_tool_does_not_hold_up_the_others() -> None:
    ping = b'{"jsonrpc":"2.0","id":2,"method":"ping"}\n'
    cancel = b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":1}}\n'
    said = conversation(use(1, token="t", wait=True), ping, cancel, use(3, text="line\nbreak"))
    ids = [message.get("id") for message in said]
    assert 2 in ids
    assert 3 in ids
    assert 1 not in ids, "nobody waits for an answer to a cancelled request"
    told = [m["params"] for m in said if m.get("method") == "notifications/progress"]
    assert told in ([], [{"progressToken": "t", "progress": 1, "message": "waiting"}])


def test_broken_messages_and_broken_tools_do_not_end_the_conversation() -> None:
    cancel = b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":[1]}}\n'
    said = conversation(b"not json\n", b"\n", b"\xff\xfe\n", cancel, use(1, crash=True))
    assert [message["error"]["code"] for message in said] == [-32700, -32700, -32603]


# What the tools do.


@pytest.fixture
def assistant(tmp_path: Path) -> Iterator[Assistant]:
    helper = Assistant(tmp_path, max_dollars=1.0, patience=60)
    yield helper
    helper.close()


def said(assistant: Assistant, name: str, **inputs: Any) -> str:
    text, failed = assistant.call(name, inputs, Asked())
    assert not failed, text
    return text


def refused(assistant: Assistant, name: str, **inputs: Any) -> str:
    text, failed = assistant.call(name, inputs, Asked())
    assert failed, text
    return text


SMALL = "[test]\nruns = 40\nforks = 40\nrepeats = 5\n"


def small_job(folder: Path, more: str = "") -> None:
    job = '[job]\nworld = "razorpay"\n[payments]\nno_answer = 0.3\n'
    (folder / "forkodds.toml").write_text(f"{job}{more}{SMALL}", encoding="utf-8")


def test_an_assistant_can_do_everything_from_setting_up_to_saving_failures(
    assistant: Assistant, tmp_path: Path
) -> None:
    assert "Use set_up_test" in said(assistant, "check_project")
    assert "forkodds.toml" in refused(assistant, "run_test")
    assert "pretend Razorpay" in said(assistant, "set_up_test", company="razorpay")
    assert "already" in refused(assistant, "set_up_test", company="stripe")
    small_job(tmp_path)
    assert "Refunds through Razorpay" in said(assistant, "check_project")

    first = said(assistant, "run_test", agent="pretend", size="full")
    assert "A disaster in" in first
    assert "How to fix this" in first
    assert "X-Refund-Idempotency" in first
    assert "Used in this session: $0" in first
    assert said(assistant, "test_result") == first

    story = said(assistant, "show_report")
    assert "In truth:" in story
    assert "This is where the harm was done." in story

    assert "Saved forkodds-failures/" in said(assistant, "save_failures")
    assert "already saved" in said(assistant, "save_failures")
    report = next((tmp_path / "forkodds-reports").glob("*.json"))
    name = report.relative_to(tmp_path).as_posix()
    again = said(assistant, "run_test", agent="pretend", compare_with=name)
    assert "a disaster that was found before still happens" in again
    assert "Compared:" in again
    assert "only a first look" in again
    assert "stress test" in again
    assert "stress test" not in first
    assert "different settings" in again
    assert "Before you change the code, use save_failures" in first
    assert "Saved failures" in said(assistant, "check_project")


def test_it_finds_an_agent_and_connects_it(
    assistant: Assistant, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = (
        "import os, sys\nimport stripe, anthropic\ntask = sys.stdin.read()\n"
        'stripe.api_base = os.environ.get("STRIPE_API_BASE", stripe.api_base)\n'
        'stripe.api_key = os.environ["STRIPE_API_KEY"]\nMODEL = "claude-haiku-5-5"\n'
    )
    monkeypatch.setattr("forkodds.myagent._not_installed", lambda file, start: [])
    (tmp_path / "one.py").write_text(code, encoding="utf-8")
    (tmp_path / "two.py").write_text(code, encoding="utf-8")
    assert "one.py, two.py" in said(assistant, "check_project")
    assert "one.py, two.py" in refused(assistant, "set_up_test")
    assert "python two.py" in said(assistant, "set_up_test", agent="two.py")
    assert 'start = "python two.py"' in (tmp_path / "forkodds.toml").read_text(encoding="utf-8")


def test_code_that_would_reach_the_real_company_is_not_connected(
    assistant: Assistant, tmp_path: Path
) -> None:
    code = 'import stripe, anthropic\nstripe.api_key = "x"\n'
    (tmp_path / "agent.py").write_text(code, encoding="utf-8")
    assert "Solve this first" in refused(assistant, "set_up_test")
    assert not (tmp_path / "forkodds.toml").exists()


def test_it_stays_in_its_folder(assistant: Assistant, tmp_path: Path) -> None:
    (tmp_path.parent / "outside.json").write_text("{}", encoding="utf-8")
    for place in ("..", str(tmp_path.parent), "a/../../.."):
        assert "outside of" in refused(assistant, "check_project", folder=place)
        assert "outside of" in refused(assistant, "run_test", folder=place)
        assert "outside of" in refused(assistant, "set_up_test", folder=place, company="stripe")
    assert "outside of" in refused(assistant, "show_report", report="../outside.json")
    assert "outside of" in refused(assistant, "save_failures", report="../outside.json")
    assert "outside of" in refused(assistant, "set_up_test", tools_file="../outside.json")


def test_a_wrong_input_gets_an_answer_that_helps(assistant: Assistant, tmp_path: Path) -> None:
    small_job(tmp_path)
    assert "There are: folder" in refused(assistant, "check_project", path=".")
    assert "quick, full" in refused(assistant, "run_test", size="huge")
    assert "above 0" in refused(assistant, "run_test", max_dollars=-1)
    assert "above 0" in refused(assistant, "run_test", max_dollars=True)
    assert "must be a text" in refused(assistant, "run_test", folder=5)
    assert "No test was started" in refused(assistant, "test_result")
    assert "no report" in refused(assistant, "show_report")
    (tmp_path / "other.json").write_text('{"a": 1}', encoding="utf-8")
    assert "not a report" in refused(assistant, "show_report", report="other.json")
    (tmp_path / "forkodds.toml").write_text("[job", encoding="utf-8")
    assert refused(assistant, "check_project")


def test_all_tests_together_stay_below_the_limit(
    assistant: Assistant, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    small_job(tmp_path)
    given: list[float] = []

    def start(command: list[str], place: Path, cap: float, before: Path | None) -> Running:
        given.append(cap)
        assert command[-2:] == ["--max-dollars", f"{cap:.4f}"]
        page = tmp_path / f"{len(given)}.html"
        program = subprocess.Popen([sys.executable, "-c", ""])
        program.wait()
        log = tmp_path / "log.txt"
        log.write_text("It broke off", encoding="utf-8")
        test = Running(str(len(given)), place, page, log, cap, before, program)
        assistant._tests[test.id] = test
        return test

    monkeypatch.setattr(assistant, "_start", start)
    # Nobody knows what a test cost that left no report, so it counts as all that it could cost.
    refused(assistant, "run_test", max_dollars=0.7)
    refused(assistant, "run_test", max_dollars=50)
    assert given == [0.7, pytest.approx(0.3)]
    assert "are used up" in refused(assistant, "run_test")
    assert "$1.00 of $1.00" in said(assistant, "check_project")
    assistant.spent = 0
    settings = (tmp_path / "forkodds.toml").read_text(encoding="utf-8")
    (tmp_path / "forkodds.toml").write_text(f"{settings}max_dollars = 0.2\n", encoding="utf-8")
    refused(assistant, "run_test", max_dollars=0.9)
    assert given[-1] == 0.2, "an assistant can't raise the limit in the settings"


def test_an_agent_with_unknown_prices_needs_a_limit_that_can_be_kept(
    assistant: Assistant, tmp_path: Path
) -> None:
    small_job(tmp_path, '[agent]\nstart = "python agent.py"\n')
    assert "can't keep a spending limit" in refused(assistant, "run_test")


def test_a_long_test_goes_on_while_the_assistant_waits_elsewhere(tmp_path: Path) -> None:
    helper = Assistant(tmp_path, max_dollars=1.0, patience=0.3)
    try:
        small_job(tmp_path)
        waiting = said(helper, "run_test", agent="pretend", size="full")
        assert "still running" in waiting
        assert "test_result" in waiting
        assert "still running" in refused(helper, "run_test", agent="pretend")
        assert "Stopped" in said(helper, "stop_test")
        assert "was stopped" in refused(helper, "test_result")
        assert "already ended" in said(helper, "stop_test")

        cancelled = Asked()
        cancelled.cancelled.set()
        helper.call("run_test", {"agent": "pretend", "size": "full"}, cancelled)
        last = list(helper._tests.values())[-1]
        assert last.done, "nobody wants the result, so it must not cost more"

        said(helper, "run_test", agent="pretend", size="full")
        last = list(helper._tests.values())[-1]
    finally:
        helper.close()
    assert last.done, "a test must not outlive the assistant"


def test_the_tools_are_described_for_assistants() -> None:
    names = {tool["name"] for tool in TOOLS}
    for name in (
        "check_project",
        "scan_code",
        "set_up_test",
        "run_test",
        "test_result",
        "show_report",
    ):
        assert name in names
        assert name in INSTRUCTIONS
    for tool in TOOLS:
        assert tool["inputSchema"]["type"] == "object"
        assert not tool["annotations"]["destructiveHint"]
    reading = {tool["name"] for tool in TOOLS if tool["annotations"]["readOnlyHint"]}
    assert reading == {"check_project", "scan_code", "test_result", "show_report"}


def test_a_long_answer_is_cut(assistant: Assistant, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(assistant._does, "check_project", lambda: "x" * 2 * MOST_TEXT)
    text = said(assistant, "check_project")
    assert len(text) < MOST_TEXT + 100
    assert text.endswith("(cut off here)")


def test_the_real_command_says_nothing_but_the_protocol(tmp_path: Path) -> None:
    starter = (Path(cli.__file__).parent / "worlds" / "starter.py").read_text(encoding="utf-8")
    loud = tmp_path / "loud"
    loud.mkdir()
    (loud / "desk.py").write_text(
        f'{starter}\nimport os\nprint("hello")\nos.write(1, b"hello ")\n', encoding="utf-8"
    )
    (loud / "forkodds.toml").write_text('[job]\nworld = "desk.py"\n', encoding="utf-8")
    program = subprocess.Popen(
        [sys.executable, "-m", "forkodds", "mcp", "--folder", str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    params = {"protocolVersion": "2025-06-18", "capabilities": {}}
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": params}
    call = {"name": "set_up_test", "arguments": {"example": "razorpay"}}
    use = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": call}
    look = {"name": "check_project", "arguments": {"folder": "loud"}}
    check = {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": look}
    assert program.stdin
    assert program.stdout
    for message in (hello, use, check):
        program.stdin.write(json.dumps(message).encode() + b"\n")
        program.stdin.flush()
    answers = [json.loads(program.stdout.readline()) for _ in range(3)]
    answers.sort(key=lambda answer: answer["id"])
    started = time.monotonic()
    rest, errors = program.communicate(timeout=20)
    assert time.monotonic() - started < 10, "it has to go when the assistant goes"
    assert (rest, set(errors.split()), program.returncode) == (b"", {b"hello"}, 0)
    assert not answers[2]["result"]["isError"], answers[2]
    assert answers[0]["result"]["protocolVersion"] == "2025-06-18"
    assert not answers[1]["result"]["isError"], answers[1]
    assert (tmp_path / "forkodds-example-razorpay" / "agent.py").is_file()


def test_nothing_freezes_while_the_command_waits_for_the_assistant(tmp_path: Path) -> None:
    """On Windows, a pending read of standard input stops everything else that looks at it.

    Libraries do so while they are loaded, and so does every program that inherits it.
    """
    small_job(tmp_path)
    code = "import sys, anthropic, stripe, not_there\ntask = sys.stdin.read()\n"
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "bot.py").write_text(code, encoding="utf-8")
    helper = Assistant(tmp_path, max_dollars=1.0, patience=60)
    said(helper, "run_test", agent="pretend")
    helper.close()
    report = next((tmp_path / "forkodds-reports").glob("*.json")).relative_to(tmp_path)
    program = subprocess.Popen(
        [sys.executable, "-m", "forkodds", "mcp", "--folder", str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    late = threading.Timer(60, program.kill)
    late.start()
    try:
        assert program.stdin
        assert program.stdout
        for name, given, expected in (
            ("check_project", {"folder": "agents"}, "Not installed"),
            ("run_test", {"agent": "pretend", "compare_with": str(report)}, "Compared:"),
        ):
            params = {"name": name, "arguments": given}
            request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}
            program.stdin.write(json.dumps(request).encode() + b"\n")
            program.stdin.flush()
            started = time.monotonic()
            answer = program.stdout.readline()
            assert answer, f"{name} froze"
            assert expected in json.loads(answer)["result"]["content"][0]["text"]
            assert time.monotonic() - started < 45
    finally:
        late.cancel()
        program.communicate(timeout=20)


def test_no_message_ends_the_conversation() -> None:
    odd: list[Any] = [
        b"[" * 200_000 + b"\n",
        {"id": 1, "method": "server/discover", "params": {"_meta": []}},
        {"id": 2, "method": "\ud83d"},
        {"id": "\ud83d", "method": "ping"},
        {"id": 1.5, "method": "tools/call", "params": {"name": []}},
        {"id": 3, "method": "tools/call", "params": {"name": {}}},
        {"id": 4, "method": "ping"},
    ]
    lines = [
        m if isinstance(m, bytes) else json.dumps({"jsonrpc": "2.0", **m}).encode() + b"\n"
        for m in odd
    ]
    said = conversation(*lines)
    assert said[0]["error"]["code"] == -32700
    assert said[-1] == {"jsonrpc": "2.0", "id": 4, "result": {}}
    assert len(said) == len(lines)


@pytest.mark.parametrize("report", [".", "..", "\ud83d", "a\0b", ""])
def test_a_report_with_an_odd_name(assistant: Assistant, tmp_path: Path, report: str) -> None:
    outside = tmp_path.with_suffix(".json")
    outside.write_text('{"secret": 1}', encoding="utf-8")
    assert "report" in refused(assistant, "show_report", report=report)
    outside.unlink()


def test_a_folder_with_half_an_emoji(assistant: Assistant) -> None:
    refused(assistant, "check_project", folder="\ud83d")


def test_names_that_the_system_does_not_take(
    assistant: Assistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(path: Path) -> Path:
        raise UnicodeEncodeError("utf-8", str(path), 0, 1, "surrogates not allowed")

    monkeypatch.setattr(Path, "resolve", refuse)  # As Linux does.
    assert "no folder" in refused(assistant, "check_project", folder="\ud83d")
    assert "report" in refused(assistant, "show_report", report="\ud83d")


def test_a_running_test_ends_with_its_assistant(tmp_path: Path) -> None:
    """Also when the assistant is ended the hard way, without a chance to clean up."""
    small_job(tmp_path)
    starter = (
        "import os, subprocess, sys, time\n"
        "from forkodds.lifeline import ENDS_WITH_US\n"
        "code = 'import time; from forkodds.lifeline import hold_on; hold_on(); '\n"
        "code += 'print(1, flush=True); time.sleep(60)'\n"
        "test = subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE,\n"
        "    stdout=subprocess.PIPE, env={**os.environ, ENDS_WITH_US: '1'})\n"
        "test.stdout.readline()\n"
        "print(test.pid, flush=True)\n"
        "time.sleep(60)\n"
    )
    parent = subprocess.Popen(
        [sys.executable, "-c", starter], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    assert parent.stdout
    child = int(parent.stdout.readline())
    assert alive(child)
    parent.kill()
    parent.wait()
    for _ in range(100):
        if not alive(child):
            return
        time.sleep(0.1)
    pytest.fail("the test kept running")


def alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        state = Path(f"/proc/{pid}/stat")
        return not state.exists() or ") Z " not in state.read_text(encoding="utf-8")
    listed = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, check=False
    )
    return str(pid) in listed.stdout
