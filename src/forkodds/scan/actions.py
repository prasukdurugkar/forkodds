"""Which calls change something in the world, and what keeps them from doing it twice.

A call is only named here if a second one does harm. Asking a model something, or cancelling an
order that is cancelled already, may be repeated.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Literal

from forkodds.scan.code import (
    KEY_NAME,
    KEYED,
    Again,
    Call,
    File,
    Function,
    Given,
    Part,
    without_texts,
)

Key = Literal["none", "fixed", "random", "given", "elsewhere"]
"""- fixed: made in the code, and the same for each try, as far as the scan can tell.
- random: a new one each time this function runs.
- given: exactly what whoever calls the function gave, which may be the AI.
- elsewhere: a part of the inputs comes from code that we can't see, and may hold a key.
"""


@dataclass(frozen=True)
class Action:
    what: str
    """Such as "a refund"."""
    harm: str
    """What a second one means."""
    serious: bool
    """It costs money or somebody's time. A second e-mail is only a nuisance."""
    company: str = ""
    known: bool = False
    """The call is known. Otherwise its name and address say what it does."""
    guessed: bool = False
    """Only the name of a method says it, and the library behind it may do more than we see."""


STRIPE = {
    "refund": Action("a Stripe refund", "the customer is refunded twice", True, "stripe", True),
    "charge": Action("a Stripe charge", "the customer pays twice", True, "stripe", True),
    "paymentintent": Action("a Stripe payment", "the customer pays twice", True, "stripe", True),
    "transfer": Action("a Stripe transfer", "the money goes out twice", True, "stripe", True),
    "payout": Action("a Stripe payout", "the money goes out twice", True, "stripe", True),
    "subscription": Action(
        "a Stripe subscription", "the customer pays for two", True, "stripe", True
    ),
}
STRIPE_CALL = re.compile(
    r"(?:^|\.)(refund|charge|payment_?intent|transfer|payout|subscription)s?\.create(?:_async)?$",
    re.IGNORECASE,
)
RAZORPAY_REFUND = Action(
    "a Razorpay refund", "the customer is refunded twice", True, "razorpay", True
)
EMAIL = Action("an e-mail", "the person gets it twice", False, "", True)
MESSAGE = Action("a message", "the person gets it twice", False, "", True)
EVENT = Action("a calendar event", "it is in the calendar twice", False, "", True)
CALL = Action("a phone call", "the person is called twice", False, "", True)
SOMETHING = Action("a POST", "it happens twice", False, guessed=True)
"""It may change something. The code doesn't say what."""
SENDS = (
    (re.compile(r"(?:^|\.)(?:sendmail|sendMail|send_raw_email|sendRawEmail)$"), EMAIL),
    (re.compile(r"(?:resend|sendgrid|sgmail|smtp|ses_?(?:client|v2)?|mailer)\.(?:\w+\.)*send(?:_?email|"
                r"_message)?$", re.IGNORECASE), EMAIL),
    (re.compile(r"\bmessages\.send$"), EMAIL),
    (re.compile(r"\bchat_?\.?postMessage$"), MESSAGE),
    (re.compile(r"\bevents\.insert$"), EVENT),
    (re.compile(r"\bcalls\.create$"), CALL),
)  # fmt: skip
POSTS = re.compile(
    r"(?:^|\.)(?:post|fetch|axios|ky|got|_?(?:(?:make|api|send|http|do)_?)?request|_post)$",
    re.IGNORECASE,
)

WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
NAMED = (
    ({"refund", "refunds"}, Action("a refund", "the customer is refunded twice", True)),
    ({"payout", "payouts"}, Action("a payout", "the money goes out twice", True)),
    ({"withdraw", "withdrawal", "withdrawals"},
     Action("a withdrawal", "the money goes out twice", True)),
    ({"transfer", "transfers"}, Action("a transfer", "the money goes out twice", True)),
    ({"charge", "charges"}, Action("a charge", "the customer pays twice", True)),
    ({"payment", "payments", "pay"}, Action("a payment", "the money goes out twice", True)),
    ({"order", "orders", "purchase"}, Action("an order", "there are two orders", True)),
    ({"booking", "bookings", "reservation", "reservations", "appointment", "appointments"},
     Action("a booking", "there are two bookings", True)),
    ({"email", "emails", "sms", "mail"}, Action("a message", "the person gets it twice", False)),
    ({"message", "messages"}, Action("a message", "the person gets it twice", False)),
    ({"ticket", "tickets", "issue", "issues"}, Action("a ticket", "there are two tickets", False)),
    ({"incident", "incidents"}, Action("an incident", "there are two incidents", False)),
)  # fmt: skip
"""What a POST does, by the words in its address or in the name of the function. The first one
that fits counts."""
HARMLESS = {
    "get", "list", "search", "find", "fetch", "lookup", "query", "check", "verify", "validate",
    "calculate", "estimate", "quote", "preview", "read", "show", "retrieve", "load", "count",
    "cancel", "delete", "remove", "void", "capture", "update", "edit", "modify", "status",
    "token", "oauth", "auth", "login", "authenticate", "refresh", "session", "chat", "llm",
    "completion", "completions",
    "embed", "embedding", "embeddings", "generate", "graphql", "rpc", "classify", "summarize",
    "ask", "stream", "test", "webhook", "history", "analyze", "extract", "transcribe", "confirm",
    "record", "log", "logging", "progress", "print", "qr", "simulate", "form", "intent", "link",
    "links", "method", "methods", "model", "models",
    "ai", "openai", "anthropic", "claude", "gemini", "prompt", "agent", "agents", "sort", "sorted",
}  # fmt: skip
"""Words that say that a second call does no harm, or that it is about something else."""
ELSEWHERE = {"stream", "ws", "websocket", "sse", "auth", "oauth", "login", "print"}
"""The start of an address where a "ticket" or an "order" is something else."""
OPEN_ORDER = Action("an order", "there are two open orders", False)
"""Nobody pays before somebody goes through the checkout."""
CHECKOUT = re.compile(r"razorpay|paypal|cashfree|checkout", re.IGNORECASE)
SAID = {"email", "sms", "mail", "message", "messages", "text", "whatsapp", "notification", "reply",
        "media", "template", "invoice", "order", "ticket"}  # fmt: skip
"""What a client can send to a person."""
SENDING = {"send", "create", "make", "place", "submit", "issue", "pay", "refund", "charge", "book",
           "transfer", "withdraw", "reserve", "schedule", "post", "add", "new", "process", "order",
           "purchase", "buy", "payout", "execute", "initiate", "start"}  # fmt: skip

PASSED_ON = re.compile(
    rf"""[(,]\s*(?:\w+\.)*(?:\w*(?:{KEY_NAME})|(?:\w*[a-z_])?(?:request|batch|dedupe?)_?id)\s*(?=[,)])""",
    re.IGNORECASE,
)
"""An input without a name, such as post(address, body, requestId)."""
SETTINGS = re.compile(r"[,(]\s*(?:\.\.\.|\*\*)?(\w*(?:opts?|options|config))\s*,?\s*\)\s*$", re.I)
"""The last input holds settings that come from somewhere else, and one of them may be a key."""
KEY = re.compile(
    rf"""(?:{KEY_NAME})[\w-]*["'`\]]*\s*(?:=(?!=)|:(?!:))\s*(?P<value>[^,;\n]+)""", re.IGNORECASE
)
RECEIPT = re.compile(r"""\breceipt["']?\s*[:=]\s*(?P<value>[^,;\n}]+)""")
RANDOM = re.compile(
    r"uuid[1467]\b|uuidv[1467]\b|uuid\(\)|uuid\.v[1467]\b|randomUUID|nanoid\(|token_hex|"
    r"token_urlsafe|\brandom\w*[.(]|urandom|\btime\.time|\btime\(\)|Date\.now|"
    r"new Date(?:\(\)|\b(?!\())|"
    r"\.now\(|utcnow|\b(?:ulid|cuid2?|createId)\(|\bulid\.new|monotonic|perf_counter",
    re.IGNORECASE,
)
TODAY = re.compile(
    r"\b[\w.]*\.(?:now|utcnow|today)\([^()]*\)\.(?:date\(\)|strftime\((?![^)]*%[HMSfcXs])[^)]*\))"
)
"""The same for a whole day."""
FALLBACK = re.compile(r"\bor\b|\|\||\?(?!\.)|\bif\b")
NOTHING = re.compile(r"^(?:None|null|undefined|\"\"|''|``|)$")
OWN_LIST = re.compile(
    r"already|duplicate|dedup|first_?time|get_or_create|\bprocessed\b|\bseen\b|setnx|nx=True",
    re.IGNORECASE,
)
"""Words of code that keeps its own list of what was done."""
OWN_TABLE = re.compile(r"on conflict|insert or ignore", re.IGNORECASE)


def in_order(text: str) -> list[str]:
    return [word.lower() for word in WORDS.findall(text)]


def words(text: str) -> set[str]:
    return set(in_order(text))


def read_action(call: Call, function: Function, file: File) -> Action | None:
    company = _company(call, file)
    if company in ("razorpay", "razorpay?") and RAZORPAY_CALL.search(call.name):
        return _razorpay(call, function, file)
    if company in ("stripe", "stripe?") and (match := STRIPE_CALL.search(call.name)):
        action = _stripe(match[1].lower().replace("_", ""), call, function, file)
        return replace(action, guessed=True) if action and company == "stripe?" else action
    if "notifications/" in call.source:
        return None  # MCP's way to tell a program how far a tool is. No person gets it.
    if call.last == "create" and re.search(r"\bmessages\.create$", call.name):
        to = {"to", "from_", "from", "body"} & call.named.keys()
        return MESSAGE if len(to) > 1 else None  # Twilio's, and not a model's.
    for pattern, action in SENDS:
        if pattern.search(call.name):
            return action
    found = _posted(call, function) or _stored(call, function) or _named(call)
    if found and found.what == "an order" and found.company != "database":
        near = f"{file.path} {function.name} {call.name} {_address(call, function)}"
        if CHECKOUT.search(near):
            return replace(OPEN_ORDER, guessed=found.guessed)
    return found


RAZORPAY_CALL = re.compile(r"\bpayments?\.refund$|\brefunds?\.create$")
SOME_CLIENT = {"client", "_client", "api", "sc", "gateway"}


def _company(call: Call, file: File) -> str:
    """Whose library this is. With a question mark if only the names say so."""
    steps = [step for step in call.name.split(".") if step not in ("self", "this")]
    if len(steps) < 2:
        return ""
    before = steps[:-2]
    for step in before or steps[:1]:
        if owner := file.owners.get(step):
            return owner
        if before and "stripe" in step.lower():
            return "stripe"
        if before and re.search("razorpay|rzp", step, re.IGNORECASE):
            return "razorpay"
    if not before:
        return ""
    if "razorpay" in file.uses and RAZORPAY_CALL.search(call.name):
        return "razorpay" if steps[-1] == "refund" or before[-1] in SOME_CLIENT else "razorpay?"
    if "stripe" in file.uses and (before[-1] == "v1" or before[-1] in SOME_CLIENT):
        return "stripe" if before[-1] == "v1" else "stripe?"
    return ""


def _stripe(kind: str, call: Call, function: Function, file: File) -> Action | None:
    inputs = resolved(call, function, file)
    unseen = [part for part in inputs.parts if part.place in ("", "0", "*", "params")]
    values = {name.removeprefix("params."): value for name, value in inputs.values.items()}
    if kind == "paymentintent":
        confirmed = values.get("confirm", "")
        if NOTHING.match(confirmed) or confirmed in ("False", "false"):
            return None  # Nobody pays before it is confirmed.
        return replace(STRIPE[kind], guessed=confirmed not in ("True", "true"))
    if kind == "refund" and NOTHING.match(values.get("amount", "")):
        # Without an amount it is the whole payment, and Stripe refuses a second one.
        return replace(STRIPE[kind], guessed=True) if unseen else None
    return STRIPE[kind]


def _razorpay(call: Call, function: Function, file: File) -> Action | None:
    inputs = resolved(call, function, file)
    data = "0" if call.last == "create" else "1"
    unseen = [part for part in inputs.parts if part.place in ("", data, "*", "data")]
    amount = inputs.values.get("amount", inputs.values.get("data.amount", ""))
    if NOTHING.match(amount) and not unseen:
        return None  # The whole payment. Razorpay refuses a second one.
    return RAZORPAY_REFUND


INSERTS = re.compile(r"\binsert\s+into\s+[\"`\[]?(?:\w+\.)?(\w+)", re.IGNORECASE)
TABLE = re.compile(r"""\b(?:table|from_?|collection)\(\s*["'`](\w+)["'`]""")
MODEL = re.compile(r"\b(?:prisma|db|tx)\.(\w+)\.create$")
OWN_ID = re.compile(r"""insert\s+into\s+[\w."`]+\s*\(\s*["`]?id\b|[{,]\s*["']?id["']?\s*:""", re.I)
STORED = (
    ({"order", "orders"}, Action("an order", "there are two orders", True)),
    ({"booking", "bookings", "reservation", "reservations", "appointment", "appointments"},
     Action("a booking", "there are two bookings", True)),
)  # fmt: skip


def _stored(call: Call, function: Function) -> Action | None:
    """An order or a booking that goes into the team's own database."""
    if call.last in ("execute", "query", "run", "prepare", "fetchrow", "fetchone", "$executeRaw"):
        found = INSERTS.search(call.source)
    elif call.last in ("insert", "insert_one", "insertOne"):
        found = TABLE.search(call.source)
    else:
        found = MODEL.search(call.name)
    if found is None:
        return None
    if OWN_ID.search(call.source) and not RANDOM.search(function.source):
        return None  # It has its own id already, so the table refuses a second one.
    last = [word.lower() for word in WORDS.findall(found[1])][-1:]
    action = next((action for known, action in STORED if known & set(last)), None)
    return replace(action, company="database", guessed=True) if action else None


def _named(call: Call) -> Action | None:
    """A method of some client, such as jira.create_issue(...)."""
    verb = re.match(r"(?:create|send|place|issue|add)(?=[_A-Z])", call.last)
    if "." not in call.name or verb is None:
        return None
    named = in_order(call.last[verb.end() :])
    said = set(named)
    if len(said) > 2 or said & HARMLESS:
        return None
    if verb[0] == "send" and not said & (SAID | MONEY):
        return None  # Such as a signed transaction, which counts once however often it is sent.
    action = _by_words([verb[0], *named])
    return replace(action, guessed=True) if action else None


MONEY = {"refund", "payout", "payment", "transfer", "money", "funds", "charge", "withdrawal"}


FILLERS = {"create", "new", "make", "place", "submit", "add", "process", "execute", "initiate",
           "start", "send", "post", "json", "request", "item", "items", "async", "now", "tool",
           "handler", "node", "api", "impl", "internal", "issue"}  # fmt: skip
NOT_MONEY = {"offer", "offers", "bid", "listing", "application", "consent", "proposal"}
"""What can be withdrawn without moving money."""
ABOUT = {"for", "by", "with", "to", "from", "in", "on", "via", "using", "and", "if", "or"}
"""What follows one of these only says more about it."""


def _by_words(said: list[str]) -> Action | None:
    """What a name does. The last word says what it is: a payment policy isn't a payment."""
    if "send" in said and len(said) > 1 and not MONEY & set(said):
        return MESSAGE  # Sending the details of an order isn't an order.
    end = next((n for n, word in enumerate(said) if n and word in ABOUT), len(said))
    main = said[:end]
    while len(main) > 1 and main[-1] in FILLERS:
        main.pop()
    acts = main[:1] and main[0] in ("refund", "pay", "charge")  # Such as pay_invoice.
    if not acts and not any(main[-1:] and main[-1] in known for known, _ in NAMED):
        return None
    return next((action for known, action in NAMED if known & set(main)), None)


def _posted(call: Call, function: Function) -> Action | None:
    if not POSTS.search(call.name):
        return None
    if call.last.lower() not in ("post", "_post"):
        how = call.named.get("method", call.first)
        if how.strip("\"'`").upper() != "POST":
            return None
    if re.match(r"""["'`]/""", call.first) and re.search(r"=>|function\b", call.source):
        return None  # A route of a web server.
    if re.match(r"(?:app|router)\.post$", call.name):
        return None
    address = _address(call, function)
    if re.search(r"https?://[^/\s]*(?:anthropic|openai|googleapis|openrouter|azure)", address):
        return None  # A model answers there.
    name = words(f"{function.name} {function.tool} {call.case}")
    if name & HARMLESS:
        return None
    path = re.sub(r"https?://[^/\s]*|\?.*|\$?\{[^}]*\}", "", address)
    steps = [step for step in path.split("/") if step and not re.fullmatch(r"v\d+|:\w+", step)]
    if steps:
        said = in_order(steps[-1])
        if words(" ".join(steps[:-1])) & ELSEWHERE:
            return None
        last = set(said)
        if last <= SENDING and len(steps) > 1 and not any(last & known for known, _ in NAMED):
            said = in_order(steps[-2]) + said  # Such as mail/send.
        if HARMLESS & set(said):
            return None
        if "withdraw" in said and NOT_MONEY & words(path):
            return SOMETHING
        return _by_words(said) or SOMETHING
    if name & SENDING:
        for text in (function.name, function.tool, call.case):
            if action := _by_words(in_order(text)):
                return action
    return SOMETHING


def _address(call: Call, function: Function) -> str:
    """Where it goes, as far as the function says. Inputs in it stay in braces."""
    given = call.named.get("url") or call.named.get("uri") or call.first
    if call.last.lower().endswith("request") and given.strip("\"'`").isalpha():
        parts = re.search(r"""^[^(]*\(\s*["'`]\w+["'`],\s*([^,]+)""", call.source)
        given = parts[1] if parts else ""
    for name, _, value in reversed(function.made):
        if name == given:
            given = value
            break
    return "".join(re.findall(r"""["'`]([^"'`]*)["'`]""", given))


HOLDERS = ("options", "headers", "params", "data", "extra_headers")
"""Inputs with other inputs in them."""


def resolved(call: Call, function: Function, file: File) -> Given:
    """All inputs of the call, also those that were put into a name before."""
    found = Given(dict(call.given.values))
    waiting = [(part, 0) for part in call.given.parts]
    for name in HOLDERS:
        if name in found.values and not any(n.startswith(f"{name}.") for n in found.values):
            waiting.append((Part(name, found.values[name]), 0))
    while waiting:
        part, depth = waiting.pop()
        name = re.sub(r"^(?:self|this)\.", "", part.code)
        known = None
        if depth < 4 and part.code not in function.inputs:
            known = function.objects.get(name) or file.outer.objects.get(name)
        if known:
            inside = Given()
            inside.add(known, part.place)
            for key, value in inside.values.items():
                found.values.setdefault(key, value)
            waiting += [(more, depth + 1) for more in inside.parts]
        elif re.search(r"[A-Za-z_$]", without_texts(part.code)) and not NOTHING.match(part.code):
            found.parts.append(part)
    return found


Find = Callable[[str], Function | None]


@dataclass(frozen=True)
class Scope:
    """Where a value is used."""

    function: Function
    file: File
    find: Find = field(default=lambda name: None)
    """The function in the project that a name means."""
    since: int = 0
    """What was made before this line is the same for each try after it."""
    counters: frozenset[str] = frozenset()


def read_key(call: Call, scope: Scope, company: str = "", again: Again | None = None) -> Key:
    """What key the call has. If it is tried again, the key has to be the same each time."""
    if again:
        scope = replace(scope, since=again.line, counters=again.counters)
    if company == "stripe":
        return _own_key(call, scope, STRIPE_KEY, ("0", "params"))
    if company == "razorpay":
        first = () if call.last == "create" else ("0",)
        return _own_key(call, scope, RAZORPAY_KEY, first)
    return _some_key(call, scope)


STRIPE_KEY = re.compile(r"(?:^|\.)idempotency_?key$", re.IGNORECASE)
RAZORPAY_KEY = re.compile(r"(?:^|\.)(?:x-refund-idempotency|receipt)$", re.IGNORECASE)
ONLY_NOTES = re.compile(r"^(?:params\.|data\.)?(?:metadata|notes)\.")
MONEY_NAME = re.compile(r"amount|paise|cents|total|price|sum$", re.IGNORECASE)


def _own_key(call: Call, scope: Scope, name: re.Pattern[str], without: tuple[str, ...]) -> Key:
    """The key in the one place where the company looks for it."""
    inputs = resolved(call, scope.function, scope.file)
    values = [
        value
        for place, value in inputs.values.items()
        if name.search(place) and not ONLY_NOTES.match(place) and not NOTHING.match(value)
    ]
    if values:
        return _best([_kind(value, scope) for value in values])
    for part in inputs.parts:
        if part.place in without or MONEY_NAME.search(part.code):
            continue
        return _from_helper(part.code, scope)
    return "none"


def _best(kinds: list[Key]) -> Key:
    return next((kind for kind in kinds if kind not in ("random", "none")), kinds[0])


def _from_helper(code: str, scope: Scope) -> Key:
    """Inputs that come from a function, such as **with_key(ticket)."""
    match = re.match(r"(?:await\s+)?([\w.$]+)\(", code)
    helper = scope.find(match[1].rsplit(".", 1)[-1]) if match else None
    if helper and (found := KEY.search(helper.source)):
        if _kind(found["value"], replace(scope, function=helper)) == "random":
            return "random"
        return "fixed"
    return "elsewhere"


def _some_key(call: Call, scope: Scope) -> Key:
    """Anything that looks like a key, for services that we don't know."""
    function = scope.function
    inputs = resolved(call, function, scope.file)
    named = {
        place: value
        for place, value in inputs.values.items()
        if KEYED.search(place.rsplit(".", 1)[-1])
    }
    if named:
        values = [value for value in named.values() if not NOTHING.match(value)]
        return _best([_kind(value, scope) for value in values]) if values else "none"
    match = KEY.search(call.source) or RECEIPT.search(call.source)
    if match is None:
        if KEYED.search(call.source) or PASSED_ON.search(call.source):
            return "given"
        passes = set(re.findall(r"[A-Za-z_]\w*", " ".join((call.source, *call.named.values()))))
        for found in KEY.finditer(function.source):
            before = function.source[: found.start()].rsplit("\n", 1)[-1]
            holder = set(re.findall(r"[A-Za-z_]\w*", before + found[0]))
            if holder & passes - {"self", "this", "const", "let"}:
                match = found
                break
        else:
            settings = SETTINGS.search(call.source)
            if settings and any(part.code == settings[1] for part in inputs.parts):
                return "elsewhere"
            return "none"
    return _kind(match["value"], scope)


NAMES = re.compile(r"(?<![\w$.])(?:(?:self|this)\.)?([A-Za-z_$][\w$]*)(\s*\()?")


def _kind(value: str, scope: Scope, depth: int = 0) -> Key:
    code = TODAY.sub("", without_texts(value))  # Of a text, only what is filled into it matters.
    if RANDOM.search(code):
        return "given" if FALLBACK.search(code) else "random"
    function = scope.function
    names = {match[1]: bool(match[2]) for match in NAMES.finditer(code)}
    if names.keys() & scope.counters:
        return "random"
    if value.strip("{}() ") in function.inputs:
        return "given"
    for name, called in names.items() if depth < 3 else ():
        if name in function.inputs:
            continue
        made = [
            (line, code)
            for known, line, code in function.made
            if known == name and not NOTHING.match(code)
        ]
        kinds = [_kind(code, scope, depth + 1) for _, code in made]
        whole = [
            _kind(c, scope, depth + 1) for _, c in made if re.search(rf"\b{re.escape(name)}\b", c)
        ]
        if kinds and (all(kind == "random" for kind in kinds) or "random" in whole):
            # A new one, unless it is only made when none was stored.
            early = scope.since and all(line < scope.since for line, _ in made)
            return "fixed" if early else "random"
        helper = scope.find(name) if called and not made else None
        if helper and helper is not function and helper.returns:
            inside = replace(scope, function=helper, since=0, counters=frozenset())
            if all(_kind(made, inside, depth + 1) == "random" for made in helper.returns):
                chosen = FALLBACK.search(code) and names.keys() & set(function.inputs)
                return "given" if chosen else "random"  # Such as request_id or new_id().
    return "fixed"


def uses_it_up(function: Function) -> bool:
    """Stops when a basket is empty, and empties it after the order."""
    source = function.source
    for match in NEEDS_IT.finditer(source):
        name = re.escape(match[1] or match[2])
        emptied = rf"(?<![\w.]){name}(?:\s*=\s*(?:\[\]|\{{\}}|None\b|null\b)|\.clear\(\))"
        if re.search(emptied, source[match.end() :]):
            return True
    return False


NEEDS_IT = re.compile(
    r"\bif\s+not\s+([\w.]+)\s*:\s*(?:return|raise)\b|"
    r"\bif\s*\(\s*!\s*([\w.]+?)(?:\??\.length)?\s*\)\s*\{?\s*(?:return|throw)\b"
)


def keeps_a_list(function: Function) -> bool:
    return bool(
        OWN_LIST.search(without_texts(function.source)) or OWN_TABLE.search(function.source)
    )
