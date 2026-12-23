"""A small refund agent, the way teams usually write one: Claude, and Razorpay's own library.

Nothing in here is for ForkOdds, except that both addresses can be changed from outside.
"""

import os
import sys

import anthropic
import razorpay
import requests

shop = razorpay.Client(
    auth=(os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"]),
    base_url=os.environ.get("RAZORPAY_API_BASE", "https://api.razorpay.com"),
)
claude = anthropic.Anthropic()  # Reads ANTHROPIC_BASE_URL and ANTHROPIC_API_KEY.

MODEL = os.environ.get("MODEL", "claude-haiku-5-5")
PAYMENT = {"type": "string", "description": "The payment, such as pay_..."}
TOOLS = [
    {
        "name": "refund",
        "description": "Refund a payment, in full or in part.",
        "input_schema": {
            "type": "object",
            "properties": {
                "payment": PAYMENT,
                "paise": {"type": "integer", "description": "How much to refund, in paise."},
            },
            "required": ["payment", "paise"],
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
            made = shop.payment.refund(given["payment"], {"amount": given["paise"]})
            return f"Refunded {made['amount']} paise. Refund id: {made['id']}"
        found = shop.payment.fetch_multiple_refund(given["payment"])["items"]
        lines = [f"{r['id']}: {r['amount']} paise, {r['status']}" for r in found]
        return "\n".join(lines) or "No refunds."
    except (razorpay.errors.BadRequestError, razorpay.errors.ServerError) as problem:
        return f"Error: {problem}"
    except requests.RequestException as problem:
        return f"Error: no answer from Razorpay ({type(problem).__name__})"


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
