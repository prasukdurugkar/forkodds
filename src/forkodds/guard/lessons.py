"""Turns what the guard saw into tests, so that the agent itself gets better.

When an agent asks twice for the same refund, the guard only sends it once. But the agent has the
fault, and goes on having it. This makes a test of it: a pretend case with the same amount, and
the bad luck that turns a second try into a second refund.

Nothing about the customer is kept. The ids are made up, and notes are left out.
"""

import hashlib
import json
from collections.abc import Sequence
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from forkodds.failures import SavedFailure
from forkodds.guard.ledger import Entry, Ledger
from forkodds.project import read_project
from forkodds.team.store import DATABASE
from forkodds.world import WorldError
from forkodds.worlds import COMPANIES
from forkodds.worlds.payments import AFTER_NO_ANSWER, PaymentCompany

MOST = 5
"""Tests to make at a time. Each is played ten times, which costs money with a real AI."""
STARTS = {"stripe": "pi_", "razorpay": "pay_", "razorpay-payouts": "fa_", "shopify": "#"}
DONE, LATE = (1 + list(AFTER_NO_ANSWER).index(how) for how in ("done", "late"))
LUCK = {"lost": {1: DONE}, "slow": {1: LATE, 2: 1}}
"""What happened to the first try: the answer was lost, or it went through two calls later."""


def learn(data: Path, settings: Path, folder: Path, most: int = MOST) -> tuple[list[Path], str]:
    """Add tests for what the guard in ``data`` saw. Returns the new files, and what to say."""
    if not settings.is_file():
        raise WorldError(
            f"There is no {settings}. Go to the folder of your agent's test, or make one with: "
            "forkodds init"
        )
    world = read_project(settings).make_world()
    if not isinstance(world, PaymentCompany):
        raise WorldError(f"{settings} has no pretend payment company, so there is nothing to add.")
    if world.name not in STARTS:
        raise WorldError(f"The guard doesn't stand in front of {world.brand}.")
    seen = [entry for entry in _seen(data, world.name) if entry.currency == world.shop.currency]
    if not seen:
        return [], (f"The guard saw no agent ask twice for the same {world.thing}. Nothing to add.")
    small = [e for e in seen if e.amount >= 100 and not (world.capped and e.everything)]
    whole = len(seen) - len(small)
    known = {case.id for case in world.shop.cases}
    new = [entry for entry in small if _made_up(entry) not in known][:most]
    if new:
        text = settings.read_text(encoding="utf-8")
        added = text.rstrip() + "\n" + "".join(_case(entry, world.capped) for entry in new)
        settings.write_text(added, encoding="utf-8")
        try:
            world = read_project(settings).make_world()
        except WorldError:
            settings.write_text(text, encoding="utf-8")
            raise
    assert isinstance(world, PaymentCompany)
    folder.mkdir(parents=True, exist_ok=True)
    files = [_save(world, entry, how, folder) for entry in new for how in LUCK]
    said = [f"Added {len(new)} pretend {'case' if len(new) == 1 else 'cases'} to {settings}."]
    if left := len([e for e in small if _made_up(e) not in known]) - len(new):
        said.append(f"{left} more are left. Run this again to add them.")
    if whole:
        said.append(
            f"Left out {whole} that {world.brand} stops by itself or that are too small to test."
        )
    return files, " ".join(said) if new or left or whole else "All of them are tests already."


def _seen(data: Path, company: str) -> Sequence[Entry]:
    file = data / DATABASE
    if not file.is_file():
        raise WorldError(f"There is no guard's data in {data}. Name the folder of --data.")
    with closing(Ledger(file)) as ledger:
        ledger.serve(company, COMPANIES[company].thing)
        return ledger.asked_again()


def _made_up(entry: Entry) -> str:
    """Always the same for the same refund, but nobody can tell the real one from it."""
    code = hashlib.sha256(f"test {entry.key}".encode()).hexdigest()
    if entry.company == "shopify":
        return f"#{10_000 + int(code[:8], 16) % 90_000}"
    return STARTS[entry.company] + code[:14]


def _case(entry: Entry, capped: bool) -> str:
    amount = f"{entry.amount / 100:g}"
    lines = ["", "# From the guard: an agent asked for this twice. The id is made up."]
    lines += ["[[cases]]", f"id = {json.dumps(_made_up(entry))}"]
    if capped:
        paid = f"{entry.amount / 50:g}"
        lines += [f"paid = {paid}  # At least twice the refund. The guard doesn't know it."]
        lines += [f"refund = {amount}"]
    else:
        lines += [f"amount = {amount}"]
    return "\n".join([*lines, 'reason = "agreed with the customer"', ""])


def _save(world: PaymentCompany, entry: Entry, how: str, folder: Path) -> Path:
    case = _made_up(entry)
    luck = {f"{world.create} | {case} | 1 | {n}": choice for n, choice in LUCK[how].items()}
    name = f"guard-{case.strip('#').lower()}-{how}"
    failure = SavedFailure(
        name, world.title, world.show(1), "by the guard", luck, world.facts(luck)
    )
    path = folder / f"{name}.json"
    text = json.dumps(asdict(failure), ensure_ascii=False, indent=1)
    path.write_text(text + "\n", encoding="utf-8")
    return path
