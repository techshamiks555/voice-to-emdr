import math

import numpy as np
import pytest
from scipy import stats as sps

from loopkit import stats


def test_bootstrap_constant_data_gives_degenerate_interval():
    ci = stats.bootstrap_ci([0.7] * 50, seed=1)
    assert ci.estimate == pytest.approx(0.7)
    assert ci.low == pytest.approx(0.7) and ci.high == pytest.approx(0.7)
    assert ci.n_resamples == 10_000 and ci.seed == 1


def test_bootstrap_is_seeded():
    x = np.random.default_rng(0).normal(size=80)
    a, b, c = (stats.bootstrap_ci(x, seed=s) for s in (5, 5, 6))
    assert (a.low, a.high) == (b.low, b.high)
    assert (a.low, a.high) != (c.low, c.high)


def test_bootstrap_agrees_with_scipy_percentile_reference():
    x = np.random.default_rng(42).normal(loc=1.0, size=200)
    ours = stats.bootstrap_ci(x, seed=3)
    ref = sps.bootstrap(
        (x,), np.mean, n_resamples=10_000, method="percentile", rng=np.random.default_rng(3)
    ).confidence_interval
    assert ours.low == pytest.approx(ref.low, abs=0.02)
    assert ours.high == pytest.approx(ref.high, abs=0.02)


def test_too_few_resamples_is_refused_unless_explicit():
    with pytest.raises(ValueError, match="below the minimum"):
        stats.bootstrap_ci([1.0, 2.0], seed=0, n_resamples=500)
    ci = stats.bootstrap_ci([1.0, 2.0], seed=0, n_resamples=500, min_resamples=500)
    assert ci.n_resamples == 500


def test_paired_bootstrap_identical_systems():
    a = np.random.default_rng(1).random(60)
    res = stats.paired_bootstrap(a, a, seed=2)
    assert res.estimate == 0.0
    assert res.interval.low == 0.0 and res.interval.high == 0.0
    assert res.p_value == 1.0
    assert res.interval_contains_zero


def test_paired_bootstrap_detects_a_clear_shift():
    rng = np.random.default_rng(7)
    b = rng.random(100)
    a = np.clip(b + 0.2 + rng.normal(scale=0.05, size=100), 0, None)
    res = stats.paired_bootstrap(a, b, seed=9)
    assert res.estimate == pytest.approx(float(np.mean(a - b)))
    assert res.interval.low > 0.1
    assert res.p_value < 0.001


def test_paired_bootstrap_metric_matches_vectorised_version_for_the_mean():
    rng = np.random.default_rng(11)
    a, b = rng.random(40), rng.random(40)
    vec = stats.paired_bootstrap(a, b, seed=4)
    gen = stats.paired_bootstrap_metric(40, lambda i: float(a[i].mean() - b[i].mean()), seed=4)
    assert gen.estimate == pytest.approx(vec.estimate)
    assert gen.interval.low == pytest.approx(vec.interval.low)
    assert gen.interval.high == pytest.approx(vec.interval.high)


def test_paired_permutation_exact_worked_example():
    # Differences (1, 2, 3): of the 8 sign patterns only (+,+,+) and (-,-,-) reach |mean| >= 2.
    p = stats.paired_permutation_test([1.0, 2.0, 3.0], [0.0, 0.0, 0.0], seed=0)
    assert p == pytest.approx(2 / 8)


def test_paired_permutation_agrees_with_scipy_reference():
    rng = np.random.default_rng(5)
    b = rng.random(30)
    a = b + rng.normal(0.05, 0.1, size=30)
    ours = stats.paired_permutation_test(a, b, seed=1)
    ref = sps.permutation_test(
        (a, b),
        lambda x, y: np.mean(x - y),
        permutation_type="samples",
        n_resamples=10_000,
        alternative="two-sided",
        rng=np.random.default_rng(1),
    ).pvalue
    assert ours == pytest.approx(ref, abs=0.02)


def test_binomial_intervals():
    w = stats.wilson_interval(8, 10)
    assert (round(w.low, 4), round(w.high, 4)) == (0.4902, 0.9433)
    cp = stats.clopper_pearson(0, 20)
    assert cp.low == 0.0
    assert round(cp.high, 4) == 0.1684


def test_zero_count_upper_bound_known_answers():
    # 1 - 0.05 ** (1 / n): about 13.9% for 0 of 20 and 2.95% for 0 of 100.
    assert stats.zero_count_upper_bound(20).high == pytest.approx(1 - 0.05 ** (1 / 20))
    assert round(stats.zero_count_upper_bound(20).high, 4) == 0.1391
    assert round(stats.zero_count_upper_bound(100).high, 4) == 0.0295
    assert stats.rule_of_three(100) == pytest.approx(0.03)


def test_pass_hat_k_and_pass_at_k():
    assert stats.pass_hat_k(4, 2, 2) == pytest.approx(1 / 6)
    assert stats.pass_hat_k(5, 5, 5) == 1.0
    assert stats.pass_hat_k(5, 4, 5) == 0.0
    assert stats.pass_at_k(4, 2, 2) == pytest.approx(5 / 6)
    assert stats.pass_hat_k(10, 7, 1) == pytest.approx(0.7)
    ci = stats.pass_hat_k_ci([5, 3, 0, 5], trials=5, k=3, seed=0)
    expected = np.mean([1.0, math.comb(3, 3) / math.comb(5, 3), 0.0, 1.0])
    assert ci.estimate == pytest.approx(expected)
    assert ci.low <= ci.estimate <= ci.high


def test_latency_percentiles_single_and_multi_run():
    rng = np.random.default_rng(3)
    runs = [list(rng.gamma(2.0, 50.0, size=200)) for _ in range(5)]
    multi = stats.latency_percentiles(runs, seed=1)
    single = stats.latency_percentiles(runs[:1], seed=1)
    assert "cluster" in multi[95.0].method and "single run" in single[95.0].method
    assert multi[50.0].low <= multi[50.0].estimate <= multi[50.0].high
    assert multi[95.0].estimate > multi[50.0].estimate
    const = stats.latency_percentiles([[10.0] * 20, [10.0] * 20], seed=0)
    assert const[95.0].low == const[95.0].high == 10.0


def test_ratio_bootstrap_estimate_is_the_ratio_of_sums_and_constant_ratios_collapse():
    from loopkit.stats import ratio_bootstrap_ci

    ci = ratio_bootstrap_ci([1, 2, 3], [2, 4, 6], seed=1)
    assert ci.estimate == pytest.approx(0.5)
    assert (ci.low, ci.high) == (pytest.approx(0.5), pytest.approx(0.5))
    mixed = ratio_bootstrap_ci([0, 3, 1, 0], [2, 3, 4, 1], seed=1)
    assert mixed.estimate == pytest.approx(0.4)
    assert mixed.low <= 0.4 <= mixed.high
    assert mixed == ratio_bootstrap_ci([0, 3, 1, 0], [2, 3, 4, 1], seed=1)
    with pytest.raises(ValueError):
        ratio_bootstrap_ci([0, 0], [0, 0], seed=1)


def test_correlation_bootstrap_known_answers():
    from loopkit.stats import correlation_bootstrap_ci

    a = [0, 1, 0, 1, 1, 0, 1, 0]
    same = correlation_bootstrap_ci(a, a, seed=3)
    assert same.estimate == pytest.approx(1.0)
    assert same.low == pytest.approx(1.0) and same.high == pytest.approx(1.0)
    flipped = correlation_bootstrap_ci(a, [1 - v for v in a], seed=3)
    assert flipped.estimate == pytest.approx(-1.0) and flipped.high == pytest.approx(-1.0)
    x = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
    y = [0.0, 2.0, 1.0, 4.0, 3.0, 6.0, 5.0, 7.0]
    ci = correlation_bootstrap_ci(x, y, seed=3)
    assert ci.estimate == pytest.approx(np.corrcoef(x, y)[0, 1])
    assert ci.low <= ci.estimate <= ci.high
