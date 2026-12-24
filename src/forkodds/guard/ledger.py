"""Keeps every refund that an agent asked for, and what became of it.

An entry is written before anything is sent. So whatever breaks down in between, the guard knows
afterwards that money may have moved, and finds out.
"""

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

State = Literal["waiting", "sending", "unknown", "unclear", "done", "refused", "denied"]
"""- waiting: a person has to decide. Nothing was sent.
- sending: it is on its way to the company.
- unknown: the company didn't answer. The guard is finding out.
- unclear: the guard couldn't find out. A person has to look.
- done: the company has it.
- refused: the company said no, so no money moved.
- denied: a person said no. Nothing was sent.
"""
MOVED: tuple[State, ...] = ("sending", "unknown", "unclear", "done")
"""Money moved, or may have."""
OPEN: tuple[State, ...] = ("sending", "unknown")
BUSY = 5
"""In seconds. How long to wait while another program writes. An agent is waiting too."""
OURS = "(? = '' OR company = ?)"

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
    created REAL NOT NULL, used REAL);
CREATE TABLE IF NOT EXISTS refunds (
    id INTEGER PRIMARY KEY, company TEXT NOT NULL, account TEXT NOT NULL, payment TEXT NOT NULL,
    number INTEGER NOT NULL, amount INTEGER NOT NULL, currency TEXT NOT NULL,
    everything INTEGER NOT NULL, claim TEXT NOT NULL, more TEXT NOT NULL, key TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL, why TEXT NOT NULL, agent TEXT NOT NULL, asked REAL NOT NULL,
    sent REAL, changed REAL NOT NULL, checked REAL, answer TEXT, repeats INTEGER NOT NULL DEFAULT 0,
    decided TEXT NOT NULL DEFAULT '', watched INTEGER NOT NULL DEFAULT 0,
    listed TEXT NOT NULL DEFAULT '[]', place TEXT NOT NULL DEFAULT '',
    UNIQUE (company, account, payment, number));
CREATE INDEX IF NOT EXISTS refunds_by_state ON refunds (state, changed);
CREATE TABLE IF NOT EXISTS guard_switch (stopped INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS guard_log (
    id INTEGER PRIMARY KEY, at REAL NOT NULL, refund INTEGER, who TEXT NOT NULL, did TEXT NOT NULL,
    seal TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS guard_log_end (one INTEGER PRIMARY KEY, seal TEXT NOT NULL);
"""


@dataclass(frozen=True)
class Entry:
    id: int
    company: str
    account: str
    payment: str
    number: int
    """Counts the refunds of this payment."""
    amount: int
    currency: str
    everything: bool
    """The agent asked for all that was left, without an amount."""
    claim: str
    more: Mapping[str, Any]
    key: str
    state: State
    why: str
    agent: str
    asked: float
    sent: float | None
    changed: float
    checked: float | None
    answer: Any
    repeats: int
    """How often it was asked for again, and not sent again."""
    decided: str
    """The person who agreed or said no."""
    watched: bool
    """It was only passed on, and carries no key of the guard."""
    listed: tuple[str, ...]
    """The refunds of this payment that the company had when a person was asked."""
    place: str
    """Where the company itself waits for a person to agree."""

    @property
    def open(self) -> bool:
        """The guard is still finding out what became of it."""
        return self.state in OPEN and not self.watched


class Ledger:
    def __init__(self, path: Path | None, now: Any = time.time) -> None:
        """Without a path everything is kept in memory, for tests."""
        self._lock = threading.RLock()
        self._now = now
        self._ours, self.thing = ("", ""), "refund"
        self._db = sqlite3.connect(path or ":memory:", check_same_thread=False, timeout=BUSY)
        self._db.row_factory = sqlite3.Row
        if path:
            self._db.execute("PRAGMA journal_mode = WAL")
            # A refund must not be forgotten when the power fails.
            self._db.execute("PRAGMA synchronous = FULL")
        self._db.executescript(SCHEMA)

    def serve(self, company: str, thing: str) -> None:
        """Only look at what was asked of this company. The folder may have been used for another
        one before."""
        self._ours, self.thing = (company, company), thing

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def change(self) -> Iterator[sqlite3.Connection]:
        """Everything inside happens together, or not at all, also between two servers."""
        with self._lock:
            if self._db.in_transaction:
                yield self._db
                return
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise

    @contextmanager
    def _reading(self) -> Iterator[None]:
        """Everything read inside is from the same moment, even if another server writes."""
        self._db.execute("BEGIN")
        try:
            yield
        finally:
            self._db.rollback()

    def _rows(self, query: str, *values: Any) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(query, values).fetchall()

    # Refunds.

    def entry(self, id: int) -> Entry | None:
        rows = self._rows("SELECT * FROM refunds WHERE id = ?", id)
        return _entry(rows[0]) if rows else None

    def of_payment(self, company: str, account: str, payment: str) -> list[Entry]:
        return [
            _entry(row)
            for row in self._rows(
                "SELECT * FROM refunds WHERE company = ? AND account = ? AND payment = ? "
                "ORDER BY number",
                company,
                account,
                payment,
            )
        ]

    def moved_since(self, since: float, currency: str) -> tuple[int, int]:
        """How many refunds, and how much in all. Those a person agreed to count too."""
        row = self._rows(
            "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM refunds "
            f"WHERE state IN ({_marks(MOVED)}) AND currency = ? AND COALESCE(sent, changed) > ? "
            f"AND {OURS}",
            *MOVED,
            currency,
            since,
            *self._ours,
        )[0]
        return row[0], row[1]

    def add(
        self,
        company: str,
        account: str,
        payment: str,
        amount: int,
        currency: str,
        everything: bool,
        claim: str,
        more: Mapping[str, Any],
        state: State,
        why: str,
        agent: str,
        watched: bool = False,
        listed: Collection[str] = (),
        taken: Collection[str] = (),
    ) -> Entry:
        """``taken`` are the keys on the company's list. If the guard's own data was lost, it may
        not know them, and a new refund must not look like an old one."""
        now = self._now()
        with self.change() as db:
            number = 1 + int(
                db.execute(
                    "SELECT COALESCE(MAX(number), 0) FROM refunds "
                    "WHERE company = ? AND account = ? AND payment = ?",
                    (company, account, payment),
                ).fetchone()[0]
            )
            while (key := key_for(account, payment, amount, number)) in taken:
                number += 1
            id = db.execute(
                "INSERT INTO refunds (company, account, payment, number, amount, currency, "
                "everything, claim, more, key, state, why, agent, asked, sent, changed, watched, "
                "listed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    company, account, payment, number, amount, currency, everything,
                    claim, json.dumps(more, ensure_ascii=False),
                    key, state, why, agent, now, now if state == "sending" else None, now, watched,
                    json.dumps(list(listed)),
                ),
            ).lastrowid  # fmt: skip
            assert id
            did = "was sent" if state == "sending" else "waits for a person"
            self.note(id, agent, f"asked for a {self.thing}, which {did}")
        entry = self.entry(id)
        assert entry
        return entry

    def move(
        self,
        entry: Entry,
        state: State,
        did: str,
        who: str = "guard",
        answer: Any = None,
        why: str | None = None,
        decided: str = "",
        listed: Collection[str] | None = None,
        place: str | None = None,
    ) -> Entry | None:
        """Change an entry, unless somebody else just did. Then this returns None."""
        now = self._now()
        starts = state == "sending" and entry.sent is None
        with self.change() as db:
            changed = db.execute(
                "UPDATE refunds SET state = ?, changed = ?, answer = COALESCE(?, answer), "
                "why = COALESCE(?, why), decided = CASE ? WHEN '' THEN decided ELSE ? END, "
                "listed = COALESCE(?, listed), place = COALESCE(?, place), "
                "sent = CASE ? WHEN 1 THEN ? ELSE sent END WHERE id = ? AND state = ?",
                (
                    state, now, None if answer is None else json.dumps(answer, ensure_ascii=False),
                    why, decided, decided, None if listed is None else json.dumps(list(listed)),
                    place, starts, now, entry.id, entry.state,
                ),
            ).rowcount  # fmt: skip
            if not changed:
                return None
            self.note(entry.id, who, did)
        return self.entry(entry.id)

    def repeated(self, entry: Entry, agent: str) -> None:
        with self.change() as db:
            db.execute("UPDATE refunds SET repeats = repeats + 1 WHERE id = ?", (entry.id,))
            self.note(entry.id, agent, f"asked for the same {self.thing} again, which was not sent")

    def was_checked(self, entry: Entry) -> None:
        with self.change() as db:
            db.execute("UPDATE refunds SET checked = ? WHERE id = ?", (self._now(), entry.id))

    def open(self, before: float) -> list[Entry]:
        """Refunds whose outcome isn't known, and that nobody has looked at since ``before``."""
        rows = self._rows(
            f"SELECT * FROM refunds WHERE state IN ({_marks(OPEN)}) AND watched = 0 AND {OURS} "
            "AND MAX(changed, COALESCE(checked, 0)) < ? "
            "ORDER BY MAX(changed, COALESCE(checked, 0)) LIMIT 50",
            *OPEN,
            *self._ours,
            before,
        )
        return [_entry(row) for row in rows]

    def unclear(self, before: float, since: float) -> list[Entry]:
        """Refunds left to a person that nobody looked up since ``before``."""
        rows = self._rows(
            f"SELECT * FROM refunds WHERE state = 'unclear' AND {OURS} AND asked > ? "
            "AND MAX(changed, COALESCE(checked, 0)) < ? ORDER BY checked LIMIT 20",
            *self._ours,
            since,
            before,
        )
        return [_entry(row) for row in rows]

    def for_people(self) -> list[Entry]:
        rows = self._rows(
            f"SELECT * FROM refunds WHERE state IN ('waiting', 'unclear') AND {OURS} "
            "ORDER BY changed LIMIT 200",
            *self._ours,
        )
        return [_entry(row) for row in rows]

    def latest(self, limit: int = 100) -> list[Entry]:
        rows = self._rows(
            f"SELECT * FROM refunds WHERE {OURS} ORDER BY changed DESC, id DESC LIMIT ?",
            *self._ours,
            limit,
        )
        return [_entry(row) for row in rows]

    def asked_again(self) -> list[Entry]:
        """What agents asked for more than once, the latest first."""
        rows = self._rows(
            f"SELECT * FROM refunds WHERE repeats > 0 AND {OURS} ORDER BY changed DESC, id DESC",
            *self._ours,
        )
        return [_entry(row) for row in rows]

    def totals(self, since: float) -> dict[str, dict[str, int]]:
        """For each currency: what went out, and what the guard kept from going out twice."""
        rows = self._rows(
            f"SELECT currency, SUM(CASE WHEN state IN ({_marks(MOVED)}) THEN amount ELSE 0 END), "
            f"SUM(CASE WHEN state IN ({_marks(MOVED)}) THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN repeats > 0 THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN repeats > 0 THEN amount ELSE 0 END) "
            f"FROM refunds WHERE changed > ? AND {OURS} GROUP BY currency",
            *MOVED,
            *MOVED,
            since,
            *self._ours,
        )
        names = ("sent_amount", "sent", "repeated", "repeated_amount")
        return {row[0]: dict(zip(names, tuple(row)[1:], strict=True)) for row in rows}

    # The big switch.

    def stopped(self) -> bool:
        return bool(self._rows("SELECT 1 FROM guard_switch"))

    def stop(self, who: str) -> None:
        """Every new refund waits for a person, until somebody lets them go again."""
        with self.change() as db:
            if db.execute("INSERT OR IGNORE INTO guard_switch VALUES (1)").rowcount:
                self.note(None, who, f"stopped all {self.thing}s")

    def go(self, who: str) -> None:
        with self.change() as db:
            if db.execute("DELETE FROM guard_switch").rowcount:
                self.note(None, who, f"let {self.thing}s go out again")

    # Agents. Each has its own key, which only works here.

    def new_agent(self, name: str, by: str) -> str:
        """Returns the key. It can't be shown again, because only its fingerprint is kept."""
        code = f"fg_{secrets.token_urlsafe(32)}"
        with self.change() as db:
            db.execute(
                "INSERT INTO agents (name, code, created) VALUES (?, ?, ?)",
                (name, _digest(code), self._now()),
            )
            self.note(None, by, f"made a key for the agent “{name}”")
        return code

    def agent(self, code: str) -> str | None:
        """The name of the agent with this key."""
        rows = self._rows("SELECT id, name, used FROM agents WHERE code = ?", _digest(code))
        if not rows:
            return None
        if (rows[0]["used"] or 0) < self._now() - 60:
            with suppress(sqlite3.Error), self.change() as db:  # Only for people to look at.
                db.execute("UPDATE agents SET used = ? WHERE id = ?", (self._now(), rows[0]["id"]))
        return str(rows[0]["name"])

    def agents(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._rows("SELECT id, name, created, used FROM agents")]

    def drop_agent(self, id: int, by: str) -> bool:
        with self.change() as db:
            row = db.execute("SELECT name FROM agents WHERE id = ?", (id,)).fetchone()
            if row is None:
                return False
            db.execute("DELETE FROM agents WHERE id = ?", (id,))
            self.note(None, by, f"deleted the key of the agent “{row['name']}”")
        return True

    # The log. Each line is sealed together with the one before it, so a later change shows.

    def note(self, refund: int | None, who: str, did: str) -> None:
        with self.change() as db:
            last = db.execute("SELECT seal FROM guard_log ORDER BY id DESC LIMIT 1").fetchone()
            at = self._now()
            seal = _seal(last["seal"] if last else "", at, refund, who, did)
            db.execute(
                "INSERT INTO guard_log (at, refund, who, did, seal) VALUES (?, ?, ?, ?, ?)",
                (at, refund, who, did, seal),
            )
            db.execute("INSERT OR REPLACE INTO guard_log_end VALUES (1, ?)", (seal,))

    def log(self, refund: int | None = None, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT id, at, refund, who, did FROM guard_log WHERE ? IS NULL OR refund = ? "
            "ORDER BY id DESC LIMIT ?",
            refund,
            refund,
            limit,
        )
        return [dict(row) for row in rows]

    def whole_log(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._rows("SELECT * FROM guard_log ORDER BY id")]

    def changed_line(self) -> int | None:
        """The first line of the log that was changed afterwards, or None if all are intact."""
        before, last = "", 0
        with self._lock, self._reading():
            lines = self._rows("SELECT * FROM guard_log ORDER BY id")
            end = self._rows("SELECT seal FROM guard_log_end")
        for row in lines:
            if row["seal"] != _seal(before, row["at"], row["refund"], row["who"], row["did"]):
                return int(row["id"])
            before, last = row["seal"], row["id"]
        return last + 1 if before != (end[0]["seal"] if end else "") else None


def key_for(account: str, payment: str, amount: int, number: int) -> str:
    """The same refund always gets the same key, even if the guard's own data was lost."""
    about = json.dumps([account, payment, amount, number])
    return f"fo-{hashlib.sha256(about.encode()).hexdigest()[:32]}"


def _marks(values: tuple[Any, ...]) -> str:
    return ", ".join("?" * len(values))


def _digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _seal(before: str, *line: Any) -> str:
    return hashlib.sha256(json.dumps([before, *line]).encode()).hexdigest()


def _entry(row: sqlite3.Row) -> Entry:
    values = dict(row)
    values["more"] = json.loads(values["more"])
    values["answer"] = json.loads(values["answer"]) if values["answer"] else None
    values["listed"] = tuple(json.loads(values["listed"]))
    values["everything"], values["watched"] = bool(values["everything"]), bool(values["watched"])
    return Entry(**values)
