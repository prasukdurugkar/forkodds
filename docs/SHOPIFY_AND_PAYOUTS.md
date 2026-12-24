# Testing an agent that uses Shopify or Razorpay payouts

ForkOdds has a pretend Shopify and a pretend RazorpayX. No money moves, and you need no account.

```
forkodds init --for shopify       # or: --for razorpay-payouts
forkodds test --ai pretend        # free, no key
```

[Your own numbers](PAYMENTS.md#use-your-own-numbers), [outages](PAYMENTS.md#outages) and [what is assumed](PAYMENTS.md#what-is-assumed) work as described for refunds.

## What real Claude did

Claude Haiku 5.5 worked 60 pretend days with each, 8 payments a day, with our prompt and our tools. In this stress test, 1 in 4 payments got no answer, and each of those went through a little later.

| | Days | Days on which somebody was paid twice | Days on which somebody wasn't paid in full |
|---|---|---|---|
| Shopify refunds | 60 | **0** | 0 |
| Razorpay payouts | 60 | **0** | 0 |

In the runs we read, the reason was the key. The tool asks for one, and says to use the same one for another try. Claude made keys such as `refund-4149-41.00-wrong-cushion` from what it was paying, and used them again. An agent with a pretend Razorpay whose tool had no key [did pay twice](PAYMENTS.md#what-real-claude-did).

So if you write your own tool, **let it require a key, and say in its description when to use the same one**. 0 of 60 means that it is very likely rarer than 1 in 17 days, not that it can't happen. Both together cost $0.26.

## Why these two are different

| | Refunds at Stripe and Razorpay | Razorpay payouts | Shopify refunds |
|---|---|---|---|
| Is a key required? | No | **Yes** | **Yes** |
| Can a full amount go out twice? | No, never more than was paid | **Yes. Nothing stops it** | No, never more than was paid |
| A new key while the first is on its way | Stripe refuses it. **Razorpay pays both**, if enough is left | **Both are paid** | Both, if the order has enough left |
| How long a key is remembered | Stripe at least 24 hours. Razorpay doesn't say | A retry is safe for 7 days | 24 hours |

**Both ask for a key, and that alone doesn't help.** If your code or your AI makes a new one for each try, every try counts as a new payment. Make the key from what is being paid, so that it is the same each time:

```python
key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"payout:{invoice_id}"))
```

That has 36 characters, the most that Razorpay allows for payouts. When a try comes after the key was forgotten, look first.

## Razorpay payouts

```toml
[job]
world = "razorpay-payouts"

[agent]
start = "python agent.py"
prices = "claude-haiku-5-5"

[agent.environment]
RAZORPAY_API_BASE = "{api_url}"          # the name your agent reads
RAZORPAY_KEY_ID = "rzp_test_pretend"     # made up
RAZORPAY_KEY_SECRET = "pretend"

[[cases]]
id = "fa_PqKx7VbN2mTzLd"                 # the fund account
amount = 18500                           # in rupees
reason = "Asha Pawar, delivery rider, week 51"
```

| It answers | |
|---|---|
| `POST /v1/payouts` | With `fund_account_id`, and the key in `X-Payout-Idempotency` |
| `GET /v1/payouts` | Also by `reference_id`, `fund_account_id`, `contact_id`, `status`, `mode` and `from` |
| `GET /v1/payouts/{id}` | |
| `GET /v1/fund_accounts/{id}` | Whose account it is |

- **After no answer, a payout may not be there to see yet.** [Razorpay says](https://razorpay.com/docs/errors/x) to look it up by `reference_id` from 5 minutes on, and to wait an hour before you count it as failed. An agent that looks once and pays again is too quick.
- `reference_id` doesn't protect you. Razorpay's documentation doesn't say that it refuses the same one twice, so here it doesn't.
- The pretend account always has enough money. Queued and scheduled payouts, approvals, cancelling, and paying a new person in one request (a nested `fund_account`) aren't there. Any account number is accepted.
- The two tools that read payouts are those of Razorpay's official MCP server, word for word. It has none that pays, and none for fund accounts, so `create_payout` and `fetch_fund_account` are ours.

## Shopify

```toml
[job]
world = "shopify"

[agent]
start = "python agent.py"
prices = "claude-haiku-5-5"

[agent.environment]
SHOPIFY_URL = "{api_url}"                           # instead of https://your-shop.myshopify.com
SHOPIFY_ACCESS_TOKEN = "shpat_test_{api_token}"     # made up

[[cases]]
id = "#4127"
paid = 184
refund = 24
reason = "two mugs missing"
```

Your agent then sends its GraphQL to `{SHOPIFY_URL}/admin/api/2026-10/graphql.json`. Shopify's own libraries always use https and your shop's name, so most can't be pointed at a test. If your agent uses one, let it send that one request itself during a test, with `httpx` or `fetch`.

| It answers | |
|---|---|
| `refundCreate` | With `@idempotent(key:)`, which Shopify requires. Part of an order, or all of it |
| `orderCancel`, `job` | Cancelling pays back everything, or nothing, and runs in the background |
| `order`, `orders(query: "name:1001")`, `node` | With `refunds`, `transactions`, totals and `suggestedRefund` |

- **A refund without `transactions` returns no money**, and Shopify still says that it worked. The pretend one does the same. The report then lists the customer among those who didn't get their money.
- **`refundCreate` gives no error codes**, only messages. So your agent has to read them.
- Queries run on a small copy of Shopify's schema. A field that isn't in it gives an error, even if the real Shopify has it. Line items, returns, store credit, the REST API and rate limits aren't there.
- Shopify doesn't publish the wording for a missing key or for a refund that is too high. Those two texts are not from its documentation.
- Shopify's own MCP server doesn't let an AI refund or cancel anything. So the tools for an AI that ForkOdds runs itself are ours.

This follows the public documentation of [Razorpay](https://razorpay.com/docs/api/x/payouts) and [Shopify](https://shopify.dev/docs/api/admin-graphql/latest/mutations/refundCreate), as read in December 2026. Neither company made or checked this. [The guard](GUARD.md) can stand in front of real [payouts](GUARD.md#payouts) and a real [Shopify](GUARD.md#shopify).
