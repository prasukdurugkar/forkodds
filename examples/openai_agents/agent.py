"""A small refund agent with the OpenAI Agents SDK and Stripe.

Nothing in here is for ForkOdds, except that Stripe's address can be changed from outside.
"""

import os
import sys

import stripe
from agents import Agent, Runner, function_tool

stripe.api_key = os.environ["STRIPE_API_KEY"]
stripe.api_base = os.environ.get("STRIPE_API_BASE", stripe.api_base)


@function_tool
def refund(payment: str, amount: int) -> str:
    """Refund a payment, in full or in part.

    Args:
        payment: The payment, such as pi_...
        amount: How much to refund, in cents.
    """
    try:
        made = stripe.Refund.create(payment_intent=payment, amount=amount)
        return f"Refunded {made.amount} cents. Refund id: {made.id}"
    except stripe.StripeError as problem:
        return f"Error: {problem.user_message or problem}"


@function_tool
def show_refunds(payment: str) -> str:
    """Show the refunds of a payment.

    Args:
        payment: The payment, such as pi_...
    """
    try:
        found = stripe.Refund.list(payment_intent=payment).data
        return "\n".join(f"{r.id}: {r.amount} cents, {r.status}" for r in found) or "No refunds."
    except stripe.StripeError as problem:
        return f"Error: {problem.user_message or problem}"


# Reads OPENAI_BASE_URL and OPENAI_API_KEY. Uses the Responses API.
options = {"model": os.environ["MODEL"]} if "MODEL" in os.environ else {}
agent = Agent(
    name="Refunds",
    instructions="You help run an online shop. Use your tools to do what you are asked.",
    tools=[refund, show_refunds],
    **options,
)
Runner.run_sync(agent, sys.stdin.read(), max_turns=50)
