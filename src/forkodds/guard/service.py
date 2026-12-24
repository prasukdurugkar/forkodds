"""Runs the guard inside the team's server: the door for agents, and the page for people."""

import base64
import csv
import io
import json
import math
import os
import sqlite3
import sys
import threading
import time
from collections.abc import Callable, Generator, Mapping
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread
import httpx
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response

from forkodds.guard import CHECK_EVERY, DAY, CannotDecide, Guard
from forkodds.guard.companies import Answer, Call, Company
from forkodds.guard.demo import Demo
from forkodds.guard.ledger import Entry, Ledger
from forkodds.guard.rules import Rules, read_keys, show
from forkodds.guard.shopify import Shopify
from forkodds.world import WorldError

MAX_BODY = 100_000
"""In bytes. A refund is small."""
AT_ONCE = 60
"""Requests of agents that are worked on at the same time."""
NEW_KEY = 3600
"""In seconds. How long before the end of a key the guard asks for a new one."""
PASSED_BACK = ("Retry-After", "Request-Id", "X-Request-Id")
"""Headers of the company that help an agent's library, or somebody who asks the company."""
LONGEST = 15
"""In seconds. No request to the company takes longer."""


class _ShopifyKey(httpx.Auth):
    """Puts the key on each request. Newer Shopify apps get one that lasts for 24 hours, so this
    asks for the next one in time."""

    requires_response_body = True

    def __init__(self, keys: Mapping[str, str], now: Callable[[], float] = time.time) -> None:
        self._keys, self._now = keys, now
        self._key = keys.get("SHOPIFY_ACCESS_TOKEN", "")
        self._until = math.inf if self._key else 0.0
        self._lock = threading.Lock()

    def sync_auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response, None]:
        with self._lock:
            if self._now() > self._until:
                answer = yield httpx.Request(
                    "POST",
                    request.url.copy_with(path="/admin/oauth/access_token", query=None),
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self._keys["SHOPIFY_CLIENT_ID"],
                        "client_secret": self._keys["SHOPIFY_CLIENT_SECRET"],
                    },
                    headers={"Accept": "application/json"},
                    extensions=request.extensions,
                )
                answer.read()
                try:
                    given = answer.json()
                    self._key = str(given["access_token"])
                    self._until = self._now() + float(given["expires_in"]) - NEW_KEY
                except (ValueError, KeyError, TypeError):
                    self._key = ""  # Shopify then says no, and nothing is sent.
            key = self._key
        request.headers["X-Shopify-Access-Token"] = key
        answer = yield request
        if answer.status_code == 401 and self._until != math.inf:
            self._until = 0.0


class RealCompany:
    """Sends requests to the payment company, with the real key."""

    def __init__(self, company: Company, keys: Mapping[str, str], address: str = "") -> None:
        self._http = httpx.Client(
            base_url=address or company.address,
            auth=_ShopifyKey(keys) if isinstance(company, Shopify) else company.authorization(keys),
            headers={"User-Agent": f"forkodds-guard/{version('forkodds')}"},
            limits=httpx.Limits(max_connections=AT_ONCE),
        )

    def __call__(self, call: Call) -> Answer | None:
        headers = dict(call.headers) | ({"Content-Type": call.kind} if call.kind else {})
        address = f"{call.path}?{call.query}" if call.query else call.path
        within = min(call.within, LONGEST)
        until = time.monotonic() + within
        try:
            with self._http.stream(
                call.method,
                address,
                content=call.body or None,
                headers=headers,
                timeout=httpx.Timeout(within, connect=min(within, 5)),
            ) as answer:
                body = bytearray()
                for part in answer.iter_bytes():
                    body += part
                    if time.monotonic() > until:
                        return None  # It only drips in.
        except httpx.HTTPError:
            return None
        told = {name: answer.headers[name] for name in PASSED_BACK if name in answer.headers}
        try:
            return Answer(answer.status_code, json.loads(body), told)
        except (ValueError, RecursionError):
            text = body.decode(errors="replace")[:500]
            return Answer(answer.status_code, {"error": {"message": text}}, told)

    def close(self) -> None:
        self._http.close()


class Messenger:
    """Sends a short text to the web address of a chat, such as a Slack webhook."""

    def __init__(self, rules: Rules, environment: Mapping[str, str] = os.environ) -> None:
        self._url = environment.get(rules.tell, "") if rules.tell else ""
        if rules.tell and not self._url.startswith(("https://", "http://127.0.0.1")):
            raise WorldError(f"tell names {rules.tell}, which has to hold an https:// address.")
        self._more = f" {rules.page}/#/refunds" if rules.page else ""

    def __call__(self, text: str) -> None:
        if self._url:
            text = _harmless(text) + self._more
            threading.Thread(target=self._send, args=[text], daemon=True).start()

    def _send(self, text: str) -> None:
        for pause in (1, 10, 60, None):
            try:
                httpx.post(self._url, json={"text": text}, timeout=10).raise_for_status()
                return
            except httpx.HTTPError as problem:
                if pause is None:
                    # The address itself is a secret, so it is not in this line.
                    name = type(problem).__name__
                    print(
                        f"A message that a person is needed wasn't sent ({name}).", file=sys.stderr
                    )
                    return
                time.sleep(pause)


def _harmless(text: str) -> str:
    """An agent wrote a part of it, such as the claim. In a chat, that must not become a link, a
    button or a call to everybody."""
    for sign, instead in (("<", "("), (">", ")"), ("](", "] ("), ("://", ": //"), ("@", "(at)")):
        text = text.replace(sign, instead)
    return text


class Service:
    def __init__(
        self,
        rules: Rules,
        path: Path,
        send: Any = None,
        tell: Any = None,
        demo: Demo | None = None,
    ) -> None:
        """``send`` and ``tell`` replace the real company and the real chat in tests."""
        self.rules = rules
        self.demo = demo
        self.company = rules.make_company()
        self.test_key = False
        send = send or (demo.company if demo else None)
        if send is None:
            keys = read_keys(self.company)
            if not (rules.address or self.company.address):
                raise WorldError(
                    "Add the address of your shop under [guard] in the settings file, such as "
                    'address = "https://your-shop.myshopify.com".'
                )
            self.test_key = "_test_" in next(iter(keys.values()))
            send = RealCompany(self.company, keys, rules.address)
        self.ledger = Ledger(path)
        self.guard = Guard(rules, self.ledger, send, tell or Messenger(rules))
        self._send = send
        self._stop = threading.Event()
        self._log_checked = 0.0
        self._changed_line: int | None = None
        self._places: anyio.Semaphore | None = None
        self._threads: anyio.CapacityLimiter | None = None
        self._thread = threading.Thread(target=self._keep_checking, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(5)
        self.ledger.close()

    def problem(self) -> str:
        """Why the company doesn't accept us, or nothing. Only looks, and changes nothing."""
        answer = self._send(self.company.hello(self.rules.accounts))
        name = self.company.name
        if answer is None:
            return f"{name} can't be reached from here."
        if answer.status in (401, 403):
            return f"{name} doesn't accept the key in {self.company.key_names[0]}."
        answer = self.company.read_answer(answer)
        return "" if answer.status < 300 else f"{name} answered with status {answer.status}."

    def _keep_checking(self) -> None:
        while not self._stop.wait(CHECK_EVERY):
            try:
                self.guard.check()
            except Exception as problem:  # The next round must still happen.
                print(f"The guard couldn't check what is open: {problem!r}", file=sys.stderr)

    # The door for agents.

    async def door(self, request: Request) -> Response:
        # In a thread, because the database may be busy, and nobody else should wait for that.
        key = _key(request.headers.get(self.company.agent_key_header, ""))
        try:
            agent = await anyio.to_thread.run_sync(self.ledger.agent, key)
        except sqlite3.Error as problem:
            return self._broken(problem)
        if agent is None:
            text = "This key doesn't work here. Use a key that your ForkOdds page made for agents."
            return _answer(self.company.refusal(text, "guard_wrong_key", 401))
        body = bytearray()
        try:
            async for part in request.stream():
                body += part
                if len(body) > MAX_BODY:
                    return _answer(self.company.refusal("That is too much.", "guard_too_much", 413))
        except ClientDisconnect:
            return Response(status_code=400)  # Nobody reads this any more.
        headers = {name.lower(): value for name, value in request.headers.items()}
        if self._places is None or self._threads is None:
            self._places = anyio.Semaphore(AT_ONCE)
            self._threads = anyio.CapacityLimiter(AT_ONCE)

        def work() -> Answer:
            return self.guard.handle(
                agent, request.method, request.url.path, request.url.query, bytes(body), headers
            )

        with anyio.move_on_after(self.rules.answer_within) as waited:
            await self._places.acquire()
        if waited.cancelled_caught:
            text = (
                f"Too many {self.company.thing}s are being worked on. Nothing was sent. Try again "
                "later."
            )
            return _answer(self.company.refusal(text, "guard_busy", 503))
        try:
            # A refund that was started is finished, even if the agent hangs up in the middle.
            return _answer(await anyio.to_thread.run_sync(work, limiter=self._threads))
        except sqlite3.Error as problem:
            return self._broken(problem)
        finally:
            self._places.release()

    def _broken(self, problem: sqlite3.Error) -> Response:
        print(
            f"The guard can't use its records, so it holds everything: {problem}", file=sys.stderr
        )
        return _answer(self.guard.broken())

    # The page for people.

    def overview(self) -> dict[str, Any]:
        month = time.time() - 30 * DAY
        return {
            "company": self.company.name,
            "thing": self.company.thing,
            "test_key": self.test_key,
            "only_watch": self.rules.only_watch,
            "stopped": self.ledger.stopped(),
            "rules": self._rules(),
            "waiting": [self._show(entry) for entry in self.ledger.for_people()],
            "latest": [self._show(entry) for entry in self.ledger.latest()],
            "totals": [
                {
                    "sent": total["sent"],
                    "sent_amount": show(total["sent_amount"], currency),
                    "repeated": total["repeated"],
                    "repeated_amount": show(total["repeated_amount"], currency),
                }
                for currency, total in self.ledger.totals(month).items()
            ],
            "changed_line": self._check_log(),
            "customers": self.demo.customers() if self.demo else None,
        }

    def _check_log(self) -> int | None:
        """Reading the whole log takes a while when it is long, so not on every visit."""
        if time.monotonic() > self._log_checked:
            self._changed_line = self.ledger.changed_line()
            self._log_checked = time.monotonic() + 600
        return self._changed_line

    def _rules(self) -> list[str]:
        rules, company = self.rules, self.company
        lines = [
            f"it is more than {rules.show(rules.ask_above)}",
            f"more than {rules.show(rules.a_day)} would go out in 24 hours",
            f"{rules.refunds_a_day:,} {company.thing}s went out in 24 hours",
        ]
        days = f"{rules.again_after_days:g} day{'s' * (rules.again_after_days != 1)}"
        if company.renews:
            lines.append("something was already paid for the same reference")
        if rules.once and company.renews:
            lines.append(f"the person was already paid in the last {days}")
        elif rules.once:
            lines.append("the payment was refunded before")
        else:
            lines.append("it looks like one that was already sent, and it can't tell them apart")
        if rules.ask_after_days:
            lines.append(f"the payment is older than {rules.ask_after_days:g} days")
        return lines

    def _show(self, entry: Entry) -> dict[str, Any]:
        kept = asdict(entry)
        kept = {k: v for k, v in kept.items() if k not in ("more", "key", "answer", "listed")}
        earlier = self.ledger.of_payment(entry.company, entry.account, entry.payment)
        return kept | {
            "money": show(entry.amount, entry.currency),
            "about": self.company.about(entry.more),
            "refund": ((entry.answer or {}).get("body") or {}).get("id", ""),
            "earlier": [
                {
                    "id": e.id,
                    "money": show(e.amount, e.currency),
                    "state": e.state,
                    "asked": e.asked,
                }
                for e in earlier
                if e.id < entry.id
            ],
        }

    def play(self, payment: str, silent: bool, through_guard: bool) -> dict[str, Any]:
        if self.demo is None:
            raise CannotDecide("This is only for trying the guard out.")
        return self.demo.ask(self.guard, payment, silent, through_guard)

    def story(self, id: int) -> list[dict[str, Any]]:
        return self.ledger.log(id)[::-1]

    def decide(self, id: int, choice: str, who: str) -> dict[str, Any]:
        if choice == "agree":
            entry = self.guard.agree(id, who)
        elif choice == "no":
            entry = self.guard.say_no(id, who)
        elif choice in ("went_through", "no_refund"):
            entry = self.guard.explain(id, who, choice == "went_through")
        else:
            raise CannotDecide(f"Choose what to do with this {self.company.thing}.")
        return self._show(entry)

    def export(self) -> Response:
        """The whole log as a table, oldest line first."""
        text = io.StringIO()
        write = csv.writer(text)
        write.writerow(["line", "time (UTC)", self.company.thing, "who", "did", "seal"])
        for row in self.ledger.whole_log():
            at = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(row["at"]))
            cells = [row["id"], at, row["refund"], row["who"], row["did"], row["seal"]]
            # A spreadsheet would run a text that starts like a formula.
            write.writerow([f"'{c}" if str(c)[:1] in ("=", "+", "-", "@") else c for c in cells])
        name = f"forkodds-guard-{time.strftime('%Y%m%d')}.csv"
        return Response(
            text.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )


def _key(header: str) -> str:
    """The agent's key, wherever the company's own library puts it."""
    if header.startswith("fg_"):
        return header.strip()
    kind, _, sent = header.partition(" ")
    if kind.lower() == "bearer":
        return sent.strip()
    if kind.lower() == "basic":
        try:
            name, _, password = base64.b64decode(sent, validate=True).decode().partition(":")
        except ValueError:
            return ""
        return next((part for part in (password, name) if part.startswith("fg_")), "")
    return ""


def _answer(answer: Answer) -> Response:
    return JSONResponse(answer.body, answer.status, headers=dict(answer.headers))
