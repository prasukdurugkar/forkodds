import json
import shutil
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from careless import Careless, shop
from starlette.testclient import TestClient

from forkodds.agent import AgentProcess
from forkodds.scenario import ScenarioWorld
from forkodds.study import Plan, study
from forkodds.team.server import TRIES, TRIES_IN_ALL, Team
from forkodds.team.store import FACTS, Refused, Store

PASSWORD = "correct horse battery"


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    process = AgentProcess(lambda: ScenarioWorld(shop()), Careless())
    return study(process, Plan(20, 12, 5), 3).as_dict()


@pytest.fixture
def team(tmp_path: Path) -> Iterator[Team]:
    store = Store(tmp_path / "data")
    yield Team(store)
    store.close()


def visitor(team: Team) -> TestClient:
    return TestClient(team.app(), base_url="http://team.test")


@pytest.fixture
def admin(team: Team) -> TestClient:
    client = visitor(team)
    sent = {"code": team.setup_code, "email": "ada@x.io", "name": "Ada", "password": PASSWORD}
    assert client.post("/api/setup", json=sent).status_code == 200
    return client


def invite(team: Team, admin: TestClient, role: str) -> TestClient:
    sent = {"email": f"{role}@x.io", "name": role, "role": role}
    code = admin.post("/api/people", json=sent).json()["code"]
    client = visitor(team)
    assert client.post("/api/invited", json={"code": code}).json()["email"] == f"{role}@x.io"
    joined = client.post("/api/join", json={"code": code, "password": PASSWORD})
    assert joined.status_code == 200
    again = client.post("/api/join", json={"code": code, "password": PASSWORD})
    assert again.status_code == 400
    return client


def upload(team: Team, token: str, report: Any, branch: str = "main") -> Any:
    sent = {"project": "Refunds", "branch": branch, "version": "abc", "report": report}
    headers = {"Authorization": f"Bearer {token}"}
    return visitor(team).post("/api/ci/results", json=sent, headers=headers)


def test_only_the_person_at_the_server_can_make_the_first_account(team: Team) -> None:
    client = visitor(team)
    sent = {"code": "guess", "email": "eve@x.io", "name": "Eve", "password": PASSWORD}
    assert client.post("/api/setup", json=sent).status_code == 400
    code = team.setup_code
    assert client.post("/api/setup", json=sent | {"code": code}).status_code == 200
    assert client.post("/api/setup", json=sent | {"code": code}).status_code == 400
    assert client.get("/api/session").json()["person"]["role"] == "admin"


def test_a_visitor_sees_nothing(team: Team, admin: TestClient) -> None:
    client = visitor(team)
    for path in ("projects", "results", "results/1", "compare", "tokens", "people", "history"):
        assert client.get(f"/api/{path}").status_code == 401, path
    assert client.get("/results/1/report").status_code == 401
    for path in ("ci/hello", "ci/latest"):
        assert client.get(f"/api/{path}").status_code == 401


def test_roles(team: Team, admin: TestClient) -> None:
    member, viewer = (invite(team, admin, role) for role in ("member", "viewer"))
    assert viewer.get("/api/projects").status_code == 200
    assert viewer.get("/api/tokens").status_code == 403
    assert viewer.post("/api/tokens", json={"name": "x"}).status_code == 403
    assert member.post("/api/tokens", json={"name": "x"}).status_code == 200
    for client in (member, viewer):
        assert client.get("/api/people").status_code == 403
        assert client.patch("/api/people/1", json={"role": "viewer"}).status_code == 403
        assert client.post("/api/people/1/link", json={}).status_code == 403
        assert client.delete("/api/results/1").status_code == 403
        assert client.get("/api/history").status_code == 403


def test_the_last_admin_can_not_be_lost(team: Team, admin: TestClient) -> None:
    for change in ({"role": "member"}, {"active": False}):
        answer = admin.patch("/api/people/1", json=change)
        assert answer.status_code == 400
        assert "at least one admin" in answer.json()["problem"]


def test_a_removed_person_is_out_at_once(team: Team, admin: TestClient, report: Any) -> None:
    member = invite(team, admin, "member")
    token = member.post("/api/tokens", json={"name": "build"}).json()["token"]
    assert upload(team, token, report).status_code == 200
    assert admin.patch("/api/people/2", json={"active": False}).status_code == 200
    assert member.get("/api/projects").status_code == 401
    assert upload(team, token, report).status_code == 401
    wrong = {"email": "member@x.io", "password": PASSWORD}
    assert member.post("/api/sign-in", json=wrong).status_code == 400
    assert len(admin.get("/api/results?project=Refunds").json()) == 1


def test_a_viewer_can_not_upload_with_an_old_token(team: Team, admin: TestClient) -> None:
    member = invite(team, admin, "member")
    token = member.post("/api/tokens", json={"name": "build"}).json()["token"]
    admin.patch("/api/people/2", json={"role": "viewer"})
    assert upload(team, token, {}).status_code == 401


def test_guessing_passwords_gets_blocked(team: Team, admin: TestClient) -> None:
    client = visitor(team)
    wrong = {"email": "ada@x.io", "password": "wrong"}
    codes = [client.post("/api/sign-in", json=wrong).status_code for _ in range(TRIES + 1)]
    assert codes == [400] * TRIES + [429]
    right = {"email": "ada@x.io", "password": PASSWORD}
    assert client.post("/api/sign-in", json=right).status_code == 429


def test_many_guesses_at_once_can_not_slip_through(team: Team, admin: TestClient) -> None:
    wrong = {"email": "ada@x.io", "password": "wrong guess entirely"}
    with ThreadPoolExecutor(20) as pool:
        codes = list(
            pool.map(
                lambda _: visitor(team).post("/api/sign-in", json=wrong).status_code, range(30)
            )
        )
    assert codes.count(400) == TRIES


def test_right_passwords_do_not_use_up_tries(team: Team, admin: TestClient) -> None:
    right = {"email": "ada@x.io", "password": PASSWORD}
    for _ in range(TRIES + 2):
        assert visitor(team).post("/api/sign-in", json=right).status_code == 200


def test_a_made_up_address_does_not_give_more_tries(tmp_path: Path) -> None:
    store = Store(tmp_path / "data")
    client = TestClient(Team(store, https=True).app(), base_url="https://team.test")

    def guess(number: int, before: str, real: str) -> int:
        headers = {"X-Forwarded-For": f"{before}, {real}"}
        sent = {"email": f"p{number}@x.io", "password": "wrong guess entirely"}
        return client.post("/api/sign-in", json=sent, headers=headers).status_code

    codes = [guess(n, f"10.0.0.{n}", "203.0.113.9") for n in range(TRIES_IN_ALL + 1)]
    assert codes == [400] * TRIES_IN_ALL + [429]
    assert guess(0, "203.0.113.9", "198.51.100.7") == 400
    store.close()


def test_a_copy_can_be_put_back_even_after_a_crash(
    team: Team, admin: TestClient, tmp_path: Path
) -> None:
    folder, copy = tmp_path / "data", tmp_path / "copy.db"
    team.store.back_up(copy)
    invite(team, admin, "member")
    with pytest.raises(Refused, match="running"):
        Store.restore_from(copy, folder)
    crashed = tmp_path / "crashed"
    shutil.copytree(folder, crashed)
    assert (crashed / "forkodds.db-wal").exists()
    kept = Store.restore_from(copy, crashed)
    assert kept
    restored = Store(crashed)
    assert [person.email for person in restored.people()] == ["ada@x.io"]
    restored.close()
    (crashed / "forkodds.db").write_bytes(b"damaged" * 1000)
    Store.restore_from(copy, crashed)
    nonsense = tmp_path / "nonsense.db"
    nonsense.write_text("hello")
    with pytest.raises(Refused, match="not a copy"):
        Store.restore_from(nonsense, crashed)


def test_somebody_removed_before_they_joined_can_be_invited_again(
    team: Team, admin: TestClient
) -> None:
    sent = {"email": "bo@x.io", "name": "Bo", "role": "viewer"}
    admin.post("/api/people", json=sent)
    bo = next(p for p in admin.get("/api/people").json() if p["email"] == "bo@x.io")
    admin.patch(f"/api/people/{bo['id']}", json={"active": False})
    code = admin.post("/api/people", json=sent).json()["code"]
    joined = visitor(team).post("/api/join", json={"code": code, "password": PASSWORD})
    assert joined.status_code == 200


def test_odd_requests_get_a_plain_answer(team: Team, admin: TestClient) -> None:
    assert admin.get(f"/api/results/{10**25}").status_code == 404
    broken = b'{"email": "ada@x.io", "password": "\\ud800"}'
    kind = {"Content-Type": "application/json"}
    assert admin.post("/api/sign-in", content=broken, headers=kind).status_code == 400


def test_signing_out_ends_the_session(team: Team, admin: TestClient) -> None:
    cookies = dict(admin.cookies)
    admin.post("/api/sign-out", json={})
    thief = visitor(team)
    thief.cookies.update(cookies)
    assert thief.get("/api/projects").status_code == 401


def test_other_websites_are_turned_away(team: Team, admin: TestClient) -> None:
    evil = {"Origin": "https://evil.example"}
    answer = admin.post("/api/tokens", json={"name": "x"}, headers=evil)
    assert answer.status_code == 403
    form = {"Content-Type": "text/plain"}
    assert admin.post("/api/tokens", content='{"name": "x"}', headers=form).status_code == 415
    cookie = admin.post("/api/sign-in", json={"email": "ada@x.io", "password": PASSWORD})
    assert "samesite=strict" in cookie.headers["set-cookie"].lower()
    assert "httponly" in cookie.headers["set-cookie"].lower()
    assert "frame-ancestors 'none'" in cookie.headers["content-security-policy"]


def test_results_history_and_comparison(team: Team, admin: TestClient, report: Any) -> None:
    token = admin.post("/api/tokens", json={"name": "build"}).json()["token"]
    first = upload(team, token, report).json()["id"]
    worse = report | {"disasters": 15, "some_loss": 5, "source": "ordinary"}
    worse |= {"odds": 0.75, "range": {"low": 0.5, "high": 0.9}}
    second = upload(team, token, worse, "try").json()["id"]
    third = upload(team, token, report).json()["id"]
    [project] = admin.get("/api/projects").json()
    assert project["project"] == "Refunds"
    # A branch that somebody is trying out must not hide how the main one does.
    assert (project["id"], project["branch"], project["tests"]) == (third, "main", 3)
    assert [r["id"] for r in project["recent"]] == [first, third]
    found = admin.get("/api/results?project=Refunds").json()
    assert [r["id"] for r in found] == [third, second, first]
    only = admin.get("/api/results?project=Refunds&branch=main").json()
    assert [r["id"] for r in only] == [third, first]
    change = admin.get(f"/api/compare?before={first}&after={second}").json()
    assert change["change"] == "worse"
    headers = {"Authorization": f"Bearer {token}"}
    latest = visitor(team).get("/api/ci/latest?project=Refunds&branch=main", headers=headers)
    assert latest.json()["report"]["odds"] == report["odds"]
    nothing = visitor(team).get("/api/ci/latest?project=Refunds&branch=no", headers=headers)
    assert nothing.json() == {"report": None, "branches": ["main", "try"]}
    page = admin.get(f"/results/{first}/report")
    assert "ForkOdds" in page.text
    assert page.headers["content-security-policy"].startswith("sandbox")
    assert admin.delete(f"/api/results/{first}").status_code == 200
    assert admin.get(f"/api/results/{first}").status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"odds": "<script>"},
        {"odds": float("nan")},
        {"range": {"low": 0.9, "high": 0.1}},
        {"plan": None},
        {"stories": [{"kind": "<b>"}]},
        {"disasters": 10**6},
        {"model": 5},
        {"odds": 0, "range": {"low": 0, "high": 0}},
        {"disaster": "x" * 10_000},
        {"runs": 10**16},
        {"problems": {"late": "<a href=x>Sign in again</a>"}},
        {"some_loss": "<b>1</b>"},
    ],
)
def test_broken_reports_are_refused(
    team: Team, admin: TestClient, report: Any, change: Any
) -> None:
    token = admin.post("/api/tokens", json={"name": "build"}).json()["token"]
    sent = {"project": "P", "branch": "", "version": "", "report": report | change}
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    answer = visitor(team).post("/api/ci/results", content=json.dumps(sent), headers=headers)
    assert answer.status_code == 400
    assert "not a ForkOdds report" in answer.json()["problem"]


def test_nothing_secret_is_stored_readable(team: Team, admin: TestClient, tmp_path: Path) -> None:
    token = admin.post("/api/tokens", json={"name": "build"}).json()["token"]
    code = admin.post("/api/people/1/link", json={}).json()["code"]
    team.store.back_up(tmp_path / "copy.db")
    kept = (tmp_path / "copy.db").read_bytes()
    session = next(iter(admin.cookies.values()))
    assert b"ada@x.io" in kept
    for secret in (PASSWORD, token, code, session):
        assert secret.encode() not in kept


def test_short_passwords_and_bad_invitations(team: Team, admin: TestClient) -> None:
    code = admin.post("/api/people/1/link", json={}).json()["code"]
    short = admin.post("/api/join", json={"code": code, "password": "short"})
    assert "at least" in short.json()["problem"]
    for sent in (("nobody", "N", "viewer"), ("a@b.c", "", "viewer"), ("a@b.c", "N", "owner")):
        with pytest.raises(Refused):
            team.store.invite(*sent, by="test")


def test_no_part_of_a_report_is_listed_twice() -> None:
    assert len(set(FACTS)) == len(FACTS)
