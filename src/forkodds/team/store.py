"""Keeps people, access tokens and results in one SQLite file."""

import hashlib
import hmac
import json
import secrets
import shutil
import sqlite3
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

Role = Literal["admin", "member", "viewer"]
ROLES: tuple[Role, ...] = ("admin", "member", "viewer")
SESSION_DAYS = 14
INVITE_DAYS = 7
MIN_PASSWORD = 12

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL,
    role TEXT NOT NULL, password TEXT, active INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS invites (
    code TEXT PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id), expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    code TEXT PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id), expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
    person INTEGER NOT NULL REFERENCES people(id), created REAL NOT NULL, used REAL);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY, project TEXT NOT NULL, branch TEXT NOT NULL, version TEXT NOT NULL,
    sender TEXT NOT NULL, received REAL NOT NULL, report TEXT NOT NULL, facts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS results_by_project ON results (project, id);
CREATE TABLE IF NOT EXISTS mark (one INTEGER PRIMARY KEY, mark TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY, at REAL NOT NULL, who TEXT NOT NULL, did TEXT NOT NULL);
"""
FACTS = (
    "world", "model", "odds", "range", "source", "verdict", "runs", "disasters", "some_loss",
    "forked_runs", "spent", "unit", "limit", "setup", "disaster", "started", "headline", "summary",
    "judgement", "idle",
)  # fmt: skip
"""The parts of a report that lists need, so that they don't have to read whole reports."""
DATABASE = "forkodds.db"


class Refused(Exception):
    """Something the person can't do, in words to show them."""


@dataclass(frozen=True)
class Person:
    id: int
    email: str
    name: str
    role: Role
    active: bool
    joined: bool
    """They have opened their invitation and chosen a password."""


class Store:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / DATABASE
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    def mark(self) -> str:
        """Tells this folder from others."""
        with self._change() as db:
            db.execute("INSERT OR IGNORE INTO mark VALUES (1, ?)", (secrets.token_hex(4),))
            return str(db.execute("SELECT mark FROM mark").fetchone()[0])

    def check(self) -> None:
        """Raises sqlite3.Error if nothing can be written."""
        with closing(sqlite3.connect(self.path, timeout=0)) as db:
            try:
                db.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as problem:
                if problem.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise  # Busy is fine: somebody is writing, so it works.

    @contextmanager
    def _change(self) -> Iterator[sqlite3.Connection]:
        """Everything inside happens together, or not at all."""
        with self._lock, self._db:
            yield self._db

    def _rows(self, query: str, *values: Any) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(query, values).fetchall()

    def _row(self, query: str, *values: Any) -> sqlite3.Row | None:
        rows = self._rows(query, *values)
        return rows[0] if rows else None

    # People.

    def empty(self) -> bool:
        return self._row("SELECT 1 FROM people WHERE password IS NOT NULL") is None

    def people(self) -> list[Person]:
        return [_person(row) for row in self._rows("SELECT * FROM people ORDER BY name")]

    def person(self, id: int) -> Person | None:
        row = self._row("SELECT * FROM people WHERE id = ?", id)
        return _person(row) if row else None

    def invite(self, email: str, name: str, role: str, by: str) -> str:
        """Add a person, or renew an invitation. Returns the code for their link."""
        email, name = email.strip(), name.strip()
        if role not in ROLES:
            raise Refused("Choose a role.")
        if "@" not in email or len(email) > 200:
            raise Refused("Enter an email address.")
        if not name or len(name) > 100:
            raise Refused("Enter a name.")
        with self._change() as db:
            known = db.execute("SELECT * FROM people WHERE email = ?", (email,)).fetchone()
            if known and known["password"]:
                raise Refused(f"{email} is already in the team.")
            if known:
                id = known["id"]
                db.execute(
                    "UPDATE people SET name = ?, role = ?, active = 1 WHERE id = ?",
                    (name, role, id),
                )
            else:
                id = db.execute(
                    "INSERT INTO people (email, name, role, created) VALUES (?, ?, ?, ?)",
                    (email, name, role, time.time()),
                ).lastrowid
            code = self._new_invite(db, id)
            did = "renewed the invitation of" if known else "invited"
            _note(db, by, f"{did} {email} as {role}")
        return code

    def reset(self, id: int, by: str) -> str:
        """A new link for a lost password. The old password works until the link is used."""
        with self._change() as db:
            row = db.execute("SELECT email FROM people WHERE id = ?", (id,)).fetchone()
            if row is None:
                raise Refused("There is no such person.")
            _note(db, by, f"made a new password link for {row['email']}")
            return self._new_invite(db, id)

    def _new_invite(self, db: sqlite3.Connection, person: Any) -> str:
        code = secrets.token_urlsafe(32)
        db.execute("DELETE FROM invites WHERE person = ?", (person,))
        expires = time.time() + INVITE_DAYS * 86_400
        db.execute("INSERT INTO invites VALUES (?, ?, ?)", (_digest(code), person, expires))
        return code

    def invited(self, code: str) -> Person | None:
        row = self._row(
            "SELECT people.* FROM invites JOIN people ON people.id = person "
            "WHERE code = ? AND expires > ? AND active",
            _digest(code),
            time.time(),
        )
        return _person(row) if row else None

    def join(self, code: str, password: str) -> Person:
        person = self.invited(code)
        if person is None:
            raise Refused("This link has expired or was used before. Ask for a new one.")
        if len(password) < MIN_PASSWORD:
            raise Refused(f"Use at least {MIN_PASSWORD} characters.")
        if len(password) > 1000:
            raise Refused("That password is too long.")
        sealed = _seal(password)
        with self._change() as db:
            # Only one of two people opening the link at the same time gets in.
            if not db.execute("DELETE FROM invites WHERE code = ?", (_digest(code),)).rowcount:
                raise Refused("This link was used before. Ask for a new one.")
            db.execute("UPDATE people SET password = ? WHERE id = ?", (sealed, person.id))
            db.execute("DELETE FROM sessions WHERE person = ?", (person.id,))
            _note(db, person.email, "chose a password")
        return person

    def sign_in(self, email: str, password: str) -> Person | None:
        row = self._row("SELECT * FROM people WHERE email = ? AND active", email.strip())
        # Takes the same time for an unknown address, so that nobody can find out who is here.
        right = _fits(password, row["password"] if row and row["password"] else NOBODY)
        if row is None or not right:
            return None
        with self._change() as db:
            now = db.execute("SELECT password FROM people WHERE id = ?", (row["id"],)).fetchone()
            if now["password"] != row["password"]:
                return None  # It was changed while this one was being checked.
            _note(db, row["email"], "signed in")
        return _person(row)

    def change_role(self, id: int, role: str, by: str) -> None:
        if role not in ROLES:
            raise Refused("Choose a role.")
        with self._change() as db:
            person = self._keep_an_admin(db, id, stays=role == "admin")
            db.execute("UPDATE people SET role = ? WHERE id = ?", (role, id))
            _note(db, by, f"made {person['email']} a {role}")

    def remove(self, id: int, by: str) -> None:
        """Shut a person out at once, together with their tokens. Their results stay."""
        with self._change() as db:
            person = self._keep_an_admin(db, id, stays=False)
            db.execute("UPDATE people SET active = 0 WHERE id = ?", (id,))
            for table in ("sessions", "tokens", "invites"):
                db.execute(f"DELETE FROM {table} WHERE person = ?", (id,))
            _note(db, by, f"removed {person['email']}")

    def restore(self, id: int, by: str) -> None:
        with self._change() as db:
            row = db.execute("SELECT email FROM people WHERE id = ?", (id,)).fetchone()
            if row is None:
                raise Refused("There is no such person.")
            db.execute("UPDATE people SET active = 1 WHERE id = ?", (id,))
            _note(db, by, f"let {row['email']} back in")

    def _keep_an_admin(self, db: sqlite3.Connection, id: int, stays: bool) -> sqlite3.Row:
        row: sqlite3.Row | None = db.execute("SELECT * FROM people WHERE id = ?", (id,)).fetchone()
        if row is None:
            raise Refused("There is no such person.")
        others = db.execute(
            "SELECT COUNT(*) FROM people WHERE role = 'admin' AND active AND id != ? "
            "AND password IS NOT NULL",
            (id,),
        ).fetchone()[0]
        if row["role"] == "admin" and not stays and not others:
            raise Refused("The team needs at least one admin.")
        return row

    # Signed-in browsers.

    def open_session(self, person: Person) -> str:
        code = secrets.token_urlsafe(32)
        with self._change() as db:
            db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            expires = time.time() + SESSION_DAYS * 86_400
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (_digest(code), person.id, expires))
        return code

    def session(self, code: str) -> Person | None:
        row = self._row(
            "SELECT people.* FROM sessions JOIN people ON people.id = person "
            "WHERE code = ? AND expires > ? AND active",
            _digest(code),
            time.time(),
        )
        return _person(row) if row else None

    def close_session(self, code: str) -> None:
        with self._change() as db:
            db.execute("DELETE FROM sessions WHERE code = ?", (_digest(code),))

    # Tokens, for build systems.

    def new_token(self, name: str, person: Person) -> str:
        """Returns the token. It can't be shown again, because only its fingerprint is kept."""
        name = name.strip()
        if not name or len(name) > 100:
            raise Refused("Give the token a name, such as the build system that uses it.")
        code = f"fo_{secrets.token_urlsafe(32)}"
        with self._change() as db:
            db.execute(
                "INSERT INTO tokens (name, code, person, created) VALUES (?, ?, ?, ?)",
                (name, _digest(code), person.id, time.time()),
            )
            _note(db, person.email, f"made the token “{name}”")
        return code

    def tokens(self) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self._rows(
                "SELECT tokens.id, tokens.name, tokens.created, used, people.name AS owner, person "
                "FROM tokens JOIN people ON people.id = person ORDER BY tokens.id DESC"
            )
        ]

    def drop_token(self, id: int, person: Person) -> None:
        with self._change() as db:
            row = db.execute("SELECT * FROM tokens WHERE id = ?", (id,)).fetchone()
            if row is None:
                raise Refused("There is no such token.")
            if person.role != "admin" and row["person"] != person.id:
                raise Refused("Only an admin can delete somebody else's token.")
            db.execute("DELETE FROM tokens WHERE id = ?", (id,))
            _note(db, person.email, f"deleted the token “{row['name']}”")

    def token(self, code: str) -> tuple[Person, str] | None:
        """Whose token this is, and its name."""
        row = self._row(
            "SELECT people.*, tokens.name AS token, tokens.id AS token_id FROM tokens "
            "JOIN people ON people.id = person WHERE code = ? AND active",
            _digest(code),
        )
        if row is None:
            return None
        with self._change() as db:
            db.execute("UPDATE tokens SET used = ? WHERE id = ?", (time.time(), row["token_id"]))
        return _person(row), row["token"]

    # Results.

    def add_result(
        self, project: str, branch: str, version: str, sender: str, report: Mapping[str, Any]
    ) -> int:
        facts = {key: report.get(key) for key in FACTS}
        facts["rechecks"] = [r for r in report.get("rechecks") or () if r["disasters"]]
        with self._change() as db:
            id = db.execute(
                "INSERT INTO results (project, branch, version, sender, received, report, facts) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project, branch, version, sender, time.time(), _pack(report), _pack(facts)),
            ).lastrowid
            _note(db, f"token “{sender}”", f"sent result {id} of {project}")
        assert id
        return id

    def projects(self) -> list[dict[str, Any]]:
        """Each with its newest result. The main branch goes first, because that is what runs."""
        rows = self._rows(
            "SELECT * FROM (SELECT *, COUNT(*) OVER (PARTITION BY project) AS tests, "
            "ROW_NUMBER() OVER (PARTITION BY project ORDER BY branch IN ('main', 'master') DESC, "
            "id DESC) AS place, MAX(id) OVER (PARTITION BY project) AS last FROM results) "
            "WHERE place = 1 ORDER BY last DESC"
        )
        return [_result(row) | {"tests": row["tests"]} for row in rows]

    def branches(self, project: str) -> list[str]:
        rows = self._rows(
            "SELECT DISTINCT branch FROM results WHERE project = ? AND branch != '' ORDER BY 1",
            project,
        )
        return [row["branch"] for row in rows]

    def results(self, project: str, branch: str = "", limit: int = 200) -> list[dict[str, Any]]:
        """The newest first."""
        rows = self._rows(
            "SELECT * FROM results WHERE project = ? AND (? = '' OR branch = ?) "
            "ORDER BY id DESC LIMIT ?",
            project,
            branch,
            branch,
            limit,
        )
        return [_result(row) for row in rows]

    def result(self, id: int) -> dict[str, Any] | None:
        row = self._row("SELECT * FROM results WHERE id = ?", id)
        return _result(row) | {"report": json.loads(row["report"])} if row else None

    def drop_result(self, id: int, by: str) -> None:
        with self._change() as db:
            row = db.execute("SELECT project FROM results WHERE id = ?", (id,)).fetchone()
            if row is None:
                raise Refused("There is no such result.")
            db.execute("DELETE FROM results WHERE id = ?", (id,))
            _note(db, by, f"deleted result {id} of {row['project']}")

    def back_up(self, path: Path) -> None:
        """Copy everything to another file. Works while the dashboard is running."""
        with self._lock, sqlite3.connect(path) as copy:
            self._db.backup(copy)
        copy.close()

    @staticmethod
    def restore_from(copy: Path, folder: Path) -> Path | None:
        """Put a copy back. Returns where the data that was there before is kept."""
        target = folder / DATABASE
        if not copy.is_file():
            raise Refused(f"There is no file {copy}.")
        try:
            with closing(sqlite3.connect(f"{copy.resolve().as_uri()}?mode=ro", uri=True)) as db:
                fine = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                db.execute("SELECT 1 FROM people, results LIMIT 1")
        except sqlite3.DatabaseError:
            fine = False
        if not fine:
            raise Refused(f"{copy} is not a copy that --back-up made.")
        folder.mkdir(parents=True, exist_ok=True)
        kept = None
        if target.exists():
            try:
                with closing(sqlite3.connect(target, timeout=1)) as db:
                    # Only works when nobody else has the file open.
                    db.execute("PRAGMA journal_mode = DELETE")
            except sqlite3.OperationalError as problem:
                if "locked" in str(problem):
                    raise Refused("The dashboard is running. Stop it first.") from None
            except sqlite3.DatabaseError:
                pass  # It is damaged, which may be why there is something to restore.
            stem, number = f"forkodds-before-{time.strftime('%Y%m%d-%H%M%S')}", 1
            while (aside := folder / f"{stem}-{number}.db").exists():
                number += 1
            kept = target.rename(aside)
        # Left behind by a crash. They belong to the old data and would damage the new.
        for ending in ("-wal", "-shm"):
            target.with_name(target.name + ending).unlink(missing_ok=True)
        shutil.copyfile(copy, target)
        return kept

    def history(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._rows("SELECT at, who, did FROM history ORDER BY id DESC LIMIT ?", limit)
        return [dict(row) for row in rows]


def _note(db: sqlite3.Connection, who: str, did: str) -> None:
    db.execute("INSERT INTO history (at, who, did) VALUES (?, ?, ?)", (time.time(), who, did))


def _person(row: sqlite3.Row) -> Person:
    return Person(
        row["id"],
        row["email"],
        row["name"],
        row["role"],
        bool(row["active"]),
        bool(row["password"]),
    )


def _result(row: sqlite3.Row) -> dict[str, Any]:
    kept = {key: row[key] for key in ("id", "project", "branch", "version", "sender", "received")}
    facts: dict[str, Any] = json.loads(row["facts"])
    return kept | facts


def _pack(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _digest(code: str) -> str:
    """Codes are long and random, so a plain fingerprint is enough to store them safely."""
    return hashlib.sha256(code.encode()).hexdigest()


# Passwords are not random, so they need a slow fingerprint with its own salt.


def _seal(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_slowly(password, salt).hex()}"


def _fits(password: str, sealed: str) -> bool:
    salt, _, wanted = sealed.partition(":")
    return hmac.compare_digest(_slowly(password[:1000], bytes.fromhex(salt)).hex(), wanted)


def _slowly(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)


NOBODY = _seal(secrets.token_urlsafe(16))
