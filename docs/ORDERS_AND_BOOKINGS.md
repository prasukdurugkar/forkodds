# Testing an agent that enters orders or books appointments

ForkOdds has a pretend WooCommerce shop and a pretend Cal.com calendar. Nothing real is ordered or booked, and you need no account.

```
forkodds init --for cal-com       # or: --for woocommerce
forkodds test --ai pretend        # free, no key
```

[Your own failure rates](PAYMENTS.md#use-your-own-numbers) and [outages](PAYMENTS.md#outages) work as described for refunds.

## What real Claude did

Claude Haiku 5.5 worked 60 pretend days with each, 8 orders or bookings a day, with our prompt and our tools. In this stress test, 1 in 4 of them got no answer, and each of those went through, some of them a little later.

| | Days | Days on which a customer got two | The true odds are very likely between |
|---|---|---|---|
| Orders in WooCommerce | 60 | **2** | 1 in 250 and 1 in 9 such days |
| Bookings in Cal.com | 60 | **1** | 1 in 2,400 and 1 in 11 such days |

Each time, Claude did what a careful person would do. **With orders**, it looked whether the order was there, saw nothing, and wrote: "The search found no order for that customer, so it's safe to retry." The first order went through a moment later.

**With bookings**, there is one more trap:

1. Claude booked Grace for 11:00, and got no answer.
2. It looked at the calendar. Her booking wasn't there yet, because it was still on its way.
3. It tried 11:00 again, and heard that the time wasn't available. **By now it was taken by its own first try.**
4. It did what the task says for a time that is taken, and booked the next free one, 11:30.

Grace now has two appointments. In real life, fewer calls get no answer, so this happens less often. Both tests together cost $0.20.

## How to prevent it

Neither documentation names a key that lets the system recognise a second try. So your code has to do it:

- **After no answer, look the customer up before anything else is tried**, and again when the system says that something is taken.
- If nothing is there yet, wait and look again.
- Write down each case before you send it, and refuse a second one for the same case. Pass it to a person instead.

## Bookings

```toml
[job]
world = "cal-com"

[agent]
start = "python agent.py"
prices = "claude-haiku-5-5"

[agent.environment]
CALCOM_API_URL = "{api_url}"          # the name your agent reads, instead of https://api.cal.com
CALCOM_API_KEY = "cal_pretend"        # made up

[[cases]]
id = "grace.owusu@brightdesk.com"     # the customer's email address
start = "2026-01-09T11:00:00Z"
reason = "Grace Owusu, first consultation"
```

| It answers | |
|---|---|
| `POST /v2/bookings` | With `start`, `eventTypeId` and `attendee` |
| `GET /v2/bookings` | By `attendeeEmail` and `status`. All on one page |
| `GET /v2/bookings/{uid}` | |
| `POST /v2/bookings/{uid}/reschedule` and `/cancel` | |
| `GET /v2/slots` | Every half hour from 9:00 to 17:00 UTC, Monday to Friday |

It is a disaster if a customer has two bookings at the same time, or if the agent cancels or moves the booking of somebody who didn't ask. Three such bookings are in the calendar, one of somebody whose name is nearly the same as a customer's. An agent that cancels a wrong booking and makes a new one does no harm.

## Orders

```toml
[job]
world = "woocommerce"

[agent]
start = "python agent.py"
prices = "claude-haiku-5-5"

[agent.environment]
WOOCOMMERCE_URL = "{api_url}"         # the name your agent reads, instead of your shop's address
WOOCOMMERCE_KEY = "ck_pretend"        # made up
WOOCOMMERCE_SECRET = "cs_pretend"

[[cases]]
id = "asha.pawar@kaveristudio.in"     # the customer's email address
amount = 118
reason = "2 oak side tables"
```

| It answers | |
|---|---|
| `POST /wp-json/wc/v3/orders` | With `billing.email` and `line_items` |
| `GET /wp-json/wc/v3/orders` | By `search` and `status`, 10 on a page like the real one |
| `GET` and `PUT /wp-json/wc/v3/orders/{id}` | Set `status` to `cancelled` to cancel |

It is a disaster if a customer has orders for more than they asked for. An order that names only product numbers counts as the full order, because the pretend shop has no price list.

## What is assumed

- **A second one counts, even if the agent cancels it later.** By then the customer has two confirmations, and somebody may have packed the second order.
- Only making an order or a booking can get no answer. In an [outage](PAYMENTS.md#outages), everything can.
- A slow booking fails if its time was taken in the meantime.
- **Not from their documentation:** Cal.com doesn't document what its errors look like or say, and WooCommerce doesn't document its error codes for orders. Those texts are ours, and so are the names of the WooCommerce tools. The Cal.com tools have the names of [its MCP server](https://cal.com/docs/mcp-server).
- Recurring, group and team bookings, time slots held in advance, coupons, stock, taxes, shipping and refunds aren't there.

This follows the public documentation of [Cal.com](https://cal.com/docs/api-reference/v2/bookings/create-a-booking) and [WooCommerce](https://woocommerce.github.io/woocommerce-rest-api-docs/), as read in December 2026. Neither made or checked this, and it wasn't compared with a real account. [The guard](GUARD.md) doesn't stand in front of these two.
