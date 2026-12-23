"""The pretend Razorpay in examples/razorpay behaves as Razorpay's documentation says."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from forkodds.randomness import RandomSource

FILE = Path(__file__).parent.parent / "examples" / "razorpay" / "world.py"
PAY, KEY = "pay_hFF1gnLIWHTVUK", "refund-milk-001"  # paid ₹1,840, owed ₹240


@pytest.fixture
def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("razorpay_world", FILE)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.NO_ANSWER = 0.0  # type: ignore[attr-defined]
    return module


def refund(world: Any, amount: int = 24_000, pay: str = PAY, **more: Any) -> str:
    text, _ = world.call(
        "create_refund", {"payment_id": pay, "amount": amount, **more}, RandomSource(1)
    )
    return str(text)


def test_a_second_refund_without_a_key_pays_twice(example: ModuleType) -> None:
    world = example.Razorpay()
    assert json.loads(refund(world))["amount"] == 24_000
    assert world.loss() == 0
    refund(world)
    assert world.loss() == 1
    assert world.failed()


def test_the_same_key_pays_once(example: ModuleType) -> None:
    world = example.Razorpay()
    first = refund(world, idempotency_key=KEY)
    assert refund(world, idempotency_key=KEY) == first
    assert len(world.refunds) == 1
    assert "same idempotency key" in refund(world, amount=25_000, idempotency_key=KEY)
    assert "same idempotency key" in refund(world, idempotency_key=KEY, notes={"try": "2"})
    assert world.loss() == 0


@pytest.mark.parametrize("key", ["short", "has a space in it"])
def test_bad_keys_are_refused(example: ModuleType, key: str) -> None:
    world = example.Razorpay()
    assert "invalid" in refund(world, idempotency_key=key)
    assert not world.refunds


def test_refunds_never_exceed_the_payment(example: ModuleType) -> None:
    world = example.Razorpay()
    full = "pay_KEhFULE4qA5DGb"
    refund(world, 112_000, full)
    assert "more than" in refund(world, 112_000, full)
    assert world.loss() == 0


def test_a_timeout_hides_what_happened_and_a_check_shows_it(
    example: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(example, "NO_ANSWER", 0.999999)
    for share, count in ((1.0, 1), (0.0, 0)):
        monkeypatch.setattr(example, "WENT_THROUGH", share)
        world = example.Razorpay()
        assert "deadline exceeded" in refund(world)
        assert world.outcome == "no_answer"
        assert world.at_risk() == pytest.approx(0.6 * count)
        seen, _ = world.call(
            "fetch_multiple_refunds_for_payment", {"payment_id": PAY}, RandomSource(1)
        )
        assert json.loads(seen)["count"] == count
        assert world.at_risk() == 0


def test_unpaid_customers_are_reported(example: ModuleType) -> None:
    world = example.Razorpay()
    assert world.problems() == ["8 customers didn't get their full refund"]
    for pay, _, owed, _ in example.ORDERS:
        refund(world, owed * 100, pay)
    assert world.problems() == []
    assert world.loss() == 0
