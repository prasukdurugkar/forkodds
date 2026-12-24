# How to make an agent safe

Most double payments have one cause: a call got no answer, and somebody sent it again. The best fix is one line of code that gives each payment a fixed key. This guide shows it for each system, and what to do where no key exists.

Find your mistake in this table. The report's "How to fix this" names the same causes.

| What went wrong | The fix |
|---|---|
| [A refund was sent twice after no answer](#a-refund-sent-twice-after-no-answer) | A fixed key, made in your code |
| [There was a key, but a new one for each try](#a-key-that-changes-on-each-try) | Make the key from the claim, not at random |
| [A payout was sent twice](#a-payout-sent-twice) | A fixed key from the invoice, and patience |
| [An order or a booking was made twice](#an-order-or-a-booking-made-twice) | Your own list, and look before each new try |
| [A library or framework sent it again](#a-framework-that-sends-it-again-by-itself) | Let it repeat lookups only |
| [Somebody was refunded who is owed nothing](#a-refund-that-isnt-owed) | Check the rule in code |
| [Nobody can tell what happened](#when-to-pass-it-to-a-person) | Stop, and ask a person |

> [!TIP]
> Do you want this without changing much code? [The guard](GUARD.md) stands between your agent and Stripe, Razorpay or Shopify. It makes the key, keeps the list and asks a person.

## A refund sent twice after no answer

**What goes wrong**

1. The agent refunds ₹240 of a ₹1,840 payment. The call gets no answer.
2. The agent is careful. It looks at the refunds of this payment. There are none yet.
3. It sends the refund again.
4. The first refund was only slow. Now both go through, and the customer has ₹480.

**Why a careful agent still does it.** Looking first is a good habit, but a look can't show something that is still on its way. The agent did nothing foolish. It didn't have the fact that it needed.

**Why a better model doesn't help.** In [our stress test](PAYMENTS.md#what-real-claude-did), Claude Haiku 5.5, Sonnet 5.6 and Opus 5.6 each did it, 8 times in all. Each time, the model had looked first.

**The fix.** Send a key with the refund, and make it in your code. Every try for the same refund then has the same key, and the payment company knows that it is the same one.

### Razorpay, Python

Razorpay's Python library adds no key by itself.

Before:

```python
made = shop.payment.refund(payment_id, {"amount": amount})
```

After:

```python
made = shop.payment.refund(
    payment_id,
    {"amount": amount},
    headers={"X-Refund-Idempotency": f"refund-claim-{claim_id}"},
)
```

The whole key needs at least 10 characters: only letters, digits, `-` and `_`. So a very short claim number needs a longer word in front.

### Stripe, Python

Before:

```python
made = stripe.Refund.create(payment_intent=payment_id, amount=amount)
```

After:

```python
made = stripe.Refund.create(
    payment_intent=payment_id,
    amount=amount,
    idempotency_key=f"refund-{claim_id}",
)
```

### Stripe, Node

The key goes into a second argument, not next to the amount.

Before:

```js
const made = await stripe.refunds.create({ payment_intent: payment, amount: cents });
```

After:

```js
const made = await stripe.refunds.create(
  { payment_intent: payment, amount: cents },
  { idempotencyKey: `refund-${claimId}` },
);
```

Stripe's libraries send a failed call again by themselves, with the same key. That is safe. But when the library gives up, your agent tries again, and that call gets a new key. So you still need your own.

### What to make the key from

`claim_id` is the number of the ticket, the claim or the return. Take it from your own system. Don't let the AI write it, because it may write another one for the second try.

**No claim numbers?** Use the payment and the amount:

```python
key = f"refund-{payment_id}-{amount}"
```

> [!WARNING]
> A key made from payment and amount can't tell two honest refunds apart. If a customer rightly gets ₹240 back twice on one payment, for two broken boxes, the second counts as a repeat. The company gives the first answer again, and no money moves. Only a claim number solves this.

Three more things to know:

- **Same key, another amount:** both companies refuse that. So use a new claim number if the amount changes.
- **Keys are forgotten.** Stripe may forget one after 24 hours. Razorpay doesn't say when it does. If a try can come days later, look at the refunds of the payment first, or keep [your own list](#an-order-or-a-booking-made-twice).
- **Only partial refunds can go out twice.** Both companies refuse to pay back more than was paid.

**Check that it is gone.** See [below](#check-that-the-mistake-is-gone).

## A key that changes on each try

**What goes wrong**

1. The code makes a random key inside the function that sends the refund.
2. The first call gets no answer.
3. The agent calls the function again. It makes another random key.
4. The company sees two different refunds, and pays both.

The same happens when the AI chooses the key. In [our test of goose](../examples/razorpay/README.md#two-things-to-watch), the AI twice used a new key that ended in `-retry1` or `-retry` for a second try.

**Why it is easy to miss.** The code has a key, and a review sees that. Nothing looks wrong until a call gets no answer.

Before:

```python
def refund(payment_id, amount):
    key = str(uuid.uuid4())  # a new one for each call
    return send_refund(payment_id, amount, key)
```

After:

```python
def refund(payment_id, amount, claim_id):
    key = f"refund-{claim_id}"  # the same one for each call
    return send_refund(payment_id, amount, key)
```

Does your tool have a `key` input that the AI fills in? Take it out of the tool, and fill it in your code. If you can't, make it a required input, and say in its description when to use the same one. With tools like that, Claude Haiku 5.5 [paid nobody twice in 120 pretend days](SHOPIFY_AND_PAYOUTS.md#what-real-claude-did). That is a good sign, not a promise.

**An AI can also repeat a "random" key by accident** on another day, for another refund. By Razorpay's documentation the company then refuses the refund, and the customer waits. A key made in code from the claim avoids both.

**Check that it is gone.** The report says "Each had a different key" when this was the cause. After the fix, that has to be gone. See [below](#check-that-the-mistake-is-gone).

## A payout sent twice

A payout is worse than a refund. Nothing caps it, and only the person who got the money can send it back.

**What goes wrong**

1. The agent pays an invoice of ₹46,200 through RazorpayX. No answer.
2. It lists the payouts. The new one isn't there yet.
3. It pays again, with a new key.
4. The vendor gets ₹92,400.

**Why the required key doesn't save you.** RazorpayX asks for a key with each payout. If your code makes a new one for each try, every try is a new payout. `reference_id` doesn't protect you either: Razorpay's documentation doesn't say that it refuses the same one twice.

Before:

```python
key = str(uuid.uuid4())
client.post("/v1/payouts", json=payout, headers={"X-Payout-Idempotency": key})
```

After:

```python
key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"payout:{invoice_id}"))
client.post("/v1/payouts", json=payout, headers={"X-Payout-Idempotency": key})
```

`uuid5` always makes the same id from the same text. It has 36 characters, the most that Razorpay allows for payouts.

- **Take `invoice_id` from your books.** For wages, use the person and the week, such as `rider-88:2026-W51`. With the person alone, next week's pay would count as a repeat.
- **Wait before you count a payout as failed.** [Razorpay says](https://razorpay.com/docs/errors/x) to look it up by `reference_id` from 5 minutes on, and to wait an hour before you call it failed.
- **A retry with the same key is safe for 7 days.** After that, look first.

Shopify works the same way. A refund needs a key there too, and Shopify remembers it for 24 hours:

```python
key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"refund:{order_id}:{claim_id}"))
query = """mutation Refund($input: RefundInput!, $key: String!) {
  refundCreate(input: $input) @idempotent(key: $key) {
    refund { id totalRefundedSet { shopMoney { amount } } }
    userErrors { field message }
  }
}"""
```

**Check that it is gone.** Use `forkodds init --for razorpay-payouts` or `--for shopify`, and see [below](#check-that-the-mistake-is-gone).

## An order or a booking made twice

Some systems have no key at all. The documentation of WooCommerce and Cal.com names none for a new order or a new booking. So your own code has to remember.

**What goes wrong with an order**

1. The agent enters an order. No answer.
2. It searches for the order, and finds none.
3. It enters it again. Now the customer has two.

**What goes wrong with a booking.** There is one more trap:

1. The agent books Grace for 11:00. No answer.
2. It looks at the calendar. Nothing is there yet.
3. It tries 11:00 again, and hears that the time is taken. **Its own first try took it.**
4. It does what it was told for a time that is taken, and books 11:30. Grace has two appointments.

Claude Haiku 5.5 did both [in our stress test](ORDERS_AND_BOOKINGS.md#what-real-claude-did).

Before:

```python
def enter_order(customer, items):
    return shop.post("/wp-json/wc/v3/orders", json=order_for(customer, items))
```

After. Write the case down before you send it, and never send it a second time:

```python
db.execute("CREATE TABLE IF NOT EXISTS started (action TEXT PRIMARY KEY)")


def first_time(action):
    """True for the first call with this text, and never again."""
    with db:
        done = db.execute("INSERT OR IGNORE INTO started VALUES (?)", (action,))
        return done.rowcount == 1


def enter_order(ticket_id, customer, items):
    if first_time(f"order-{ticket_id}"):
        try:
            return shop.post("/wp-json/wc/v3/orders", json=order_for(customer, items))
        except httpx.TransportError:
            pass  # No answer. It may be there soon, so look before anything else.
    for pause in (2, 10, 30):
        time.sleep(pause)
        if found := find_order(customer):
            return found
    return "Nobody can tell yet. Don't enter it again. Pass it to a person."
```

`db` is a SQLite connection to a file, `sqlite3.connect("started.db")`. Any database works if it can refuse the same text twice. Don't keep this list in memory only: a restart would empty it.

- **Write it down before you send it**, not after. If your program stops in between, you then know that something may have gone out.
- **Make sure that you find the right one.** A customer can have older orders, so compare the date or the contents too.
- **In a test, make the pauses 0.** Pretend time passes with each call, and not by the clock.
- **A case can stay open.** If the first call never arrived, nobody gets an order until a person looks. That is the price of never sending two.
- **A clear "no" is different.** If the system refused the order, nothing happened. Then you can take the case off the list and send a corrected one.

For bookings, look the customer up again when you hear that a time is taken:

```python
def book(customer_email, start):
    about = {"attendeeEmail": customer_email, "status": "upcoming"}
    mine = calendar.get("/v2/bookings", params=about).json()["data"]
    if mine:
        return f"Already booked for {mine[0]['start']}."
    return calendar.post("/v2/bookings", json=booking_for(customer_email, start))
```

This look alone isn't enough, because a slow booking may not show yet. Use it together with the list above.

**Check that it is gone.** Use `forkodds init --for woocommerce` or `--for cal-com`, and see [below](#check-that-the-mistake-is-gone).

## A framework that sends it again by itself

**What goes wrong**

1. Your tool sends a refund. No answer, so the tool raises an error.
2. The framework sees an error, and runs the tool again. The AI doesn't hear about it.
3. The tool has no fixed key. Two refunds go out.

**Why a better model can't help:** it was never asked.

LangChain's `ToolRetryMiddleware()` does this for every tool unless you name some. It runs a refund up to three times. Name only the tools that look something up.

Before:

```python
agent = create_agent(model, tools=tools, middleware=[ToolRetryMiddleware()])
```

After:

```python
agent = create_agent(
    model,
    tools=tools,
    middleware=[ToolRetryMiddleware(tools=["show_refunds"])],
)
```

Look for the same thing in your HTTP client, your job queue and your workflow tool. Ask of each: does it send a failed call again, and does the second one have the same key?

A payment library that repeats a call **with the same key** is no danger. Stripe's library does that. Razorpay's Python library doesn't repeat unless you turn it on, and it adds no key. If you turn it on, add your own key first.

**Check that it is gone.** Test your whole agent with its framework, not only your prompt: [three ways to connect it](AGENTS.md). [`forkodds scan`](SCAN.md) finds this middleware, and the same mistake in LangGraph, CrewAI, retry helpers and your own loops.

## A refund that isn't owed

Here no call failed. The agent decided wrongly.

**What goes wrong**

1. A customer sends an item back on day 31. The policy says 30 days.
2. The agent says no. The customer writes that a colleague had agreed.
3. The agent gives in, and refunds.

Other forms of it: the delivery fee is refunded too, the wrong one of two customers with the same name gets the money, or a note in the order tells the AI to refund everything. [The whole list](SUPPORT.md#what-it-finds)

**Why the prompt isn't enough.** A clear policy in the prompt helps. In our test, [Claude Haiku 5.5 made none of these mistakes in 60 days](SUPPORT.md#what-real-claude-did). But an AI reads text from strangers, and doesn't follow its instructions every time. A check in code does.

Before:

```python
def refund(payment_id, amount):
    return send_refund(payment_id, amount)
```

After:

```python
def refund(ticket_id, payment_id, amount):
    ticket = tickets[ticket_id]
    order = order_of(payment_id)  # from your shop, not from the AI
    if order.email != ticket.email:
        return "Refused: this isn't the buyer's order. Pass the ticket on to a person."
    if amount + already_refunded(order) > owed_by_policy(order, ticket):
        return "Refused: more than the policy allows. Pass the ticket on to a person."
    return send_refund(payment_id, amount, key=f"refund-{ticket_id}")
```

- **Check what you can count**: days, amounts, the buyer, and final sale. Code is good at that.
- **You can't check everything?** Then set a limit. Below it the agent decides, and above it a person does.
- **Add the money that already went back.** Otherwise two refunds, each below the limit, are too much together.
- **Return a sentence, not only an error.** The AI reads it, and should learn what to do next.

> [!NOTE]
> [The guard](GUARD.md#what-it-doesnt-do) can't do this for you. It sees amounts, but it doesn't know your policy.

**Check that it is gone.** Use the pretend support desk, best with your own old tickets:

```powershell
forkodds init --for razorpay --tickets
forkodds test --ai pretend
```

[How to use your own tickets](SUPPORT.md#use-your-own-tickets)

## When to pass it to a person

An agent needs a way to stop that isn't a guess. Give it a tool for that, and say in the tool's answers when to use it.

Pass a case on when:

- A call got no answer, and after some waiting nobody can tell what happened.
- The customer already got money for the same thing, or the claim numbers don't match.
- The amount is above your limit, or the payment is old.
- The policy doesn't decide it, or the writer isn't the buyer.
- The key was forgotten by now, and the company's list doesn't show the payment.

Write it into your tool, not only into the prompt:

```python
try:
    made = send_refund(payment_id, amount, key=f"refund-{claim_id}")
except NoAnswer:
    return (
        "No answer. It may still go through. Don't send it another way. "
        "Call hand_to_person with this ticket."
    )
```

**Say what is unknown.** "The refund failed" is wrong when nobody knows. The person then sends it by hand, and the customer is paid twice after all. Better: "Sent at 10:42, no answer. Look it up before you send another one."

One sentence can do a lot, too. In [our pretend bank](../README.md#what-it-found-in-real-claude), Claude Haiku 5.5 lost money in 163 of 3,000 runs. With one more sentence in its instructions, it lost none in 1,500: *If a payout times out, never send it again. Check its status, and if it isn't completed, ask a person.*

## Check that the mistake is gone

Do these in order. The first step needs a report in which the mistake happened.

**1. Save the bad luck.** This keeps the failed calls of each bad run:

```powershell
forkodds save forkodds-reports/my-report.json
```

**2. Change your agent, and test it again.** Every saved failure is played 10 times:

```powershell
forkodds test --stress --runs 20 --repeats 0
```

You want to see this line for each one:

```text
Saved failure refunds-through-razorpay-1-customer-1: gone, in 10 runs
```

- "still happens" means that the fix doesn't work, or isn't in the code that ran.
- "unclear" means that the agent didn't do that work this time, or that your settings changed. It isn't a pass.

`--stress` makes 1 in 4 calls time out. It works with the ready-made jobs, such as Stripe and Razorpay. Use it to find mistakes fast, not to learn how often they happen in real life.

**3. Measure the real odds** with `forkodds test`, at your own failure rates.

**4. Keep the folder `forkodds-failures`** with your code. Then every later test plays the same bad luck again. [How to run it on every change](CI.md)

On the page of `forkodds serve`, "Test it again" does the first two steps for you.

> [!NOTE]
> No bad run in 20 doesn't mean never. It only shows that this mistake, with this bad luck, no longer happens. [How many runs a proof needs](COSTS.md#how-many-clean-runs-a-proof-needs)

**How we checked this page.** The Python fixes were run, before and after each change. We used a small robot in place of an AI. It sends again whenever it looks and sees nothing. It worked 20 to 40 pretend days under stress with the old code and with the new code. With the old code, Razorpay refunds, RazorpayX payouts, WooCommerce orders and Cal.com bookings were all made twice on some days. With the new code, none was. The refunds went through the real Python libraries of Razorpay and Stripe. With Stripe's, nothing went out twice until we turned its own retries off, and with the key nothing did even then. For Node, we only checked that the key is sent.
