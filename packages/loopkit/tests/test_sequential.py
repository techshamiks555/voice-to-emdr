import numpy as np
import pytest

from loopkit.sequential import BettingEProcess, paired_regression_eprocess


def test_capital_with_fixed_bets_known_answer():
    ep = BettingEProcess(m=0.5)
    for _ in range(3):
        ep.update(1.0, bet=1.0)
    assert ep.capital == pytest.approx(1.5**3)
    ep.update(0.0, bet=1.0)
    assert ep.capital == pytest.approx(1.5**3 * 0.5)


def test_bets_outside_the_safe_range_are_refused():
    ep = BettingEProcess(m=0.5)
    with pytest.raises(ValueError):
        ep.update(0.5, bet=2.0)
    with pytest.raises(ValueError):
        ep.update(1.5)


def test_type_one_error_is_controlled_under_the_null():
    rng = np.random.default_rng(2024)
    rejections = 0
    sims = 600
    for _ in range(sims):
        xs = rng.integers(0, 2, size=300).astype(float)
        rejections += BettingEProcess(m=0.5, alpha=0.05).run(xs).rejected
    # Ville's inequality bounds the rate by alpha; allow Monte Carlo slack.
    assert rejections / sims <= 0.05 + 0.02


def test_detects_a_real_shift_early():
    rng = np.random.default_rng(1)
    stops = []
    for _ in range(50):
        xs = (rng.random(400) < 0.75).astype(float)
        res = BettingEProcess(m=0.5, alpha=0.05).run(xs)
        assert res.rejected
        stops.append(res.stopped_at)
    assert np.median(stops) < 100


def test_paired_regression_eprocess():
    worse = paired_regression_eprocess([1.0] * 40, [0.0] * 40)
    assert worse.rejected and worse.stopped_at is not None
    same = paired_regression_eprocess([0.8] * 40, [0.8] * 40)
    assert not same.rejected
    better = paired_regression_eprocess([0.0] * 40, [1.0] * 40)
    assert not better.rejected
