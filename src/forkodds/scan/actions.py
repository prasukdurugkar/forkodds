"""Which calls change something in the world, and what keeps them from doing it twice.

A call is only named here if a second one does harm. Asking a model something, or cancelling an
order that is cancelled already, may be repeated.
"""

import re
from dataclasses import dataclass, replace
from typing import Literal

from forkodds.scan.code import Call, File, Function

Key = Literal["none", "fixed", "random", "given"]
"""- fixed: made in the code, and the same for each try, as far as the scan can tell.
- random: a new one each time this function runs.
- given: exactly what whoever calls the function gave, which may be the AI.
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
    "record", "log", "print", "qr", "simulate", "form", "intent", "link", "links",
    "method", "methods", "model", "models",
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

KEY_NAME = (
    r"paypal-request-id|idempoten\w*|client_?token|client_?request_?id|client_?msg_?id|"
    r"\brequest_?id|"
    r"request_?token|sender_?batch_?id|external_?id|"
    r"(?:client|merchant)_?(?:order|trade)_?(?:id|no)|confirmation_?id"
)
KEYED = re.compile(KEY_NAME, re.IGNORECASE)
PASSED_ON = re.compile(
    rf"""[(,]\s*(?:\w+\.)*(?:\w*(?:{KEY_NAME})|(?:\w*[a-z_])?(?:request|batch|dedupe?)_?id)\s*(?=[,)])""",
    re.IGNORECASE,
)
"""An input without a name, such as post(address, body, requestId)."""
SETTINGS = re.compile(
    r"[,(]\s*(?:\.\.\.|\*\*)?((?:\w*_)?(?:opts?|options|config))\s*,?\s*\)\s*$", re.I
)
"""The last input holds settings that come from somewhere else, and one of them may be a key."""
KEY = re.compile(
    rf"""(?:{KEY_NAME})[\w-]*["'`\]]*\s*(?:=(?!=)|:(?!:))\s*(?P<value>[^,;\n]+)""", re.IGNORECASE
)
RECEIPT = re.compile(r"""\breceipt["']?\s*[:=]\s*(?P<value>[^,;\n}]+)""")
RANDOM = re.compile(
    r"uuid4|uuid1|uuidv[147]|uuid\(\)|uuid\.v[147]|randomUUID|nanoid|token_hex|token_urlsafe|"
    r"\brandom|urandom|\btime\.time|\btime\(\)|Date\.now|new Date|\.now\(|utcnow|\bulid|\bcuid|"
    r"monotonic|perf_counter",
    re.IGNORECASE,
)
BRACES = re.compile(r"\{([^{}]*)\}")
FALLBACK = re.compile(r"\bor\b|\|\||\?\?|\bif\b|\?")
OWN_LIST = re.compile(
    r"already|duplicate|dedup|first_?time|on conflict|insert or ignore|get_or_create|"
    r"\bprocessed\b|\bseen\b|setnx|nx=True",
    re.IGNORECASE,
)
"""Words of code that keeps its own list of what was done."""


def in_order(text: str) -> list[str]:
    return [word.lower() for word in WORDS.findall(text)]


def words(text: str) -> set[str]:
    return set(in_order(text))


def read_action(call: Call, function: Function, file: File) -> Action | None:
    if match := STRIPE_CALL.search(call.name):
        kind = match[1].lower().replace("_", "")
        if "stripe" not in file.uses and "stripe" not in call.name.lower():
            return None
        if kind == "paymentintent" and not re.search(r"\bconfirm\b", call.source):
            return None  # Nobody pays before it is confirmed.
        if kind == "refund" and not re.search(r"\bamount\b|\*\*|\.\.\.", call.source):
            return None if _plain_inputs(call) else STRIPE[kind]  # Stripe refuses a second one.
        return STRIPE[kind]
    if "razorpay" in file.uses and re.search(r"\bpayments?\.refund$|\brefund\.create$", call.name):
        return RAZORPAY_REFUND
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


def _plain_inputs(call: Call) -> bool:
    """All inputs are written out in the call, so a missing one is really missing."""
    return bool(call.named)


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


def read_key(call: Call, function: Function, since: int = 0) -> Key:
    """What key the call has. One that was made before line ``since`` is the same for each try
    after it."""
    match = KEY.search(call.source) or RECEIPT.search(call.source)
    if match is None:
        if KEYED.search(call.source) or PASSED_ON.search(call.source):
            return "given"  # Also a JavaScript shorthand, such as { idempotencyKey }.
        passes = set(re.findall(r"[A-Za-z_]\w*", " ".join((call.source, *call.named.values()))))
        for found in KEY.finditer(function.source):
            before = function.source[: found.start()].rsplit("\n", 1)[-1]
            holder = set(re.findall(r"[A-Za-z_]\w*", before + found[0]))
            if holder & passes - {"self", "this", "const", "let"}:
                match = found
                break
        else:
            settings = SETTINGS.search(call.source)
            ours = settings and any(name == settings[1] for name, _, _ in function.made)
            return "given" if settings and not ours else "none"
    return _kind(match["value"], function, since)


def _kind(value: str, function: Function, since: int, depth: int = 0) -> Key:
    if RANDOM.search(value):
        return "given" if FALLBACK.search(value) else "random"
    # Of a text, only what is filled into it matters.
    code = re.sub(
        r"""(["'`])((?:(?!\1).)*)\1""", lambda text: f" {' '.join(BRACES.findall(text[2]))} ", value
    )
    names = re.findall(r"[A-Za-z_$][\w$]*", code)
    if depth < 3:
        for name, line, made in reversed(function.made):
            if name in names and _kind(made, function, since, depth + 1) == "random":
                return "fixed" if since and line < since else "random"
    return "given" if value.strip("{}() ") in function.inputs else "fixed"


def keeps_a_list(function: Function) -> bool:
    return bool(OWN_LIST.search(function.source))
