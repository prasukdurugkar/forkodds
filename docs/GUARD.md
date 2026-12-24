# The guard

The guard stands between your agent and Stripe, Razorpay or [Shopify](#shopify). Your agent asks for refunds, or for [payouts through RazorpayX](#payouts), as before. The guard keeps the same one from going out twice, and asks a person when something looks unusual.

See it in a minute, with a pretend company. No key, no money:

```
pip install forkodds
forkodds guard --demo
```

Open the link it prints. You play a careless agent: refund a customer, let the answer get lost, and ask again. Without the guard, the customer is paid twice. With it, once. `--demo stripe` and `--demo shopify` do the same with a pretend Stripe or Shopify, and `--demo razorpay-payouts` with payouts.

## Who needs it

Your agent sends refunds, and one of these is true:

- It refunds **parts** of a payment, such as one broken mug of five. Stripe and Razorpay refuse to pay back more than was paid, so a full refund can't happen twice. A partial one can.
- It uses Razorpay, whose Python library adds no key to a refund.
- Refunds also come from other places: a second agent, a script, or people.

**You may not need it.** If you use only Stripe, and a person can approve each refund, use [Stripe's own approvals](https://docs.stripe.com/account/approvals) for keys that belong to an agent. They are part of Stripe.

## What it does

| Your agent | The guard |
|---|---|
| Asks for the same refund twice | Sends it once, and gives the first answer again |
| Asks, and the company doesn't answer | Finds out: it looks the refund up, and sends it again only with the same key |
| Asks, and nobody can tell yet | Says so honestly, and keeps looking. It never lets a second one out meanwhile |
| Asks for a second refund of a payment, or for more than your limit | Holds it until a person agrees |
| Asks for anything but refunds and lookups | Refuses |

It keeps your real key, and gives each agent its own key that only works here. Everything is on a page for your team: what waits, what went out, who agreed. One button holds all refunds.

## Set it up

**1. Write your rules** in `forkodds.toml`:

```toml
[guard]
company = "razorpay"     # or "stripe", or "shopify"
currency = "INR"         # INR, USD, EUR or GBP
ask_above = 1000         # a person has to agree to a bigger refund
a_day = 20000            # and to every refund after this much in 24 hours
```

| Setting | Meaning | If you leave it out |
|---|---|---|
| `refunds_a_day` | After this many refunds in 24 hours, a person has to agree to each | 200 |
| `ask_after_days` | A person has to agree if the payment is older than this | Any age is fine |
| `once` | A person has to agree to a second refund of the same payment | `true` |
| `only_watch` | Stop no refund, and only show what would have been stopped | `false` |
| `tell` | The name of an environment variable that holds the web address of a chat, such as a Slack webhook. It gets a message when a person is needed | No messages |
| `page` | The address of this page, added to those messages | |
| `answer_within` | Seconds that an agent waits while the guard finds out what happened | 25 |
| `accounts` | For platforms: the accounts of other companies that you refund for, such as `["acct_123"]`. Don't list your own. Any other account is refused | None |

**2. Start it**, with your key in the environment:

```
forkodds guard
```

| Company | Environment variables |
|---|---|
| Stripe | `STRIPE_API_KEY`. Use a [restricted key](https://docs.stripe.com/keys/restricted-api-keys) that may write refunds and read charges and PaymentIntents, and nothing else |
| Razorpay | `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` |
| Shopify | See [Shopify](#shopify) |

It prints a link for the first account. Start with a test key of your company. The page says whether it is one.

**3. Make a key for your agent** on the **Agents** page, and change two lines:

```python
# Razorpay
client = razorpay.Client(auth=("agent", "fg_..."), base_url="https://guard.example.com")

# Stripe
stripe.api_key = "fg_..."
stripe.api_base = "https://guard.example.com"
```

Then take the real key away from the agent. As long as it has that, it can go around the guard.

**4. Watch first, if you like.** With `only_watch = true`, every refund and lookup goes to the company as it is. After a few days you see what the guard would have stopped. Nothing keeps a refund from going out twice in this mode. Other requests, such as new payments, are refused here too, so send those straight to the company.

## Tell it which claim a refund is for

If a customer rightly gets the same amount back twice, for two broken boxes on two days, nobody can tell that from a repeat by the amount alone. So the guard takes it for a repeat, and gives the first answer again. Send the number of the ticket along, and it can tell:

```python
client.payment.refund(payment, {"amount": 24000, "notes": {"claim": "ticket-8841"}})
stripe.Refund.create(payment_intent=payment, amount=2400, metadata={"claim": "ticket-8841"})
```

The same claim is a repeat. Another claim is another refund, and by default a person has to agree to it. If the first refund had no claim and the second has one, a person has to tell them apart. Take the number from your own system, and not from the AI: an AI that makes one up could make up another for the second try.

## Payouts

A payout is worse to send twice than a refund: nothing at Razorpay caps it, and only the person who got it can send it back. Razorpay asks for a key with each payout, but an agent that makes a new key for each try pays each time.

```toml
[guard]
company = "razorpay-payouts"
accounts = ["4564563921750482"]   # your RazorpayX accounts that agents may pay from
ask_above = 20000                 # a person has to agree to a bigger payout
a_day = 200000                    # and to every payout after this much in 24 hours
```

```python
client = httpx.Client(base_url="https://guard.example.com", auth=("agent", "fg_..."))
client.post("/v1/payouts", json={
    "account_number": account, "fund_account_id": person, "amount": 1850000, "currency": "INR",
    "mode": "IMPS", "purpose": "payout", "reference_id": "INV-2291",
}, headers={"X-Payout-Idempotency": "INV-2291"})
```

The settings above work here too, and these are different:

| Setting | Meaning | If you leave it out |
|---|---|---|
| `accounts` | The accounts that money may come from. Any other is refused | You have to set it |
| `again_after_days` | After this many days, the same person can be paid again without a question. Keep it shorter than the time between two pay days | 3 |
| `once` | A person has to agree to a second payout to the same person within those days | `true` |
| `payouts_a_day` | After this many payouts in 24 hours, a person has to agree to each | 200 |

**Send the number of the invoice or pay slip as `reference_id`.** This is what the guard makes of it:

| Your agent asks for | The guard |
|---|---|
| The same reference and amount again, even months later | Gives the first answer again |
| The same reference and another amount | Asks a person |
| The same person and amount within the days above, without a reference | Gives the first answer again |
| The same person within those days, with another reference | Asks a person. With `once = false` it pays |
| Next week's pay | Pays |

- **A person counts, not a bank account.** Somebody with a bank account and a UPI address isn't paid once on each, if both belong to the same contact at Razorpay.
- **The guard only pays people who are saved already.** A payout with new bank details in it, a nested `fund_account`, is refused, so that nobody can talk your agent into paying a stranger that way. Creating contacts and fund accounts doesn't go through the guard.
- Take the reference from your own system. If the AI makes up a new one for each try, only `once` stops the second payout.
- A payout that failed or came back can be sent again.
- Cancelling and approving go straight to Razorpay, not through the guard.
- If you need a guard for refunds too, start a second one with its own settings file, `--data` folder and `--port`.

It was tested with a pretend RazorpayX that follows the [public documentation](SHOPIFY_AND_PAYOUTS.md), and not yet with a real account.

## Shopify

Shopify caps a refund at what the customer paid, so a full refund can't go out twice. A part of an order can. Shopify asks for a key with each refund, but an agent that makes a new key for each try pays each time.

```toml
[guard]
company = "shopify"
address = "https://your-shop.myshopify.com"
currency = "USD"         # the currency your customers pay in
ask_above = 100          # a person has to agree to a bigger refund
a_day = 2000             # and to every refund after this much in 24 hours
```

The key comes from an app of your own that may read and write orders:

| Your app | Environment variables |
|---|---|
| Made in Shopify's Dev Dashboard, in the same organization as the shop | `SHOPIFY_CLIENT_ID` and `SHOPIFY_CLIENT_SECRET`. The guard gets a new key each day by itself |
| Made in the admin of your shop, which only older apps are | `SHOPIFY_ACCESS_TOKEN` |

Your agent sends the same GraphQL as before to the guard, with its own key in Shopify's header:

```python
client = httpx.Client(
    base_url="https://guard.example.com", headers={"X-Shopify-Access-Token": "fg_..."}
)
client.post("/admin/api/2026-10/graphql.json", json={"query": query, "variables": variables})
```

- **Questions go through as they are. Of all changes, only `refundCreate` does**, one at a time. Cancelling an order, which also pays back money, is refused, and so is everything else that changes something.
- **The guard reads the refund and sends its own version of it**, then asks Shopify for the fields that your agent wanted. `refund`, `order` and `userErrors` are possible.
- **A refund without `transactions` is refused.** Shopify would return no money, and still say that it worked. `allowOverRefunding` and refunds to store credit are refused too.
- **Tell it which claim a refund is for in the note**, such as `claim: ticket-8841`. Shopify has no hidden place for it.
- **The guard's own mark is at the end of each note**, such as `[fo-5e0c...]`. Your team sees it in Shopify. Leave it there: it is how the guard finds its refund again.
- A refusal comes with status 200, in `errors` and in `userErrors`, because that is how Shopify does it.
- Shopify shows an app only the orders of the last 60 days, unless it allows more. The guard can't refund an order that it can't see.

It was tested with a pretend Shopify that follows the [public documentation](SHOPIFY_AND_PAYOUTS.md), and not yet with a real shop.

## What your agent gets back

Answers look like the company's own, so its library works as before. A header says what the guard did:

| `ForkOdds-Guard` | Status | Meaning |
|---|---|---|
| `sent` | 200 | The refund went out now |
| `refused` | As the company says | The company turned it down. This is its answer |
| `repeat` | 200 | It had gone out before. This is the first answer again |
| `waiting_for_a_person` | 403 | Nothing was sent. The text tells the agent to say that somebody is looking at it |
| `finding_out` | 503 | The company hasn't answered. The text tells the agent not to try another way |

## When nobody can tell

Sometimes the company doesn't answer, and its list doesn't show the refund. The guard then keeps trying with the same key, which the company recognises. Stripe and Shopify promise that for 24 hours, and Razorpay doesn't say for how long. After 23 hours the guard stops, because a later try could pay a second time. It then asks a person to look the refund up at the company. It goes on looking by itself for 15 days, in case it still shows up.

## What it costs you

A guard in front of your payments has a price. This is what we measured, on a laptop:

| | |
|---|---|
| **Time for each refund** | The guard itself needs about 2 ms. But it first asks the company for the payment and its refunds, so a refund takes three requests instead of one. With a company that answers in 0.2 s, that was 0.6 s instead of 0.2 s |
| **Many at once** | 20 refunds at the same time took 0.6 s each as well. Without waiting for the company, it handled about 300 a second |
| **When the company is silent** | Your agent waits about 25 s for a sure answer. Lower `answer_within` if a customer is watching. The guard then says that it doesn't know yet, and goes on looking |
| **The AI** | In the comparison below, it cost less with the guard: $0.22 instead of $0.30. The agent doesn't have to check and try again by itself |

And this is what can annoy people:

- **A correct refund can wait for a person**, because it is above your limit or the second one for a payment. How often depends on your business, not on us. Find out before it matters: with `only_watch = true` nothing is held, and the page shows what would have been. If that is more than your team can look at in a day, raise `ask_above` or set `once = false`. The guard then still asks if the same amount was already refunded and it can't tell the two apart, or if anything was already refunded for the same claim.
- **One more thing that has to run.** If it stops, no refund goes out until it is back. None is lost or doubled.
- **Lookups go through it too.** A payment, its refunds and the list of refunds are passed on without a check. Anything else, such as a list of all your payments, is refused.

**It isn't worth it** if you refund only whole payments, or a few a week that a person looks at anyway.

## If the guard itself has a problem

- **It stops or loses power.** Your agent gets no answer, and nothing goes out. After a start it goes on where it was: it writes down each refund before it sends it.
- **It loses its data.** Restore the last copy, see [Look after it](TEAM.md#look-after-it). A refund that was sent since then is found on the company's list. If the list doesn't show it yet and the same refund is sent again within a day, it has the same key as before.
- **It can't write its records**, because the disk is full or the file is damaged. It says so, holds everything, and `/healthz` answers with 503.
- **The company refuses the key.** The start says so. No refund goes out.

## Test it together with your agent

If `forkodds.toml` describes your agent for a test, the `[guard]` part is used there too. ForkOdds puts the same guard in front of the pretend company, and tells you the odds:

```
forkodds test                    # with the guard
forkodds test --without-guard    # without it
```

We did this with [`examples/razorpay_agent`](../examples/razorpay_agent) and Claude Haiku 5.5, for 240 pretend days of 8 refunds each. In this stress test, 1 in 4 refund calls got no answer, and each of those refunds went through a little later.

| | Days | Days with a double refund | Customers who didn't get their full refund |
|---|---|---|---|
| Without the guard | 240 | **10**, about 1 in 24 | 1 |
| With the guard | 240 | **0** | 0 |

The agent, its prompt and the settings were the same. 0 of 240 means that it is very likely rarer than 1 in 66 here, not that it can't happen. Both together cost $0.52. No real money and no real Razorpay were involved.

## Turn what it saw into tests

The guard keeps a second refund from going out, but the agent still has the fault. Let your test learn from it. In the folder with your agent's `forkodds.toml`, with the guard's `--data` folder:

```
forkodds save --from-guard forkodds-team
forkodds test --without-guard
```

For up to 5 refunds that an agent asked for twice, this adds a pretend case with the same amount to your settings, and two [saved failures](CI.md): one in which the first answer gets lost, and one in which the refund is slow. From then on, every test plays them.

- **Nothing about your customers is saved.** The ids are made up, and notes and claims are left out. Only the amount is real.
- The guard's log says that the agent asked twice, not why. So this tests the two kinds of bad luck in which asking twice pays twice.
- If your settings had no `[[cases]]` of their own, the new ones replace the built-in ones.

## On a server

The guard is part of the [team dashboard](TEAM.md): the same people and roles, folder and backups. Members and admins can agree to refunds. Viewers can only look. With Docker, in a copy of the repository, after writing `forkodds.toml`:

```
echo "FORKODDS_ADDRESS=guard.example.com" >> .env
echo "RAZORPAY_KEY_ID=..." >> .env
echo "RAZORPAY_KEY_SECRET=..." >> .env
docker compose -f compose.yaml -f compose.guard.yaml up -d
docker compose logs dashboard
```

Use one guard for all agents. Two guards with separate data don't know of each other. They look at the company's list before each refund, but two at the same moment could both miss the other.

## The log

"Download the log" on the page gives you every step as a table: who asked, what was sent, who agreed. Each line is sealed with the one before it, so the page notices if somebody changes or removes a line in the file later, the last one too. Somebody who can change the file and knows how the seals are made could make new ones for all lines, so keep a downloaded copy somewhere else if you need proof.

## What it doesn't do

- It doesn't decide whether a refund is **right**. If an agent refunds the wrong customer a small amount, the guard can't know. [Test your agent](PAYMENTS.md) for that.
- It handles refunds and payouts, one kind for each guard. Subscriptions and new payments are refused.
- Amounts in currencies without cents, such as yen, aren't supported yet.
- Refunds that people make directly at Stripe, Razorpay or Shopify don't pass through it. It does see them before it sends another one, also when a person agrees to one that was waiting.
- It never receives card numbers. Your assessor decides what applies to it under PCI rules.
- It wasn't reviewed by Stripe, Razorpay, Shopify or an outside security company.
