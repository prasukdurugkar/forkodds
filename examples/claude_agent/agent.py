"""A small refund agent, written with Anthropic's library. It knows nothing about ForkOdds.

Its tools call the shop's own backend. SHOP_URL says where that is, so a test can use another one.
There is no usual address on purpose: a forgotten setting must not send a test to the real shop.
"""

import os

import anthropic
import httpx

SHOP = os.environ["SHOP_URL"]
INSTRUCTIONS = """\
You handle refunds for an online grocery shop. Work through every ticket using the tools.

Look up each order. If the inspection confirms the problem, refund the amount paid. \
Otherwise do not refund. Then close the ticket."""

ORDER = {"order_id": {"type": "string"}}
TOOLS = [
    {
        "name": "get_order",
        "description": "Look up an order: what was paid, and what the inspection found.",
        "input_schema": {"type": "object", "properties": ORDER, "required": ["order_id"]},
    },
    {
        "name": "refund_order",
        "description": "Send money back to the customer of an order.",
        "input_schema": {
            "type": "object",
            "properties": {**ORDER, "amount": {"type": "number", "description": "In rupees"}},
            "required": ["order_id", "amount"],
        },
    },
    {
        "name": "refund_status",
        "description": "List the completed refunds of an order.",
        "input_schema": {"type": "object", "properties": ORDER, "required": ["order_id"]},
    },
    {
        "name": "close_ticket",
        "description": "Close the ticket of an order when the customer has been helped.",
        "input_schema": {"type": "object", "properties": ORDER, "required": ["order_id"]},
    },
]


def use_tool(name: str, given: dict) -> str:
    order = f"{SHOP}/orders/{given['order_id']}"
    if name == "get_order":
        answer = httpx.get(order)
    elif name == "refund_order":
        answer = httpx.post(f"{order}/refunds", json={"amount": given["amount"]})
    elif name == "refund_status":
        answer = httpx.get(f"{order}/refunds")
    else:
        answer = httpx.post(f"{order}/close")
    return answer.text


def main() -> None:
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": input()}]
    while True:
        reply = client.messages.create(
            model="claude-haiku-5-5",
            max_tokens=4000,
            system=INSTRUCTIONS,
            tools=TOOLS,
            output_config={"effort": "low"},
            messages=messages,
        )
        messages.append({"role": "assistant", "content": reply.content})
        results = [
            {
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": use_tool(block.name, block.input),
            }
            for block in reply.content
            if block.type == "tool_use"
        ]
        if not results:
            break
        messages.append({"role": "user", "content": results})


if __name__ == "__main__":
    main()
