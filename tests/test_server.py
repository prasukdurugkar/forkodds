"""The page's server, with Claude replaced by a small local one. Nothing here costs money."""

import json
import math
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from fake_ai import DOLLARS_PER_REPLY, Answer, careless, claude

from forkodds.desk.robot import Rules
from forkodds.models.scripted import refund_robot
from forkodds.server import build
from forkodds.worlds.refunds import RefundDesk

GOOD = {"world": "refunds", "instructions": "Be careful.", "size": "quick"}


@contextmanager
def page(answer: Answer, folder: Path, max_dollars: float = 1) -> Iterator[httpx.Client]:
    with claude(answer) as model:
        _, http = build(model, max_dollars, 0, 4, folder)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{http.server_port}", timeout=60) as web:
                yield web
        finally:
            http.shutdown()
            http.server_close()


def run(web: httpx.Client, **changes: str) -> list[dict[str, Any]]:
    response = web.post("/api/test", json={**GOOD, **changes})
    assert response.status_code == 200
    return [json.loads(line) for line in response.text.splitlines()]


def dollars(status: dict[str, Any]) -> float:
    return float(status["budget"]["spent"].removeprefix("$"))


def test_a_test_streams_progress_and_ends_with_a_report(tmp_path: Path) -> None:
    prompts = set()

    def watched(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        prompts.add(body["system"])
        return careless(body)

    with page(watched, tmp_path) as web:
        status = web.get("/api/status").json()
        assert status["budget"] == {"spent": "$0", "limit": "$1.00"}
        assert status["worlds"][0]["instructions"] == RefundDesk.instructions
        *progress, result, end = run(web, instructions=" Never pay twice. ")
        address = result["result"]["report"]
        report = web.get(address)
        assert web.get("/reports/../server.py").status_code == 404
        assert web.get("/reports/nothing.html").status_code == 404

    assert prompts == {"Never pay twice."}
    ordinary = [m["progress"] for m in progress if m["progress"]["step"] == "ordinary"]
    assert [p["done"] for p in ordinary] == list(range(1, 21))
    assert {p["outcome"] for p in ordinary} <= {"fine", "problem", "loss", "disaster"}
    assert "Never pay twice." in report.text
    assert result["result"]["headline"].split("'")[0] in report.text
    assert 0 < dollars(end["status"]) < 1
    assert len(list(tmp_path.iterdir())) == 2


def test_the_spending_limit_holds_across_tests(tmp_path: Path) -> None:
    limit = 200 * DOLLARS_PER_REPLY
    with page(careless, tmp_path, limit) as web:
        for _ in range(12):
            last = run(web)
            if "spending limit is used up" in last[0].get("problem", ""):
                break
        else:
            pytest.fail("the limit was never reached")
        spent = dollars(web.get("/api/status").json())
    assert limit <= spent <= limit + 5 * DOLLARS_PER_REPLY


def test_a_rejected_key_is_explained(tmp_path: Path) -> None:
    error = {"type": "error", "error": {"type": "authentication_error", "message": "invalid"}}
    with page(lambda body: (401, error), tmp_path) as web:
        problem, _ = run(web)
    assert "FORKODDS_CLAUDE_KEY" in problem["problem"]


def test_closing_the_page_stops_the_test_and_frees_the_server(tmp_path: Path) -> None:
    release = threading.Event()
    calls = 0

    def slow(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        nonlocal calls
        calls += 1
        if calls > 60:
            release.wait(20)
        return careless(body)

    with page(slow, tmp_path) as web:
        with web.stream("POST", "/api/test", json=GOOD) as response:
            next(response.iter_lines())
            assert "still running" in run(web)[0]["problem"]
        release.set()
        for _ in range(100):
            first = run(web)[0]
            if "problem" not in first:
                break
            threading.Event().wait(0.1)
        assert "progress" in first


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "https://evil.example"}, {"Host": "evil.example"}, {"Origin": "null"}],
)
def test_other_websites_cannot_spend_money(tmp_path: Path, headers: dict[str, str]) -> None:
    with page(careless, tmp_path) as web:
        assert web.post("/api/test", json=GOOD, headers=headers).status_code == 403
        assert web.get("/api/status", headers=headers).status_code == 403
        plain = {"Content-Type": "text/plain"}
        form = web.post("/api/test", content=json.dumps(GOOD), headers=plain)
        assert form.status_code == 400
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ({**GOOD, "instructions": " "}, "Write some instructions"),
        ({**GOOD, "instructions": "x" * 4_001}, "4,000"),
        ({**GOOD, "size": "endless"}, "sizes"),
        ({**GOOD, "world": "../secrets"}, "jobs"),
        ({**GOOD, "world": []}, "jobs"),
        ([], "JSON object"),
    ],
)
def test_bad_requests_are_explained(tmp_path: Path, body: object, problem: str) -> None:
    with page(careless, tmp_path) as web:
        response = web.post("/api/test", json=body)
    assert response.status_code == 400
    assert problem in response.json()["problem"]


def test_the_page_cannot_be_shown_inside_another_site(tmp_path: Path) -> None:
    with page(careless, tmp_path) as web:
        for path in ("/", "/api/status"):
            assert web.get(path).headers["X-Frame-Options"] == "DENY"


def test_the_pretend_ai_never_claims_to_have_read_instructions(tmp_path: Path) -> None:
    tester, http = build(refund_robot(Rules("retry", "same", 0.05)), math.inf, 0, 2, tmp_path)
    http.server_close()
    assert tester.status()["reads_instructions"] is False
    *_, result, _ = tester.test("refunds", "Never pay anyone.", "quick")
    report = next(tmp_path.glob("*.html")).read_text(encoding="utf-8")
    assert "Never pay anyone." not in report
    assert "problem" not in result


def test_closing_the_server_stops_a_running_test(tmp_path: Path) -> None:
    tester, http = build(refund_robot(Rules("retry", "same", 0.05)), math.inf, 0, 2, tmp_path)
    http.server_close()
    messages = tester.test("refunds", "x", "deep")
    next(messages)
    tester.close()
    assert not any("result" in message for message in messages)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name != "nt", reason="other systems refuse this by themselves")
def test_two_servers_cannot_share_a_port(tmp_path: Path) -> None:
    robot = refund_robot(Rules("retry", "same", 0.05))
    _, first = build(robot, math.inf, 0, 2, tmp_path)
    with first, pytest.raises(OSError, match=r"\d"):
        build(robot, math.inf, first.server_port, 2, tmp_path)
