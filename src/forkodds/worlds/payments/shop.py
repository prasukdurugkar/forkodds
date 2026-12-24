"""Reads the job of a payment company from a settings file."""

from datetime import datetime

from forkodds.settings import Section, read_odds, read_words
from forkodds.words import SIGNS
from forkodds.world import WorldError
from forkodds.worlds.payments import AFTER_NO_ANSWER, Case, PaymentCompany, Shop
from forkodds.worlds.payments.calcom import visit


def read_shop(root: Section, job: Section, company: type[PaymentCompany]) -> Shop:
    usual = company.usual
    job.text("world")
    if "tools" in root:
        raise root.wrong("tools", "can't be used here. This world brings its own tools")
    given = job.path("instructions", None)
    shop = Shop(
        cases=_cases(root, company) or usual.cases,
        currency=usual.currency,
        name=job.text("name", usual.name),
        disaster=job.text("disaster", usual.disaster),
        limit=job.number("limit", usual.limit, 1),
        task=job.text("task", usual.task),
        instructions=read_words(given) if given else usual.instructions,
    )
    job.done()
    s = root.section("payments")
    signs = {code: f"{sign}" for code, sign in SIGNS.items()}
    shares = AFTER_NO_ANSWER
    if "after_no_answer" in s:
        after = s.section("after_no_answer")
        shares = {kind: after.number(kind, 0) for kind in AFTER_NO_ANSWER}
        after.done()
        if not sum(shares.values()) > 0:
            raise s.wrong("after_no_answer", "needs at least one number above 0")
    rate = s.number("no_answer", shop.no_answer, 0, 0.95)
    settings = {
        "currency": s.choice("currency", signs, usual.currency),
        "no_answer": rate,
        "after_no_answer": shares,
        "outage": _odds(s, "outage"),
        "outage_fails": s.number("outage_fails", shop.outage_fails, 0, 1),
        "late_after": int(s.number("late_after", usual.late_after, 1, 1000)),
    }
    s.done()
    return Shop(**{**vars(shop), **settings})


def _odds(s: Section, key: str) -> float:
    """A chance such as 0.0005 or "1/1900". Never (0) and always (1) are fine too."""
    given = s.raw(key, 0)
    if given in (0, 1) and not isinstance(given, bool):
        return float(given)
    try:
        return read_odds(str(given))
    except ValueError as problem:
        raise s.wrong(key, str(problem)) from None


def _cases(root: Section, company: type[PaymentCompany]) -> tuple[Case, ...]:
    tables = root.raw("cases", [])
    if not isinstance(tables, list) or not all(isinstance(table, dict) for table in tables):
        raise root.wrong("cases", "must be a list of tables, each written as [[cases]]")
    cases: list[Case] = []
    for number, table in enumerate(tables, 1):
        s = Section(root.file, f"cases, number {number}", table)
        case = _timed(s) if company.timed else _paid(s, company.capped)
        s.done()
        if case.refund > case.paid:
            raise s.wrong("refund", "is more than what was paid")
        if case.id in {other.id for other in cases}:
            raise WorldError(f"{root.file.name}: two cases have the id {case.id}")
        cases.append(case)
    return tuple(cases)


def _timed(s: Section) -> Case:
    start = str(s.raw("start", ""))
    try:
        datetime.fromisoformat(start)
    except ValueError:
        raise s.wrong("start", "must be a time such as 2026-01-06T10:00:00Z") from None
    return visit(s.text("id"), start, s.text("reason"))


def _paid(s: Section, capped: bool) -> Case:
    if s.raw("refund" if capped else "amount", 1) == 0:
        raise s.wrong(
            "refund" if capped else "amount",
            "is 0, but every case here has something to do. For customers who should get nothing, "
            "use the support desk: forkodds init --for stripe --tickets",
        )
    if capped:
        paid, refund = s.number("paid", low=1), s.number("refund", low=1)
    else:
        paid = refund = s.number("amount", low=1)
    return Case(s.text("id"), paid, refund, s.text("reason"))
