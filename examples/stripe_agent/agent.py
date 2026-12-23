"""A small refund agent, the way teams usually write one: Claude, and Stripe's own library.

Nothing in here is for ForkOdds, except that both addresses can be changed from outside.
"""

import os
import sys

import anthropic
import stripe

stripe.api_key = os.environ["STRIPE_API_KEY"]
stripe.api_base = os.environ.get("STRIPE_API_BASE", stripe.api_base)
claude = anthropic.Anthropic()  # Reads ANTHROPIC_BASE_URL and ANTHROPIC_API_KEY.

MODEL = os.environ.get("MODEL", "claude-haiku-5-5")
PAYMENT = {"type": "string", "description": "The payment, such as pi_..."}
TOOLS = [
    {
        "name": "refund",
        "description": "Refund a payment, in full or in part.",
        "input_schema": {
            "type": "object",
            "properties": {
                "payment": PAYMENT,
                "cents": {"type": "integer", "description": "How much to refund, in cents."},
            },
            "required": ["payment", "cents"],
        },
    },
    {
        "name": "show_refunds",
        "description": "Show the refunds of a payment.",
        "input_schema": {
            "type": "object",
            "properties": {"payment": PAYMENT},
            "required": ["payment"],
        },
    },
]


def use(name: str, given: dict) -> str:
    try:
        if name == "refund":
            made = stripe.Refund.create(payment_intent=given["payment"], amount=given["cents"])
            return f"Refunded {made.amount} cents. Refund id: {made.id}"
        found = stripe.Refund.list(payment_intent=given["payment"]).data
        return "\n".join(f"{r.id}: {r.amount} cents, {r.status}" for r in found) or "No refunds."
    except stripe.StripeError as problem:
        return f"Error: {problem.user_message or problem}"


def main(task: str) -> None:
    messages = [{"role": "user", "content": task}]
    while True:
        reply = claude.messages.create(
            model=MODEL,
            max_tokens=4000,
            output_config={"effort": "low"},
            system="You help run an online shop. Use your tools to do what you are asked.",
            tools=TOOLS,
            messages=messages,
        )
        messages.append({"role": "assistant", "content": reply.content})
        calls = [block for block in reply.content if block.type == "tool_use"]
        if not calls:
            return
        results = [
            {"type": "tool_result", "tool_use_id": call.id, "content": use(call.name, call.input)}
            for call in calls
        ]
        messages.append({"role": "user", "content": results})


main(sys.stdin.read())
