"""Puts the real guard in front of a pretend payment company, to test an agent together with it.

Only the clock and the pauses are pretend too, so that a run can be played again exactly.
"""

import json
from collections.abc import Mapping

from forkodds.gateway import GuardSaid, Session, call_api, read_body
from forkodds.guard import MARK, Guard
from forkodds.guard.companies import Answer, Call
from forkodds.guard.ledger import Ledger
from forkodds.guard.rules import Rules
from forkodds.worlds.payments import START


class Rehearsal:
    """One guard with an empty list for one run of the agent."""

    def __init__(self, rules: Rules, session: Session) -> None:
        self._session = session
        ledger = Ledger(None, now=_now)
        self._guard = Guard(rules, ledger, self._send, now=_now, sleep=lambda seconds: None)

    def _send(self, call: Call) -> Answer | None:
        headers = {name.lower(): value for name, value in call.headers.items()}
        headers["content-type"] = call.kind
        body = read_body(call.body, call.kind)
        return call_api(self._session, call.method, call.path, call.query, body, headers)

    def handle(
        self, method: str, path: str, query: str, body: bytes, headers: Mapping[str, str]
    ) -> Answer:
        answer = self._guard.handle("agent", method, path, query, body, headers)
        if method == "POST" and MARK in answer.headers:
            did = answer.headers[MARK]
            text = json.dumps(answer.body, ensure_ascii=False)
            self._session.ask(GuardSaid(self._tool(path), f"{did}: {text}"))
        return answer

    def _tool(self, path: str) -> str:
        if self._guard.company.tool:
            return self._guard.company.tool
        creates = self._guard.company.creates
        wanted = (t for t in self._session.tools.values() if t.route and t.route[0] == "POST")
        for tool in wanted:
            assert tool.route
            sample = tool.route[1].replace("{payment_id}", "x")
            if creates.fullmatch(path) and creates.fullmatch(sample):
                return tool.name
        return path


def _now() -> float:
    return float(START)
