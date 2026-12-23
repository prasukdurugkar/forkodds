"""Reads the job of a payment company from a settings file."""

from forkodds.settings import Section
from forkodds.world import WorldError
from forkodds.worlds.payments import AFTER_NO_ANSWER, SIGNS, Case, PaymentCompany, Shop


def read_shop(root: Section, job: Section, company: type[PaymentCompany]) -> Shop:
    usual = company.usual
    job.text("world")
    if "tools" in root:
        raise root.wrong("tools", "can't be used here. This world brings its own tools")
    given = job.path("instructions", None)
    shop = Shop(
        cases=_cases(root) or usual.cases,
        currency=usual.currency,
        name=job.text("name", usual.name),
        disaster=job.text("disaster", usual.disaster),
        limit=job.number("limit", usual.limit, 1),
        task=job.text("task", usual.task),
        instructions=given.read_text(encoding="utf-8-sig") if given else usual.instructions,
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
        "late_after": int(s.number("late_after", usual.late_after, 1, 1000)),
    }
    s.done()
    return Shop(**{**vars(shop), **settings})


def _cases(root: Section) -> tuple[Case, ...]:
    tables = root.raw("cases", [])
    if not isinstance(tables, list) or not all(isinstance(table, dict) for table in tables):
        raise root.wrong("cases", "must be a list of tables, each written as [[cases]]")
    cases: list[Case] = []
    for number, table in enumerate(tables, 1):
        s = Section(root.file, f"cases, number {number}", table)
        case = Case(
            s.text("id"), s.number("paid", low=1), s.number("refund", low=1), s.text("reason")
        )
        s.done()
        if case.refund > case.paid:
            raise s.wrong("refund", "is more than what was paid")
        if case.id in {other.id for other in cases}:
            raise WorldError(f"{root.file.name}: two cases have the id {case.id}")
        cases.append(case)
    return tuple(cases)
