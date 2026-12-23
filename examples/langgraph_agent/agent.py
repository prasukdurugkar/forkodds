"""A small refund agent with LangChain's create_agent (which runs on LangGraph), Claude and Stripe.

Nothing in here is for ForkOdds, except that Stripe's address can be changed from outside.
"""

import os
import sys

import stripe
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_anthropic import ChatAnthropic

stripe.api_key = os.environ["STRIPE_API_KEY"]
stripe.api_base = os.environ.get("STRIPE_API_BASE", stripe.api_base)


@tool
def refund(payment: str, amount: int) -> str:
    """Refund a payment, in full or in part. The amount is in cents."""
    try:
        made = stripe.Refund.create(payment_intent=payment, amount=amount)
        return f"Refunded {made.amount} cents. Refund id: {made.id}"
    except stripe.StripeError as problem:
        return f"Error: {problem.user_message or problem}"


@tool
def show_refunds(payment: str) -> str:
    """Show the refunds of a payment."""
    try:
        found = stripe.Refund.list(payment_intent=payment).data
        return "\n".join(f"{r.id}: {r.amount} cents, {r.status}" for r in found) or "No refunds."
    except stripe.StripeError as problem:
        return f"Error: {problem.user_message or problem}"


# Reads ANTHROPIC_BASE_URL and ANTHROPIC_API_KEY.
model = ChatAnthropic(model=os.environ.get("MODEL", "claude-haiku-5-5"), max_tokens=4000)
agent = create_agent(
    model,
    tools=[refund, show_refunds],
    system_prompt="You help run an online shop. Use your tools to do what you are asked.",
)
agent.invoke({"messages": [{"role": "user", "content": sys.stdin.read()}]})
