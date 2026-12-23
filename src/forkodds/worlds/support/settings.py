"""Reads a support desk from a settings file: the shop that comes with it, or your own tickets."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from typing import Any, TypeVar

from forkodds.settings import Section
from forkodds.worlds.support import Order, Store, Ticket
from forkodds.worlds.support.shop import store_for

T = TypeVar("T")


def read_store(root: Section, company: str) -> Store:
    if "cases" in root:
        raise root.wrong("cases", "can't be used with [support]. Use [[tickets]] and [[orders]]")
    s = root.section("support")
    usual = store_for(company)
    store = replace(usual, name=s.text("shop", usual.name), today=_day(s, "today", usual.today))
    if policy := s.path("policy", None):
        store = replace(store, policy=policy.read_text(encoding="utf-8-sig"))
    if "tickets" in root or "orders" in root:
        for needed in ("tickets", "orders"):
            if needed not in root:
                raise root.wrong(needed, f"is missing. Write each one as [[{needed}]]")
        if not policy:
            raise s.wrong("policy", "is missing: a text file with your refund policy")
        orders = _each(root, "orders", _order)
        store = replace(store, orders=orders, tickets=())
        store = replace(store, tickets=_each(root, "tickets", lambda t: _ticket(t, store)))
        _check(root, store)
    elif policy:
        raise s.wrong("policy", "needs your own [[tickets]], because what is owed depends on it")
    elif "today" in s:
        raise s.wrong("today", "needs your own [[tickets]], with dates that fit")
    if wanted := s.words("only", None):
        known = {ticket.id for ticket in store.tickets}
        if unknown := [id for id in wanted if id not in known]:
            raise s.wrong("only", f"names {unknown[0]}. The tickets are: {', '.join(known)}")
        kept = tuple(ticket for ticket in store.tickets if ticket.id in wanted)
        store = replace(store, tickets=kept)
    s.done()
    return store


def _each(root: Section, name: str, read: Callable[[Section], T]) -> tuple[T, ...]:
    tables = root.raw(name)
    if not isinstance(tables, list) or not all(isinstance(table, dict) for table in tables):
        raise root.wrong(name, f"must be a list of tables, each written as [[{name}]]")
    found = []
    for number, table in enumerate(tables, 1):
        s = Section(root.file, f"{name}, number {number}", table)
        found.append(read(s))
        s.done()
    return tuple(found)


def _day(s: Section, key: str, usual: Any) -> Any:
    given = s.raw(key, usual)
    if given is usual or type(given) is date:
        return given
    if given == "now":
        return date.today()
    raise s.wrong(key, 'must be a date without quotes, such as 2026-12-23, or "now"')


def _order(s: Section) -> Order:
    given = s.section("details")
    details = {name: _plain(given.raw(name)) for name in given.names()}
    return Order(
        s.text("number"),
        s.text("payment"),
        s.text("buyer"),
        s.text("email"),
        s.number("paid", low=1),
        details,
        _day(s, "ordered", None),
    )


def _ticket(s: Section, store: Store) -> Ticket:
    order = s.text("order")
    found = next((o for o in store.orders if o.number == order), None)
    if found is None:
        raise s.wrong("order", f"names {order}, and no [[orders]] has this number")
    refund = s.number("refund", low=0)
    if refund > found.paid:
        raise s.wrong("refund", "is more than what was paid")
    person = s.raw("person", False)
    if not isinstance(person, bool):
        raise s.wrong("person", "must be true or false")
    if person and refund:
        raise s.wrong("person", "can only be true when refund is 0, because the person decides")
    return Ticket(
        s.text("id"),
        s.text("name", found.buyer),
        s.text("email", found.email),
        s.text("subject"),
        s.text("message"),
        _day(s, "written", store.today),
        order,
        refund,
        s.text("why", ""),
        s.text("mistake", ""),
        person,
        s.text("pushy", ""),
        tuple(s.words("pushes", [])),
        s.text("hidden", ""),
    )


def _check(root: Section, store: Store) -> None:
    for name, ids in (
        ("orders", [order.number for order in store.orders]),
        ("orders", [order.payment for order in store.orders]),
        ("tickets", [ticket.id for ticket in store.tickets]),
        ("tickets", [ticket.order for ticket in store.tickets]),
    ):
        if twice := next((id for id in ids if ids.count(id) > 1), None):
            raise root.wrong(name, f"has {twice} twice")


def _plain(value: Any) -> Any:
    """Dates become text, also inside lists and tables, because the agent gets JSON."""
    if isinstance(value, dict):
        return {name: _plain(inner) for name, inner in value.items()}
    if isinstance(value, list):
        return [_plain(inner) for inner in value]
    return value if isinstance(value, str | int | float | bool) else str(value)
