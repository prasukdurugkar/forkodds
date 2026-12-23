"""Serves the team dashboard."""

import json
import math
import re
import secrets
import socket
import threading
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import fields
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from forkodds.report import headline, render, summary, verdict
from forkodds.study import Report
from forkodds.team.store import SESSION_DAYS, Person, Refused, Store
from forkodds.versions import compare
from forkodds.words import GUIDES

PAGE = Path(__file__).parent.parent / "page"
MAX_REPORT = 5_000_000
MAX_REQUEST = 20_000
"""In bytes."""
MAX_TEXT = 2_000
"""For the short texts in a report, because lists show them."""
MAX_COUNT = 10**15
TRIES = 8
"""Wrong passwords allowed for one person from one place, in each stretch of time."""
TRIES_IN_ALL = 40
"""The same for one person from everywhere, or from one place for everybody. It is higher, so
that a stranger can't easily lock somebody out."""
STRETCH = 15 * 60
PAGE_RULES = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)
REPORT_RULES = (
    "sandbox allow-popups; default-src 'none'; style-src 'unsafe-inline'; font-src data:; "
    "img-src data:; frame-ancestors 'none'"
)
"""Reports come from outside, so nothing in one may run."""

Answer = Callable[[Request], Awaitable[Response]]


class Limiter:
    """Slows down people who guess passwords."""

    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, tries: Mapping[str, int]) -> bool:
        """Count a try for each name before it is made, so that many at once can't slip through."""
        with self._lock:
            if any(len(self._recent(name)) >= most for name, most in tries.items()):
                return False
            if len(self._failures) > 10_000:
                for name in list(self._failures):
                    if not self._recent(name):
                        del self._failures[name]
            for name in tries:
                self._failures[name].append(time.monotonic())
            return True

    def succeeded(self, *names: str) -> None:
        """The password was right, so this try doesn't count."""
        with self._lock:
            for name in names:
                if self._failures.get(name):
                    self._failures[name].pop()

    def _recent(self, name: str) -> deque[float]:
        times = self._failures.get(name, deque())
        while times and times[0] < time.monotonic() - STRETCH:
            times.popleft()
        return times


class Team:
    """Every request a browser or a build system can make."""

    def __init__(self, store: Store, https: bool = False) -> None:
        self.store = store
        self.setup_code = secrets.token_urlsafe(24) if store.empty() else None
        """Proves that whoever makes the first account can see this computer's screen."""
        self._https = https
        self._cookie = "__Host-forkodds" if https else "forkodds"
        self._limiter = Limiter()
        self._slow = threading.Semaphore(4)
        """Checking a password takes 32 MB, so only a few happen at a time."""

    def app(self) -> Starlette:
        routes = [
            Route("/", self._page),
            Route("/healthz", self._health),
            *self._api(),
            Route("/results/{id:int}/report", self._open(self.report_page)),
        ]
        if (PAGE / "assets").is_dir():
            routes.append(Mount("/assets", StaticFiles(directory=PAGE / "assets")))  # type: ignore[arg-type]
        app = Starlette(routes=routes, exception_handlers={HTTPException: _explain})
        app.add_middleware(_Headers, https=self._https)
        return app

    def _api(self) -> list[Route]:
        def route(
            method: str, path: str, work: Callable[..., Any], role: str | None = "viewer"
        ) -> Route:
            return Route(f"/api{path}", self._json(work, role), methods=[method])

        return [
            route("GET", "/session", self.who_am_i, None),
            route("POST", "/setup", self.set_up, None),
            route("POST", "/invited", self.invited, None),
            route("POST", "/join", self.join, None),
            route("POST", "/sign-in", self.sign_in, None),
            route("POST", "/sign-out", self.sign_out, None),
            route("GET", "/projects", self.projects),
            route("GET", "/results", self.results),
            route("GET", "/results/{id:int}", self.result),
            route("DELETE", "/results/{id:int}", self.drop_result, "admin"),
            route("GET", "/compare", self.compare),
            route("GET", "/tokens", self.tokens, "member"),
            route("POST", "/tokens", self.new_token, "member"),
            route("DELETE", "/tokens/{id:int}", self.drop_token, "member"),
            route("GET", "/people", self.people, "admin"),
            route("POST", "/people", self.invite, "admin"),
            route("PATCH", "/people/{id:int}", self.change_person, "admin"),
            route("POST", "/people/{id:int}/link", self.new_link, "admin"),
            route("GET", "/history", self.history, "admin"),
            Route("/api/ci/hello", self._ci(self.hello)),
            Route("/api/ci/latest", self._ci(self.latest)),
            Route("/api/ci/results", self._ci(self.receive), methods=["POST"]),
        ]

    # Who may ask what.

    def _person(self, request: Request) -> Person | None:
        code = request.cookies.get(self._cookie)
        return self.store.session(code) if code else None

    def _json(self, work: Callable[..., Any], role: str | None) -> Answer:
        """Run ``work`` for people with this role or a higher one. None means everybody."""

        async def answer(request: Request) -> Response:
            _refuse_other_sites(request)
            body = await _read(request, MAX_REQUEST) if request.method in ("POST", "PATCH") else {}

            def run() -> Any:
                if role is None:
                    return work(request, body)
                person = self._person(request)
                if person is None:
                    raise HTTPException(401, "Sign in first.")
                if not _allows(person, role):
                    raise HTTPException(403, "Your role doesn't allow this. Ask an admin.")
                return work(request, body, person)

            result = await _run(run)
            return result if isinstance(result, Response) else JSONResponse(result)

        return answer

    def _open(self, work: Callable[[Request], Response]) -> Answer:
        async def answer(request: Request) -> Response:
            def run() -> Response:
                if self._person(request) is None:
                    raise HTTPException(401, "Sign in first.")
                return work(request)

            response: Response = await _run(run)
            return response

        return answer

    def _ci(self, work: Callable[[Request, Any, Person, str], Any]) -> Answer:
        """For build systems, which have a token instead of a password."""

        async def answer(request: Request) -> Response:
            kind, _, code = request.headers.get("Authorization", "").partition(" ")
            found = await run_in_threadpool(self.store.token, code)
            if kind.lower() != "bearer" or found is None or not _allows(found[0], "member"):
                raise HTTPException(401, "This token doesn't work.")
            body = await _read(request, MAX_REPORT) if request.method == "POST" else {}
            return JSONResponse(await _run(lambda: work(request, body, *found)))

        return answer

    # Pages.

    async def _page(self, request: Request) -> Response:
        page = PAGE / "team.html"
        if not page.exists():
            return HTMLResponse("The page isn't built yet. Run: pnpm --dir web build", 503)
        return FileResponse(page, headers={"Cache-Control": "no-cache"})

    async def _health(self, request: Request) -> Response:
        """For whatever restarts the server when it stops working."""
        await run_in_threadpool(self.store.empty)
        return JSONResponse({"ok": True})

    def report_page(self, request: Request) -> Response:
        found = self.store.result(request.path_params["id"])
        if found is None:
            raise HTTPException(404, "There is no such result.")
        page = render(Report.from_dict(found["report"]))
        return HTMLResponse(page, headers={"Content-Security-Policy": REPORT_RULES})

    # Signing in.

    def who_am_i(self, request: Request, body: Any) -> Any:
        person = self._person(request)
        return {
            "person": _show(person) if person else None,
            "needs_setup": self.setup_code is not None,
        }

    def set_up(self, request: Request, body: Any) -> Any:
        code = self.setup_code
        given = _text(body, "code")
        if code is None or not secrets.compare_digest(given.encode(), code.encode()):
            raise Refused("This link doesn't work. Use the one that forkodds team printed.")
        invitation = self.store.invite(_text(body, "email"), _text(body, "name"), "admin", "setup")
        with self._slow:
            person = self.store.join(invitation, _text(body, "password"))
        self.setup_code = None
        return self._welcome(person)

    def invited(self, request: Request, body: Any) -> Any:
        person = self.store.invited(_text(body, "code"))
        if person is None:
            raise Refused("This link has expired or was used before. Ask an admin for a new one.")
        return {"name": person.name, "email": person.email}

    def join(self, request: Request, body: Any) -> Any:
        with self._slow:
            person = self.store.join(_text(body, "code"), _text(body, "password"))
        return self._welcome(person)

    def sign_in(self, request: Request, body: Any) -> Any:
        email, password = _text(body, "email"), _text(body, "password")
        person_name, place = email.strip().lower(), self._address(request)
        pair = f"{person_name} from {place}"
        tries = {pair: TRIES, f"person {person_name}": TRIES_IN_ALL, f"from {place}": TRIES_IN_ALL}
        if not self._limiter.allow(tries):
            raise HTTPException(429, "Too many wrong passwords. Try again in 15 minutes.")
        with self._slow:
            person = self.store.sign_in(email, password)
        if person is None:
            raise Refused("That email and password don't match.")
        self._limiter.succeeded(*tries)
        return self._welcome(person)

    def _address(self, request: Request) -> str:
        """Where a visitor comes from. With https, only the server in front knows.

        It adds the address it saw at the end of this header. Anything before that was sent by the
        visitor, and may be made up.
        """
        forwarded = request.headers.get("X-Forwarded-For", "") if self._https else ""
        if forwarded:
            return forwarded.rsplit(",", 1)[-1].strip()
        return request.client.host if request.client else "unknown"

    def _welcome(self, person: Person) -> Response:
        response = JSONResponse({"person": _show(person)})
        response.set_cookie(
            self._cookie,
            self.store.open_session(person),
            max_age=SESSION_DAYS * 86_400,
            httponly=True,
            secure=self._https,
            samesite="strict",
        )
        return response

    def sign_out(self, request: Request, body: Any) -> Any:
        code = request.cookies.get(self._cookie)
        if code:
            self.store.close_session(code)
        response = JSONResponse({})
        response.delete_cookie(self._cookie, secure=self._https, httponly=True, samesite="strict")
        return response

    # Results.

    def projects(self, request: Request, body: Any, person: Person) -> Any:
        return [
            project
            | {"recent": self.store.results(project["project"], project["branch"], limit=30)[::-1]}
            for project in self.store.projects()
        ]

    def results(self, request: Request, body: Any, person: Person) -> Any:
        return self.store.results(
            request.query_params.get("project", ""), request.query_params.get("branch", "")
        )

    def result(self, request: Request, body: Any, person: Person) -> Any:
        found = self.store.result(request.path_params["id"])
        if found is None:
            raise HTTPException(404, "There is no such result.")
        return found

    def compare(self, request: Request, body: Any, person: Person) -> Any:
        reports = []
        for name in ("before", "after"):
            given = request.query_params.get(name, "")
            found = self.store.result(int(given)) if re.fullmatch(r"\d{1,15}", given) else None
            if found is None:
                raise HTTPException(404, "There is no such result.")
            reports.append(found["report"])
        result = compare(*reports)
        return {
            "change": result.change,
            "headline": result.headline,
            "reasons": result.reasons,
            "same_setup": result.same_setup,
        }

    def drop_result(self, request: Request, body: Any, person: Person) -> Any:
        self.store.drop_result(request.path_params["id"], person.email)
        return {}

    # Tokens and people.

    def tokens(self, request: Request, body: Any, person: Person) -> Any:
        return self.store.tokens()

    def new_token(self, request: Request, body: Any, person: Person) -> Any:
        return {"token": self.store.new_token(_text(body, "name"), person)}

    def drop_token(self, request: Request, body: Any, person: Person) -> Any:
        self.store.drop_token(request.path_params["id"], person)
        return {}

    def people(self, request: Request, body: Any, person: Person) -> Any:
        return [_show(someone) for someone in self.store.people()]

    def invite(self, request: Request, body: Any, person: Person) -> Any:
        email, name, role = (_text(body, key) for key in ("email", "name", "role"))
        return {"code": self.store.invite(email, name, role, person.email)}

    def change_person(self, request: Request, body: Any, person: Person) -> Any:
        id = request.path_params["id"]
        if "role" in body:
            self.store.change_role(id, _text(body, "role"), person.email)
        if body.get("active") is False:
            self.store.remove(id, person.email)
        elif body.get("active") is True:
            self.store.restore(id, person.email)
        return {}

    def new_link(self, request: Request, body: Any, person: Person) -> Any:
        return {"code": self.store.reset(request.path_params["id"], person.email)}

    def history(self, request: Request, body: Any, person: Person) -> Any:
        return self.store.history()

    # Build systems.

    def hello(self, request: Request, body: Any, person: Person, token: str) -> Any:
        return {"ok": True}

    def latest(self, request: Request, body: Any, person: Person, token: str) -> Any:
        found = self.store.results(
            request.query_params.get("project", ""), request.query_params.get("branch", ""), 1
        )
        result = self.store.result(found[0]["id"]) if found else None
        branches = self.store.branches(request.query_params.get("project", ""))
        return {"report": result["report"] if result else None, "branches": branches}

    def receive(self, request: Request, body: Any, person: Person, token: str) -> Any:
        project = _text(body, "project").strip()
        if not project or len(project) > 200:
            raise Refused("The project needs a name of at most 200 characters.")
        report = check_report(body.get("report"))
        words = {
            "headline": headline(report),
            "summary": summary(report),
            "judgement": verdict(report),
        }
        id = self.store.add_result(
            project,
            _text(body, "branch")[:200],
            _text(body, "version")[:200],
            token,
            report.as_dict() | words,
        )
        return {"id": id}


def check_report(data: Any) -> Report:
    """Accept only what ForkOdds itself writes, because everybody in the team will read it."""
    try:
        report = Report.from_dict(data)
        for part in fields(Report):
            value = getattr(report, part.name)
            if part.name == "seed":
                if type(value) is not int:
                    raise ValueError("the seed is wrong")
            elif part.type is int:
                _check_count(value)
            elif part.type is float:
                _check_number(value)
            elif part.type is str:
                _check_text(value, MAX_REPORT if part.name == "instructions" else MAX_TEXT)
        for name, count in report.problems.items():
            _check_text(name)
            _check_count(count)
        for recheck in report.rechecks:
            _check_text(recheck.name)
            _check_text(recheck.loss)
            _check_count(recheck.runs)
            _check_count(recheck.disasters)
        for remark in report.remarks:
            _check_text(remark)
        outlooks = report.if_failures.values()
        for number in (
            *report.levels, *report.reached, *(o.odds for o in outlooks),
            *(end for r in (report.range, *(o.range for o in outlooks)) for end in (r.low, r.high)),
        ):  # fmt: skip
            _check_number(number)
        if report.unit not in ("$", "tokens", "replies"):
            raise ValueError("the unit is unknown")
        if not report.range.low <= report.odds <= report.range.high <= 1 or not report.range.high:
            raise ValueError("the odds are outside their range")
        if report.disasters + report.some_loss > report.runs or report.runs_a_day < 1:
            raise ValueError("the counts don't add up")
        render(report)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as problem:
        raise Refused(f"This is not a ForkOdds report ({problem}).") from None
    return report


def _check_count(value: Any) -> None:
    if type(value) is not int or not 0 <= value <= MAX_COUNT:
        raise ValueError("a count is wrong")


def _check_number(value: Any) -> None:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("a number is wrong")


def _check_text(value: Any, most: int = MAX_TEXT) -> None:
    if type(value) is not str or len(value) > most:
        raise ValueError("a text is missing or too long")


class _Headers:
    """Adds the security rules to every answer."""

    def __init__(self, app: Any, https: bool) -> None:
        self._app = app
        self._always = {
            "content-security-policy": PAGE_RULES,
            "x-content-type-options": "nosniff",
            "x-frame-options": "DENY",
            "referrer-policy": "no-referrer",
            "cross-origin-opener-policy": "same-origin",
        } | ({"strict-transport-security": "max-age=31536000"} if https else {})

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        async def send_more(message: Any) -> None:
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                given = {name.lower() for name, _ in headers}
                rules = dict(self._always)
                if scope["path"].startswith(("/api/", "/results/")):
                    rules["cache-control"] = "no-store"
                headers += [
                    (name.encode(), value.encode())
                    for name, value in rules.items()
                    if name.encode() not in given
                ]
            await send(message)

        await self._app(scope, receive, send_more if scope["type"] == "http" else send)


async def _explain(request: Request, problem: Exception) -> Response:
    assert isinstance(problem, HTTPException)
    return JSONResponse({"problem": problem.detail}, problem.status_code)


async def _run(work: Callable[[], Any]) -> Any:
    try:
        return await run_in_threadpool(work)
    except Refused as problem:
        raise HTTPException(400, str(problem)) from None
    except OverflowError:  # An id that is too long for the database.
        raise HTTPException(404, "There is no such thing.") from None


async def _read(request: Request, most: int) -> dict[str, Any]:
    if request.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(415, "The request must be JSON.")
    sent = bytearray()
    async for part in request.stream():
        sent += part
        if len(sent) > most:
            raise HTTPException(413, "That is too much at once.")
    try:
        body = json.loads(sent)
        json.dumps(body, ensure_ascii=False).encode()  # Refuses broken characters.
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "The request must be a JSON object.")
    return body


def _refuse_other_sites(request: Request) -> None:
    """The cookie already stays home. This is a second lock, for old browsers."""
    origin = request.headers.get("Origin")
    if origin is not None and urlsplit(origin).netloc != request.headers.get("Host"):
        raise HTTPException(403, "This request came from another website.")


def _allows(person: Person, role: str) -> bool:
    order = ("viewer", "member", "admin")
    return order.index(person.role) >= order.index(role)


def _show(person: Person) -> dict[str, Any]:
    return {
        "id": person.id,
        "email": person.email,
        "name": person.name,
        "role": person.role,
        "active": person.active,
        "joined": person.joined,
    }


def _text(body: Any, key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str):
        raise Refused(f"“{key}” is missing.")
    return value


def run(folder: Path, host: str, port: int, https: bool) -> None:
    store = Store(folder)
    team = Team(store, https)
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    address = f"http://{shown}:{port}"
    with socket.socket() as probe:
        # Uvicorn reports a busy port only in its log.
        if probe.connect_ex(("127.0.0.1" if host == "0.0.0.0" else host, port)) == 0:
            from forkodds.world import WorldError

            raise WorldError(f"Port {port} is in use. Try another --port.")
    if team.setup_code:
        print(
            "Nobody has an account yet. Open this link to make the first one:\n\n"
            f"  {address}/#/setup/{team.setup_code}\n",
            flush=True,
        )
    else:
        print(f"Open {address}   (Ctrl+C stops it)", flush=True)
    if host != "127.0.0.1" and not https:
        print(
            "Warning: passwords travel unprotected without https. Put a server with https in "
            f"front, and add --https. See {GUIDES}/TEAM.md",
            flush=True,
        )
    try:
        uvicorn.run(
            team.app(),
            host=host,
            port=port,
            log_level="warning",
            server_header=False,
            proxy_headers=False,
        )
    finally:
        store.close()
