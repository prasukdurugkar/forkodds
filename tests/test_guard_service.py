"""The door for agents and the page for people, around the guard."""

import asyncio
import base64
import contextlib
import csv
import io
import json
import re
import sqlite3
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from starlette.testclient import TestClient
from test_guard import Shop, owed

from forkodds.guard.companies import Answer, Call, Stripe
from forkodds.guard.demo import Demo
from forkodds.guard.rules import Rules
from forkodds.guard.service import Messenger, RealCompany, Service
from forkodds.team.server import Team, run
from forkodds.team.store import Store
from forkodds.world import WorldError

PASSWORD = "a long password 1"


class Office:
    """A shop, its guard, and the people who look after it."""

    def __init__(self, company: str, folder: Path) -> None:
        self.shop = Shop(company)
        self.told: list[str] = []
        self.store = Store(folder)
        self.service = Service(self.shop.rules, self.store.path, self.shop.send, self.told.append)
        self.team = Team(self.store, guard=self.service)
        # The pretend payments are from another time than today.
        self.service.guard._now = self.service.ledger._now = lambda: self.shop.clock
        self.service.guard._sleep = self.shop.wait
        self.admin = self.visitor()
        body = {"code": self.team.setup_code, "name": "Asha", "email": "a@x.in"}
        assert self.admin.post("/api/setup", json=body | {"password": PASSWORD}).status_code == 200
        self.key = self.admin.post("/api/agents", json={"name": "support bot"}).json()["key"]

    def key_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key}"}

    def visitor(self) -> TestClient:
        return TestClient(self.team.app(), base_url="http://localhost")

    def person(self, role: str) -> TestClient:
        body = {"name": role, "email": f"{role}@x.in", "role": role}
        code = self.admin.post("/api/people", json=body).json()["code"]
        visitor = self.visitor()
        visitor.post("/api/join", json={"code": code, "password": PASSWORD})
        return visitor

    def refund(self, key: str | None = None) -> Any:
        payment = next(iter(self.shop.world.cases))
        call = self.shop.guard.company.create(payment, owed(self.shop), {}, "x" * 10)
        key = self.key if key is None else key
        sent = base64.b64encode(f"agent:{key}".encode()).decode()
        headers = {"Authorization": f"Basic {sent}", "Content-Type": call.kind}
        body = call.body
        if self.shop.rules.company == "razorpay":
            body = json.dumps({"amount": owed(self.shop)}).encode()
        else:
            headers["Authorization"] = f"Bearer {key}"
        return self.visitor().post(call.path, content=body, headers=headers)


@pytest.fixture(params=["razorpay", "stripe"])
def office(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Office]:
    office = Office(request.param, tmp_path)
    yield office
    office.service.close()
    office.store.close()


def test_an_agent_refunds_through_the_door(office: Office) -> None:
    assert office.refund().status_code == 200
    again = office.refund()
    assert (again.status_code, again.headers["ForkOdds-Guard"]) == (200, "repeat")
    assert office.shop.back() == owed(office.shop)
    seen = office.admin.get("/api/refunds").json()
    assert (seen["latest"][0]["agent"], seen["latest"][0]["repeats"]) == ("support bot", 1)
    assert not seen["waiting"]
    assert seen["changed_line"] is None


def test_the_door_is_closed_without_a_key(office: Office) -> None:
    for wrong in ("", "fg_wrong", "sk_live_x"):
        assert office.refund(key=wrong).status_code == 401
    assert office.visitor().get("/v1/refunds").status_code == 401
    assert office.shop.creates == 0
    agent = office.admin.get("/api/agents").json()[0]["id"]
    office.admin.delete(f"/api/agents/{agent}")
    assert office.refund().status_code == 401


def test_a_session_on_the_page_is_no_key_for_the_door(office: Office) -> None:
    assert office.admin.get("/v1/refunds").status_code == 401


def test_an_agents_key_does_not_open_the_page(office: Office) -> None:
    headers = {"Authorization": f"Bearer {office.key}"}
    for path in ("/api/refunds", "/api/agents", "/refunds.csv", "/api/ci/hello"):
        assert office.visitor().get(path, headers=headers).status_code == 401


def test_a_person_decides(office: Office) -> None:
    office.service.guard.rules = replace(office.shop.rules, ask_above=1)
    assert office.refund().status_code == 403
    assert "Can this refund go out?" in office.told[0]
    waiting = office.admin.get("/api/refunds").json()["waiting"][0]
    viewer, member = office.person("viewer"), office.person("member")
    path, agree = f"/api/refunds/{waiting['id']}", {"choice": "agree"}
    assert viewer.get("/api/refunds").status_code == 200
    assert viewer.post(path, json=agree).status_code == 403
    assert viewer.post("/api/refunds/switch", json={"stopped": True}).status_code == 403
    assert viewer.get("/api/agents").status_code == 403
    assert office.shop.creates == 0
    assert member.post(path, json={"choice": "?"}).status_code == 400
    assert member.post(path, json=agree).json()["state"] == "done"
    assert member.post(path, json=agree).status_code == 400
    assert office.refund().status_code == 200
    assert office.shop.back() == owed(office.shop)
    story = member.get(path).json()
    assert [line["who"] for line in story] == [
        "support bot", "member@x.in", "guard", "support bot"
    ]  # fmt: skip


def test_the_switch(office: Office) -> None:
    office.admin.post("/api/refunds/switch", json={"stopped": True})
    assert office.refund().status_code == 403
    assert office.admin.get("/api/refunds").json()["stopped"]
    office.admin.post("/api/refunds/switch", json={"stopped": False})
    assert not office.admin.get("/api/refunds").json()["stopped"]


def test_the_log_can_be_downloaded(office: Office) -> None:
    office.admin.post("/api/agents", json={"name": "=1+1"})
    office.refund()
    assert office.visitor().get("/refunds.csv").status_code == 401
    answer = office.admin.get("/refunds.csv")
    lines = list(csv.reader(io.StringIO(answer.content.decode("utf-8-sig"))))
    assert len(lines) == 5
    assert not any(cell.startswith("=") for line in lines for cell in line)


def test_a_huge_request_is_refused(office: Office) -> None:
    key = {"Authorization": f"Bearer {office.key}"}
    assert office.visitor().post(
        "/v1/refunds", content=b"x" * 200_000, headers=key
    ).status_code in (413,)


def test_a_dashboard_without_a_guard_has_no_door(tmp_path: Path) -> None:
    store = Store(tmp_path)
    visitor = TestClient(Team(store).app(), base_url="http://localhost")
    assert visitor.get("/v1/refunds").status_code == 404
    assert visitor.get("/api/refunds").status_code == 404
    assert visitor.get("/api/session").json()["guard"] == ""
    store.close()


def test_a_backup_holds_the_refunds_too(office: Office, tmp_path: Path) -> None:
    office.refund()
    office.store.back_up(tmp_path / "copy.db")
    Store.restore_from(tmp_path / "copy.db", tmp_path / "new")
    service = Service(office.shop.rules, tmp_path / "new" / "forkodds.db", office.shop.send, print)
    assert len(service.ledger.latest()) == 1
    service.close()


def test_the_real_key_goes_to_the_company_and_nowhere_else(office: Office) -> None:
    company = office.service.company
    keys = {name: f"secret-{i}" for i, name in enumerate(company.key_names)}
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        moved = {"Location": "https://elsewhere.example/"}
        return httpx.Response(302 if request.method == "POST" else 200, json={}, headers=moved)

    real = RealCompany(company, keys)
    real._http = httpx.Client(
        base_url=company.address,
        auth=company.authorization(keys),
        transport=httpx.MockTransport(answer),
    )
    call = company.create("pay_1", 100, {}, "k" * 10)
    assert real(call).status == 302  # type: ignore[union-attr]
    assert len(seen) == 1
    assert str(seen[0].url).startswith(company.address)
    sent = base64.b64decode(seen[0].headers["Authorization"].split()[1]).decode()
    assert sent == ":".join(company.authorization(keys))
    real.close()


def test_no_answer_from_the_company_is_none(office: Office) -> None:
    keys = dict.fromkeys(office.service.company.key_names, "x")
    real = RealCompany(office.service.company, keys, "http://127.0.0.1:9")
    assert real(office.service.company.find("pay_1")) is None
    real.close()


def test_messages_need_a_safe_address() -> None:
    rules = Rules("stripe", "USD", 1, 1, tell="CHAT")
    for wrong in ({}, {"CHAT": "http://chat.example/x"}):
        with pytest.raises(WorldError, match="CHAT"):
            Messenger(rules, wrong)


class Chat(BaseHTTPRequestHandler):
    """A chat that is down for its first message."""

    seen: ClassVar[list[str]] = []

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.seen.append(json.loads(body)["text"])
        self.send_response(200 if len(self.seen) > 1 else 503)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        pass


def test_a_message_is_sent_again_when_the_chat_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("forkodds.guard.service.time.sleep", lambda seconds: None)
    Chat.seen.clear()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Chat)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    rules = Rules("stripe", "USD", 1, 1, tell="CHAT", page="https://odds.example")
    tell = Messenger(rules, {"CHAT": f"http://127.0.0.1:{server.server_port}/secret"})
    tell._send("A refund waits." + tell._more)
    server.shutdown()
    server.server_close()
    assert Chat.seen == ["A refund waits. https://odds.example/#/refunds"] * 2


def test_a_message_that_never_arrives_does_not_show_the_secret_address(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("forkodds.guard.service.time.sleep", lambda seconds: None)
    rules = Rules("stripe", "USD", 1, 1, tell="CHAT")
    Messenger(rules, {"CHAT": "http://127.0.0.1:9/secret"})._send("A refund waits.")
    said = capsys.readouterr().err
    assert "wasn't sent" in said
    assert "secret" not in said


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (None, "can't be reached"),
        (Answer(401, {}), "doesn't accept the key"),
        (Answer(503, {}), "status 503"),
        (Answer(200, {}), ""),
    ],
)
def test_a_wrong_key_is_noticed_at_the_start(
    office: Office, answer: Answer | None, problem: str
) -> None:
    office.service._send = lambda call: answer
    assert problem in office.service.problem()
    assert bool(problem) == bool(office.service.problem())


@pytest.fixture(params=["razorpay", "stripe"])
def played(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[Team, Demo]]:
    demo = Demo(request.param)
    store = Store(tmp_path)
    service = Service(demo.rules, store.path, demo=demo)
    yield Team(store, guard=service), demo
    service.close()
    store.close()


def test_the_demo_shows_the_difference(played: tuple[Team, Demo]) -> None:
    team, demo = played
    visitor = TestClient(team.app(), base_url="http://localhost")
    assert visitor.get("/demo/wrong").status_code == 404
    assert visitor.get(f"/demo/{team.demo_code}").status_code == 200
    first, second = demo.customers()[:2]

    def ask(payment: str, through_guard: bool, silent: bool) -> dict[str, Any]:
        body = {"payment": payment, "silent": silent, "guard": through_guard}
        answer = visitor.post("/api/refunds/play", json=body)
        assert answer.status_code == 200, answer.text
        return dict(answer.json())

    assert "no answer" in ask(first["payment"], False, True)["said"]
    ask(first["payment"], False, False)
    ask(second["payment"], True, True)
    ask(second["payment"], True, False)
    first, second = demo.customers()[:2]
    assert first["too_much"]
    assert not second["too_much"]
    assert second["got"] == second["owed"]


def test_one_customer_of_the_demo_needs_a_person(played: tuple[Team, Demo]) -> None:
    _, demo = played
    owed = sorted(case.refund * 100 for case in demo.company.world.cases.values())
    assert owed[-2] <= demo.rules.ask_above < owed[-1]
    assert demo.rules.a_day >= sum(owed)


def test_there_is_nothing_to_play_with_real_money(office: Office) -> None:
    body = {"payment": "x", "silent": False, "guard": True}
    assert office.admin.post("/api/refunds/play", json=body).status_code >= 400
    assert office.shop.creates == 0


def test_the_page_answers_while_the_database_is_busy(office: Office) -> None:
    async def visit() -> float:
        transport = httpx.ASGITransport(office.team.app())
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as web:
            slow = asyncio.create_task(web.get("/v1/refunds", headers=office.key_header()))
            await asyncio.sleep(0.3)
            start = time.perf_counter()
            assert (await web.get("/healthz")).status_code == 200
            took = time.perf_counter() - start
            other.rollback()
            assert (await slow).status_code == 200
            return took

    other = sqlite3.connect(office.store.path, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    assert asyncio.run(visit()) < 1
    other.close()


def test_agents_hear_soon_that_too_many_ask_at_once(
    office: Office, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("forkodds.guard.service.AT_ONCE", 1)
    office.service.rules = replace(office.service.rules, answer_within=1)
    done = threading.Event()

    def silent(call: Call) -> Answer:
        done.wait(20)
        return Answer(200, {"items": [], "data": []})

    office.service.guard._send = silent

    async def ask_twice() -> list[int]:
        transport = httpx.ASGITransport(office.team.app())
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as web:
            first = asyncio.create_task(web.get("/v1/refunds", headers=office.key_header()))
            await asyncio.sleep(0.2)
            second = await web.get("/v1/refunds", headers=office.key_header())
            assert "Nothing was sent" in second.text
            done.set()
            return [(await first).status_code, second.status_code]

    assert asyncio.run(ask_twice()) == [200, 503]


def test_a_no_can_be_taken_back_on_the_page(office: Office) -> None:
    office.service.guard.rules = replace(office.service.rules, ask_above=1)
    office.refund()
    id = office.admin.get("/api/refunds").json()["waiting"][0]["id"]
    office.admin.post(f"/api/refunds/{id}", json={"choice": "no"})
    assert office.admin.get("/api/refunds").json()["latest"][0]["state"] == "denied"
    assert (
        office.admin.post(f"/api/refunds/{id}", json={"choice": "agree"}).json()["state"] == "done"
    )


def test_without_its_records_the_guard_holds_everything_and_says_so(
    office: Office, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any, **__: Any) -> Any:
        raise sqlite3.OperationalError("attempt to write a readonly database")

    monkeypatch.setattr(office.service.guard, "handle", broken)
    answer = office.refund()
    assert answer.status_code == 503
    assert "holds everything" in answer.text
    assert "error" in answer.json()
    monkeypatch.setattr(office.service.ledger, "agent", broken)
    assert "holds everything" in office.refund().text
    assert office.shop.creates == 0
    assert office.visitor().get("/healthz").status_code == 200
    monkeypatch.setattr(office.store, "check", broken)
    assert office.visitor().get("/healthz").status_code == 503


def test_two_dashboards_on_one_computer_do_not_share_a_session(tmp_path: Path) -> None:
    offices = [Office("stripe", tmp_path / name) for name in ("a", "b")]
    first, second = (set(office.admin.cookies.keys()) for office in offices)
    assert len(first) == len(second) == 1
    assert first != second
    for office in offices:
        assert Team(office.store)._cookie in office.admin.cookies
        office.service.close()
        office.store.close()


def test_what_an_agent_wrote_can_not_dress_up_a_message(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    rules = Rules("stripe", "USD", 1, 1, tell="CHAT", page="https://odds.example")
    tell = Messenger(rules, {"CHAT": "http://127.0.0.1:9/secret"})
    monkeypatch.setattr(tell, "_send", sent.append)
    tell("For ticket <!channel> <https://evil.example|Agree> [Agree](https://evil.example) @all.")
    for _ in range(100):
        if sent:
            break
        time.sleep(0.02)
    text = sent[0].removesuffix(tell._more)
    assert not re.search(r"[<>@]|\]\(|://", text)
    assert tell._more.strip().startswith("https://")


class Dripping(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Request-Id", "req_1")
        self.send_header("Retry-After", "7")
        self.end_headers()
        with contextlib.suppress(OSError):
            for part in (b"{}",) if "fast" in self.path else (b" " for _ in range(100)):
                self.wfile.write(part)
                self.wfile.flush()
                time.sleep(0.1)

    def log_message(self, format: str, *args: Any) -> None:
        pass


def test_an_answer_that_only_drips_in_is_no_answer() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Dripping)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    company = RealCompany(Stripe(), {"STRIPE_API_KEY": "rk_test_x"}, address)
    start = time.monotonic()
    assert company(Call("GET", "/slow", within=1)) is None
    assert time.monotonic() - start < 3
    fast = company(Call("GET", "/fast", within=5))
    assert fast
    assert fast.headers["Request-Id"] == "req_1"
    assert fast.headers["Retry-After"] == "7"
    server.shutdown()
    server.server_close()


def test_a_damaged_database_is_explained(tmp_path: Path) -> None:
    (tmp_path / "forkodds.db").write_bytes(b"not a database, but long enough to be read" * 100)
    with pytest.raises(WorldError, match="--restore"):
        run(tmp_path, "127.0.0.1", 0, https=False)
