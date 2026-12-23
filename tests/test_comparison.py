import re

import pytest

from forkodds import cli
from forkodds.comparison import (
    CASES,
    DESK,
    DESK_BY_ORDER,
    best_stratified_gain,
    compare,
    tuned_stratified_gain,
)


def test_best_stratified_gain_matches_an_independent_calculation() -> None:
    # Worked out by an outside reviewer with separate code.
    assert best_stratified_gain(DESK) == pytest.approx(8.2, abs=0.05)
    assert best_stratified_gain(DESK_BY_ORDER) == pytest.approx(11.1, abs=0.05)


def test_tuning_costs_something_and_a_large_budget_approaches_the_ceiling() -> None:
    ceiling = best_stratified_gain(DESK)
    small, _ = tuned_stratified_gain(DESK, 5_000, seed=1)
    large, _ = tuned_stratified_gain(DESK, 5_000_000, seed=1)
    assert small < 0.8 * ceiling
    assert 0.9 * ceiling < large < ceiling


@pytest.mark.slow
def test_comparison_gives_known_gains_and_correct_estimates() -> None:
    rows = list(compare(repeats=60, seed=3, workers=4))
    assert [(row.problem, row.method_name) for row in rows] == [
        (case.problem, case.method_name) for case in CASES
    ]
    assert all(abs(row.standard_errors_off) < 4 for row in rows)
    assert all(row.gain_interval.low < row.gain < row.gain_interval.high for row in rows)
    gains = {(row.problem, row.method_name): row.gain for row in rows}
    # One sudden mistake is plain sampling in disguise, so its gain must be near 1.
    assert 0.5 < gains["One sudden mistake", "splitting"] < 1.8
    assert gains["Three visible slips", "splitting"] > 8
    assert gains["Useless danger score", "splitting"] < 1.2


def test_the_table_prints_every_case(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("forkodds.comparison.CASES", CASES[2:3])
    monkeypatch.setattr("sys.argv", ["forkodds", "validate", "--repeats", "20", "--workers", "1"])
    with pytest.raises(SystemExit) as finished:
        cli.main()
    assert finished.value.code in (None, 0)
    output = capsys.readouterr().out
    row = re.search(r"Three visible slips +splitting +0\.0864% +(0\.\d+)%", output)
    assert row
    assert float(row[1]) == pytest.approx(0.0864, abs=0.02)
    assert "8.2x if tuning" in output
