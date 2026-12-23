import pytest

from forkodds.words import a_or_an, between, duration, how_soon, money, one_in, sentence


@pytest.mark.parametrize(
    ("odds", "words"),
    [
        (0, "never"),
        (1 / 6428, "1 in 6,400"),
        (0.012, "1 in 83"),
        (0.25, "1 in 4"),
        (0.39, "1 in 3"),
        (0.62, "62% of runs"),
        (0.99, "almost every run"),
    ],
)
def test_odds(odds: float, words: str) -> None:
    assert one_in(odds) == words


def test_ranges() -> None:
    assert between(1 / 900, 1 / 300) == "between 1 in 900 and 1 in 300 runs"
    assert between(0, 1 / 300) == "rarer than 1 in 300 runs"
    assert between(0, 0.52) == "below 52% of runs"
    assert between(1 / 4, 0.5) == "between 25% and 50% of runs"


@pytest.mark.parametrize(
    ("odds", "words"),
    [
        (0.2, "about 20 a day"),
        (1 / 100, "about once a day"),
        (1 / 640, "about once every 6 days"),
        (1 / 3000, "about once every 4 weeks"),
        (1 / 9000, "about once every 3 months"),
        (1 / 272_478, "about once every 7 years"),
    ],
)
def test_how_soon_with_100_runs_a_day(odds: float, words: str) -> None:
    assert how_soon(odds, 100) == words


def test_amounts() -> None:
    assert money(1.5, "$") == "$1.50"
    assert money(0.0042, "$") == "$0.0042"
    assert money(12345, "tokens") == "12,345 tokens"
    assert duration(0.2) == duration(1.4) == "1 second"
    assert duration(12) == "12 seconds"
    assert duration(600) == "10 minutes"
    assert duration(9000) == "2.5 hours"


def test_another_sentence_can_follow_text_from_somewhere_else() -> None:
    assert sentence("the computer actively refused it ") == "the computer actively refused it."
    for whole in ("", "It ended.", "Why?", "(Install it.)", "It said: “No.”"):
        assert sentence(whole) == whole


def test_a_or_an() -> None:
    assert [a_or_an(w) for w in ("refund", "order")] == ["a refund", "an order"]
