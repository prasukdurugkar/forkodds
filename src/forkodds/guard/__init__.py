"""Stands between an agent and the payment company, and makes sure that no refund goes out twice.
The same goes for payouts. The code calls both a refund.

The agent uses the guard's address instead of the company's, and never has the real key. For every
refund the guard

1. looks at its own list and at the company's, whether this refund was already sent,
2. asks a person first when the company's rules say so,
3. writes down what it is about to do, and sends it with a key that is always the same,
4. finds out what happened when no answer comes, before anybody can try again.

An agent that asks twice gets the answer of the first time. Whatever the guard can't be sure
about, it holds.
"""

import threading
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from typing import Literal

from forkodds.guard.companies import (
    Answer,
    Asked,
    BadRequest,
    Call,
    Company,
    Payment,
)
from forkodds.guard.ledger import MOVED, OPEN, Entry, Ledger
from forkodds.guard.rules import Rules, show

Send = Callable[[Call], Answer | None]
"""Passes a request on to the company. None means that no answer came."""

DAY = 86_400
MOST_TRIES = 4
LONGEST_PAUSE = 8
CHECK_EVERY = 30
"""In seconds. How often the guard looks again at refunds that it isn't sure about."""
LOOK_EVERY, LOOK_FOR = 300, 15 * DAY
"""The same for refunds that were left to a person. They may still show up at the company."""
PATIENCE = 40
"""In seconds. How long the guard takes for one refund when no agent waits for the answer."""
RENEWED = 30 * DAY
"""How far back the guard reads the company's list, if the same person is paid again and again. It
is longer than everything that the guard still has to find on it."""
MARK = "ForkOdds-Guard"
"""The header that says what the guard did."""

Outcome = Literal["done", "refused", "unknown", "later"]


class Guard:
    def __init__(
        self,
        rules: Rules,
        ledger: Ledger,
        send: Send,
        tell: Callable[[str], None] = lambda text: None,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """``tell`` lets people know that they are needed."""
        self.rules = rules
        self.ledger = ledger
        self.company: Company = rules.make_company()
        ledger.serve(rules.company, self.company.thing)
        self._send = send
        self._tell = tell
        self._now = now
        self._sleep = sleep
        self._locks: dict[str, threading.Lock] = {}
        self._users: Counter[str] = Counter()
        self._locks_lock = threading.Lock()
        self._time = threading.local()

    # What agents can do.

    def handle(
        self,
        agent: str,
        method: str,
        path: str,
        query: str = "",
        body: bytes = b"",
        headers: Mapping[str, str] | None = None,
    ) -> Answer:
        """Answer a request that was meant for the company. The names of headers are small."""
        headers = headers or {}
        with self._within(self.rules.answer_within):
            try:
                if method == "GET" and self.company.may_read(path):
                    return self._read(path, query, headers)
                if method == "POST" and self.company.creates.fullmatch(path):
                    kind = headers.get("content-type", "")
                    if (question := self.company.looks(body, kind)) is not None:
                        call = Call(method, path, query, question, "application/json")
                        return self._ask(call) or self._unreachable()
                    if self.rules.only_watch:
                        return self._watch(agent, Call(method, path, query, body), headers)
                    return self._refund(agent, self._asked(path, query, body, headers))
            except BadRequest as problem:
                return self._say(str(problem), "bad_request", 400)
        return self._say(
            f"The guard only lets {self.company.thing}s and their lookups through, so {method} "
            f"{path[:100]} was not sent to {self.company.name}.",
            "not_allowed",
            403,
        )

    def _asked(self, path: str, query: str, body: bytes, headers: Mapping[str, str]) -> Asked:
        if query:
            raise BadRequest(
                f"Send the parts of a {self.company.thing} in the body, not in the address."
            )
        asked = self.company.asked(path, body, headers.get("content-type", ""), headers)
        self._check_account(asked.account)
        return asked

    def _check_account(self, account: str) -> None:
        # With its own account named, the company sees the same payment, but the guard another one.
        if account and account not in self.rules.accounts:
            if self.company.renews:
                raise BadRequest(
                    f"This guard doesn't pay from the account {account[:100]}. If it should, add "
                    "it to accounts under [guard] in the settings file."
                )
            raise BadRequest(
                f"This guard doesn't act for the account {account}. If it should, and it isn't "
                "your own, add it to accounts under [guard] in the settings file."
            )

    def _read(self, path: str, query: str, headers: Mapping[str, str]) -> Answer:
        account = self.company.account(headers, query)
        self._check_account(account)
        passed = {h: headers[h.lower()] for h in self.company.passed_on if h.lower() in headers}
        call = Call("GET", path, query, headers=passed)
        return self._ask(self.company.on_account(call, account)) or self._unreachable()

    def _refund(self, agent: str, asked: Asked) -> Answer:
        payment = self._find(asked)
        if isinstance(payment, Answer):
            return payment
        with self._only(f"{asked.account} {payment.id}") as free:
            if not free:
                return self._still_finding_out()
            entries = self._settled(self._entries(asked, payment))
            if unsure := next((e for e in entries if e.open), None):
                if _same(unsure, asked, payment):
                    self.ledger.repeated(unsure, agent)
                return self._still_finding_out()
            listed = self._refunds_of(asked, payment)
            if listed is not None:
                entries = self._corrected(entries, listed)
            if earlier := _repeated(entries, asked, payment):
                self.ledger.repeated(earlier, agent)
                return self._about(earlier, "repeat", asked)
            if listed is None:
                return self._unreachable()
            payment = self._with(payment, listed, asked)
            amount = payment.left if asked.amount is None else asked.amount
            if amount < self.company.smallest:
                gone = not self.company.renews and not payment.left
                left = "Nothing is left to refund." if gone else "The amount is too small."
                return self._say(f"{left} Nothing was sent.", "nothing_left", 400)
            taken = {self.company.stamp_of(refund) for refund in listed}
            entry = self._enter(agent, asked, payment, amount, taken)
            if entry is None:
                return self._still_finding_out()
            if entry.state == "waiting":
                self._call_for_help(entry)
                return self._about(entry, "waiting")
            entry = self._find_out(entry, first=True)
            return self._about(entry, "sent" if entry.state == "done" else "refused", asked)

    def _enter(
        self, agent: str, asked: Asked, payment: Payment, amount: int, taken: Collection[str]
    ) -> Entry | None:
        """Write the refund down, before anything is sent. None if another server was faster."""
        # No other refund may be written down in between, or two could each fit under the limit.
        with self.ledger.change():
            entries = self._entries(asked, payment)
            if any(e.open for e in entries) or _repeated(entries, asked, payment):
                return None
            why = self._why_ask(asked, payment, amount, entries)
            return self.ledger.add(
                self.rules.company,
                asked.account,
                payment.id,
                amount,
                payment.currency,
                asked.amount is None,
                asked.claim,
                asked.more,
                "waiting" if why else "sending",
                " ".join(why),
                agent,
                listed=payment.known,
                taken=taken,
            )

    def _why_ask(
        self, asked: Asked, payment: Payment, amount: int, entries: Sequence[Entry]
    ) -> list[str]:
        """The reasons why a person has to agree. None at all means that it can go out."""
        rules, reasons, company = self.rules, [], self.company
        if self.ledger.stopped():
            reasons.append(f"Somebody has stopped all {company.thing}s for now.")
        currency = payment.currency
        if currency != rules.currency:
            reasons.append(f"It is in {currency}, and your rules are in {rules.currency}.")
        elif amount > rules.ask_above:
            reasons.append(f"It is more than {rules.show(rules.ask_above)}.")
        before = max(payment.back, sum(e.amount for e in entries if e.state == "done"))
        by_claim = company.renews or not rules.once
        if by_claim and (same := self._for_claim(asked, payment, entries)):
            went = "paid" if company.renews else "refunded"
            reasons.append(f"{show(same, currency)} was already {went} for {asked.claim}.")
        elif by_claim and any(
            e.state in ("waiting", "unclear") and _one_claim(e.claim, asked.claim) for e in entries
        ):
            reasons.append(f"Another {company.thing} for {asked.claim} is waiting for a person.")
        elif rules.once and before and company.renews:
            days = f"{rules.again_after_days:g} day{'s' * (rules.again_after_days != 1)}"
            reasons.append(f"This person already got {show(before, currency)} in the last {days}.")
        elif rules.once and before:
            reasons.append(f"{show(before, currency)} of this payment was already refunded.")
        elif rules.once and any(e.state in ("waiting", "unclear") for e in entries):
            to = "to" if company.renews else "of"
            reasons.append(f"Another {company.thing} {to} {company.whom} is waiting for a person.")
        elif self._maybe_the_same(asked, payment, amount, entries):
            reasons.append(
                f"A {company.thing} of the same amount was already sent for {company.whom}, and "
                "nothing shows that this is a different one."
            )
        if payment.crowded:
            reasons.append(f"There are too many {company.thing}s for {company.whom} to check all.")
        age = (self._now() - payment.made) / DAY
        if rules.ask_after_days and age > rules.ask_after_days:
            reasons.append(f"The payment is {age:,.0f} days old.")
        count, total = self.ledger.moved_since(self._now() - DAY, rules.currency)
        if count >= rules.refunds_a_day:
            reasons.append(f"{count:,} {company.thing}s went out in the last 24 hours.")
        elif currency == rules.currency and total + amount > rules.a_day:
            limit = rules.show(rules.a_day)
            reasons.append(f"With it, more than {limit} would go out in 24 hours.")
        return reasons

    def _for_claim(self, asked: Asked, payment: Payment, entries: Sequence[Entry]) -> int:
        """How much went out for the same claim, such as an invoice, whatever the amount."""
        if not asked.claim:
            return 0
        ours = sum(
            e.amount for e in entries if e.state in MOVED and _one_claim(e.claim, asked.claim)
        )
        theirs = (r for r in payment.refunds if _one_claim(self.company.claim_of(r), asked.claim))
        return max(ours, sum(int(r.get("amount") or 0) for r in theirs))

    def _maybe_the_same(
        self, asked: Asked, payment: Payment, amount: int, entries: Sequence[Entry]
    ) -> bool:
        """Whether this may have been refunded before, although it isn't a certain repeat. Such as
        by a person at the company, without a claim, or while the guard only watched."""
        known = [e for e in entries if e.state in MOVED]
        elsewhere = [r for r in payment.refunds if not any(self._is(r, e) for e in known)]
        claims = [e.claim for e in known if e.amount == amount] + [
            self.company.claim_of(r) for r in elsewhere if int(r.get("amount") or 0) == amount
        ]
        return any(
            not claim or not asked.claim or _one_claim(claim, asked.claim) for claim in claims
        )

    # Finding out what happened.

    def _settled(self, entries: Sequence[Entry]) -> list[Entry]:
        return [self._find_out(e) if e.open else e for e in entries]

    def _is(self, refund: Mapping[str, object], entry: Entry) -> bool:
        """Whether a refund on the company's list is this entry."""
        if self.company.stamp_of(refund) == entry.key:
            return True
        kept = (entry.answer or {}).get("body")
        return isinstance(kept, Mapping) and "id" in kept and kept["id"] == refund.get("id")

    def _corrected(
        self, entries: Sequence[Entry], listed: Sequence[Mapping[str, object]]
    ) -> list[Entry]:
        """What the company's list says by now counts more than what the guard remembers."""
        now = []
        for entry in entries:
            refund = next((r for r in listed if self._is(r, entry)), None)
            if refund is not None:
                if self.company.moved(refund) and entry.state != "done":
                    entry = self._end(entry, "done", Answer(200, refund))
                elif not self.company.moved(refund) and entry.state in MOVED:
                    entry = self._end(entry, "refused", Answer(200, refund))
            now.append(entry)
        return now

    def _find_out(self, entry: Entry, first: bool = False) -> Entry:
        """Send a refund until it is certain how it ended, always with the same key.

        ``first`` means that it was never sent before. Only then does a "no" from the company
        prove that no money moved: a later one may only mean that the first request worked.
        """
        create = self.company.create(entry.payment, entry.amount, entry.more, entry.key)
        create = self.company.on_account(create, entry.account)
        sure, answer = first, None
        for attempt in range(MOST_TRIES):
            if not sure or attempt:
                seen = self._seen(entry)
                if seen:
                    return self._end(entry, *seen)
            assert entry.sent is not None
            if self._now() - entry.sent > self.company.remembers:
                return self._give_up(
                    entry,
                    f"{self.company.name} never answered, and its list doesn't show this "
                    f"{self.company.thing}. "
                    "Look it up there before you decide.",
                )
            if attempt and not self._left():
                break
            answer = self._ask(create)
            answer = self.company.read_answer(answer) if answer else None
            outcome = self._judge(answer)
            if answer and (place := self.company.holds(answer)):
                return self._give_up(
                    entry,
                    f"{self.company.name} itself waits for a person to agree. Decide it there, "
                    f"under {place}. If you do, it sends the {self.company.thing} by itself.",
                    place,
                )
            if outcome == "done" or (outcome == "refused" and sure):
                assert answer
                return self._end(entry, outcome, answer)
            sure = sure and outcome == "later"
            pause = min(2.0**attempt, LONGEST_PAUSE)
            if attempt == MOST_TRIES - 1 or pause > self._left():
                break
            self._sleep(pause)
        if sure and answer:
            return self._end(entry, "refused", answer)  # The company was too busy all the time.
        if entry.state == "unknown":
            self.ledger.was_checked(entry)
            return entry
        did = f"got no clear answer from {self.company.name}, and is finding out"
        return self.ledger.move(entry, "unknown", did) or self._again(entry)

    def _judge(self, answer: Answer | None) -> Outcome:
        if answer is None or answer.status >= 500 or 300 <= answer.status < 400:
            return "unknown"
        if answer.status < 300:
            if not isinstance(answer.body, Mapping) or "id" not in answer.body:
                return "unknown"
            return "done" if self.company.moved(answer.body) else "refused"
        if answer.status == 409 or "idempotency" in str(answer.body).lower():
            # The first request with this key is still being worked on, or was another one.
            return "unknown"
        return "later" if answer.status == 429 else "refused"

    def _seen(self, entry: Entry) -> tuple[Outcome, Answer] | None:
        """Look for the refund in the company's list."""
        asked = Asked(entry.payment, entry.amount, {}, account=entry.account)
        for refund in self._refunds_of(asked) or ():
            if self._is(refund, entry):
                outcome: Outcome = "done" if self.company.moved(refund) else "refused"
                return outcome, Answer(200, refund)
        return None

    def _end(self, entry: Entry, outcome: Outcome, answer: Answer) -> Entry:
        kept = {"status": answer.status, "body": answer.body}
        if outcome == "done":
            did = f"saw that {self.company.name} has the {self.company.thing}"
            return self.ledger.move(entry, "done", did, answer=kept) or self._again(entry)
        did = f"saw that {self.company.name} turned the {self.company.thing} down"
        return self.ledger.move(entry, "refused", did, answer=kept) or self._again(entry)

    def _give_up(self, entry: Entry, why: str, place: str = "") -> Entry:
        """Leave it to a person. After a day the company forgets the key, and sending again could
        pay twice."""
        did = "left it to a person" if place else "could not find out what happened"
        moved = self.ledger.move(entry, "unclear", did, why=why, place=place)
        if moved:
            self._call_for_help(moved)
        return moved or self._again(entry)

    def check(self) -> int:
        """Look again at every refund whose outcome isn't known. Returns how many there were."""
        for entry in self.ledger.unclear(self._now() - LOOK_EVERY, self._now() - LOOK_FOR):
            self.ledger.was_checked(entry)
            with self._within(PATIENCE):
                if seen := self._seen(entry):
                    self._end(entry, *seen)
        entries = self.ledger.open(self._now() - CHECK_EVERY)
        for entry in entries:
            self.ledger.was_checked(entry)
            with self._within(PATIENCE), self._only(f"{entry.account} {entry.payment}") as free:
                current = self._again(entry)
                if free and current.open:
                    self._find_out(current)
        return len(entries)

    # What people can do.

    def agree(self, id: int, who: str) -> Entry:
        """Send a refund that was held."""
        entry = self._held(id, "waiting", "denied")
        with self._alone(entry):
            others = self._settled(
                self.ledger.of_payment(entry.company, entry.account, entry.payment)
            )
            if any(other.open for other in others):
                raise CannotDecide(
                    f"Another {self.company.thing} for {self.company.whom} isn't settled yet. Try "
                    "later."
                )
            listed = self._listed(entry)
            entry = self._corrected([entry], listed)[0]
            if entry.state == "done":
                return entry
            went_out = [refund for refund in listed if self.company.moved(refund)]
            new = [r for r in went_out if str(r.get("id")) not in entry.listed]
            if new:
                back = show(sum(int(str(r.get("amount") or 0)) for r in new), entry.currency)
                verb = "was paid to" if self.company.renews else "went back for"
                why = f"{back} {verb} {self.company.whom} after this was asked. Is it still right?"
                did = f"saw another {self.company.thing} for {self.company.whom}, and asks again"
                self.ledger.move(entry, "waiting", did, why=why, listed=_numbers(went_out))
                raise CannotDecide(f"Nothing was sent. {why} If so, agree once more.")
            moved = self.ledger.move(
                entry, "sending", f"agreed to the {self.company.thing}", who, decided=who
            )
            if moved is None:
                raise CannotDecide(DECIDED)
            return self._find_out(moved, first=True)

    def say_no(self, id: int, who: str) -> Entry:
        entry = self._held(id, "waiting")
        moved = self.ledger.move(
            entry, "denied", f"said no to the {self.company.thing}", who, decided=who
        )
        if moved is None:
            raise CannotDecide(DECIDED)
        return moved

    def explain(self, id: int, who: str, went_through: bool) -> Entry:
        """A person has looked up at the company what became of an unclear refund."""
        entry = self._held(id, "unclear")
        with self._alone(entry):
            if not went_through:
                # It may have come through since they looked. Then a second one must not go out.
                entry = self._corrected([entry], self._listed(entry))[0]
                if entry.state == "done":
                    raise CannotDecide(
                        f"{self.company.name} shows this {self.company.thing} by now. It is done."
                    )
            thing = self.company.thing
            did = f"looked it up: {f'the {thing} went through' if went_through else f'no {thing}'}"
            state: Literal["done", "refused"] = "done" if went_through else "refused"
            moved = self.ledger.move(entry, state, did, who, decided=who)
            if moved is None:
                raise CannotDecide(DECIDED)
            return moved

    @contextmanager
    def _alone(self, entry: Entry) -> Iterator[None]:
        """While a person decides about a payment, nobody else works on it."""
        with self._within(PATIENCE), self._only(f"{entry.account} {entry.payment}") as free:
            if not free:
                raise CannotDecide("This one is being worked on. Try again in a moment.")
            yield

    def _listed(self, entry: Entry) -> list[Mapping[str, object]]:
        listed = self._refunds_of(Asked(entry.payment, entry.amount, {}, account=entry.account))
        if listed is None:
            raise CannotDecide(
                f"{self.company.name} can't be reached right now, so nothing was changed. Try "
                "again later."
            )
        return listed

    def _held(self, id: int, *states: str) -> Entry:
        entry = self.ledger.entry(id)
        if entry is None or entry.company != self.rules.company:
            raise CannotDecide(f"There is no such {self.company.thing}.")
        if entry.state not in states:
            raise CannotDecide(f"This {self.company.thing} isn't waiting for a person any more.")
        return entry

    def _call_for_help(self, entry: Entry) -> None:
        amount = show(entry.amount, entry.currency)
        ask = f"{'Can' if entry.state == 'waiting' else 'Did'} this {self.company.thing} go out?"
        self._tell(f"{ask} {amount} for {entry.payment}, asked by {entry.agent}. {entry.why}")

    # Watching without stopping anything.

    def _watch(self, agent: str, raw: Call, headers: Mapping[str, str]) -> Answer:
        """Pass the request on as it is, and note what the guard would have done."""
        own = (
            self.company.key_header,
            self.company.account_header,
            *self.company.passed_on,
        )
        passed = {h: headers[h.lower()] for h in own if h.lower() in headers}
        raw = replace(raw, kind=headers.get("content-type", ""), headers=passed)
        try:
            asked = self._asked(raw.path, raw.query, raw.body, headers)
        except BadRequest as problem:
            thing = self.company.thing
            self.ledger.note(None, agent, f"asked for a {thing} that the guard refuses: {problem}")
            return self._ask(raw) or self._lost()
        payment = self._find(asked)
        if isinstance(payment, Answer):
            return self._ask(raw) or self._lost()
        entries = self._entries(asked, payment)
        payment = self._with(payment, self._refunds_of(asked, payment) or (), asked)
        amount = payment.left if asked.amount is None else asked.amount
        if _repeated(entries, asked, payment, certain=False):
            why = f"The same {self.company.thing} was sent before."
        else:
            why = " ".join(self._why_ask(asked, payment, amount, entries))
        entry = self.ledger.add(
            self.rules.company, asked.account, payment.id, amount, payment.currency,
            asked.amount is None, asked.claim, asked.more, "sending", why, agent, watched=True,
        )  # fmt: skip
        answer = self._ask(raw)
        read = self.company.read_answer(answer) if answer else None
        outcome = self._judge(read)
        if outcome == "unknown" or read is None:
            self.ledger.move(entry, "unknown", "saw no clear answer. It only watches")
        else:
            self._end(entry, "done" if outcome == "done" else "refused", read)
        return answer or self._lost()

    # Asking the company.

    @contextmanager
    def _within(self, seconds: float) -> Iterator[None]:
        """Everything that this thread does inside shares this much time."""
        self._time.until = self._now() + seconds
        try:
            yield
        finally:
            del self._time.until

    def _left(self) -> float:
        return max(0.0, float(self._time.until) - self._now())

    def _ask(self, call: Call) -> Answer | None:
        # With less than a second, the company couldn't answer at all.
        return self._send(replace(call, within=max(1.0, self._left())))

    def _find(self, asked: Asked) -> Payment | Answer:
        call = self.company.on_account(self.company.find(asked.payment), asked.account)
        answer = self._ask(call)
        if answer is None or answer.status == 429 or answer.status >= 500:
            return self._unreachable()
        if answer.status >= 300:
            return answer  # Such as: there is no such payment.
        try:
            return self.company.read_payment(answer.body)
        except BadRequest as problem:
            return self._say(str(problem), "bad_request", 400)
        except (KeyError, TypeError, ValueError, AttributeError):
            return self._unreachable()

    def _refunds_of(
        self, asked: Asked, payment: Payment | None = None
    ) -> list[Mapping[str, object]] | None:
        """All refunds of a payment that the company knows, or None if it doesn't answer."""
        since = self._now() - RENEWED
        call = self.company.refunds_of(payment.id if payment else asked.payment, since)
        answer = self._ask(self.company.on_account(call, asked.account))
        if answer is None or answer.status >= 300:
            return None
        try:
            return self.company.items(answer.body)
        except (KeyError, TypeError):
            return None

    # Answers.

    def _about(self, entry: Entry, did: str, asked: Asked | None = None) -> Answer:
        """What the agent gets to hear about a refund."""
        if entry.state in ("done", "refused") and entry.answer:
            status, kept = entry.answer["status"], entry.answer["body"]
            if asked is None or not asked.wanted or (status >= 300 and "userErrors" not in kept):
                return Answer(200 if asked and asked.wanted else status, kept, {MARK: did})
            show = self.company.show(kept, asked) if entry.state == "done" else None
            shown = self._ask(show) if show else None
            return Answer(200, self.company.reply(kept, shown, asked), {MARK: did})
        if entry.state == "done":
            return self._say(
                f"This {self.company.thing} was already made. Nothing was sent.",
                "already_done",
                409,
            )
        if entry.state == "waiting":
            return self._say(
                f"A person has to agree to this {self.company.thing} first. {entry.why} Nothing "
                "was sent yet. Don't try another way. Say that somebody is looking at it, and that "
                f"it is number {entry.id}.",
                "waiting_for_a_person",
                403,
            )
        if entry.state == "denied":
            return self._say(
                f"A person said no to this {self.company.thing}. Nothing was sent. Don't try "
                "another way.",
                "denied",
                403,
            )
        return self._still_finding_out()

    def _still_finding_out(self) -> Answer:
        return self._say(
            f"{self.company.name} hasn't given a clear answer about {self.company.whom} yet. The "
            "guard is finding out what happened. Don't try another way. Asking again later is "
            "safe: it can't pay twice.",
            "finding_out",
            503,
        )

    def _unreachable(self) -> Answer:
        return self._say(
            f"{self.company.name} can't be reached right now. This request changed nothing. Try "
            "again later.",
            "unreachable",
            503,
        )

    def broken(self) -> Answer:
        """The guard's own records can't be read or written. Then it sends nothing new."""
        return self._say(
            "The guard can't use its own records right now, so it holds everything. Don't try "
            "another way. Asking again later is safe: it can't pay twice.",
            "no_records",
            503,
        )

    def _lost(self) -> Answer:
        """For watching, where nobody finds out for the agent what happened."""
        answer = self._say(
            f"{self.company.name} gave no answer. The {self.company.thing} may have gone out. Look "
            "it up before you ask again.",
            "no_answer",
            504,
        )
        # Stripe's library sends it again with the same key, which is safe.
        kept = {k: v for k, v in answer.headers.items() if k != "Stripe-Should-Retry"}
        return replace(answer, headers=kept)

    def _say(self, text: str, code: str, status: int) -> Answer:
        answer = self.company.refusal(text, f"guard_{code}", status)
        return replace(answer, headers={**answer.headers, MARK: code})

    # Helpers.

    def _entries(self, asked: Asked, payment: Payment) -> list[Entry]:
        found = self.ledger.of_payment(self.rules.company, asked.account, payment.id)
        held = (*OPEN, "waiting", "unclear")
        return [
            e for e in found if e.state in held or self._counts(e.sent or e.asked, e.claim, asked)
        ]

    def _counts(self, at: float, claim: str, asked: Asked) -> bool:
        """Whether this could be a repeat of one from then. Next week's pay is no repeat of this
        week's, but a second payout for the same invoice always looks wrong."""
        if not self.company.renews or _one_claim(claim, asked.claim):
            return True
        return at > self._now() - self.rules.again_after_days * DAY

    def _with(
        self, payment: Payment, listed: Sequence[Mapping[str, object]], asked: Asked
    ) -> Payment:
        """The payment, with what the company's list says about it."""
        moved = [refund for refund in listed if self.company.moved(refund)]
        close = (
            refund
            for refund in moved
            if self._counts(
                float(str(refund.get("created_at") or 0)), self.company.claim_of(refund), asked
            )
        )
        crowded = len(listed) >= self.company.most
        return replace(payment, refunds=tuple(close), known=tuple(_numbers(moved)), crowded=crowded)

    def _again(self, entry: Entry) -> Entry:
        return self.ledger.entry(entry.id) or entry

    @contextmanager
    def _only(self, payment: str) -> Iterator[bool]:
        """Let one thread at a time work on a payment. Gives False if that takes too long."""
        with self._locks_lock:
            lock = self._locks.setdefault(payment, threading.Lock())
            self._users[payment] += 1
        free = lock.acquire(timeout=self._left())
        try:
            yield free
        finally:
            if free:
                lock.release()
            with self._locks_lock:
                self._users[payment] -= 1
                if not self._users[payment]:
                    del self._users[payment], self._locks[payment]


DECIDED = "Somebody else has just decided this."


class CannotDecide(Exception):
    """A person's decision that isn't possible any more, in words to show them."""


def _numbers(refunds: Iterable[Mapping[str, object]]) -> list[str]:
    return [str(refund.get("id")) for refund in refunds]


def _one_claim(one: str, other: str) -> bool:
    """Whether a person would read both as the same claim. Then only a person can say no."""
    return bool(one) and one.casefold() == other.casefold()


def _same(entry: Entry, asked: Asked, payment: Payment) -> bool:
    if asked.claim and entry.claim != asked.claim:
        return False  # If the first one had no claim, a person has to tell them apart.
    if asked.amount is None:
        return entry.everything or entry.amount == payment.paid
    return entry.amount == asked.amount


def _repeated(
    entries: Sequence[Entry], asked: Asked, payment: Payment, certain: bool = True
) -> Entry | None:
    """The refund that is being asked for again. One that the company refused can be tried again.

    ``certain`` leaves out those that were only watched and never got an answer.
    """
    asked_before = [
        e
        for e in entries
        if e.state in (*MOVED, "waiting", "denied")
        and (e.open or not certain or not e.watched or e.state == "done")
    ]
    same = [e for e in asked_before if _same(e, asked, payment)]
    # One that went out tells more than one that a person has to look at.
    return max(
        same, key=lambda e: (e.claim == asked.claim, e.state in MOVED, e.number), default=None
    )
