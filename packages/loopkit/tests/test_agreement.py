import math

import krippendorff
import numpy as np
import pytest

from loopkit.agreement import agreement_ci, gwet_ac, gwet_weights, krippendorff_alpha

# Reliability data from Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability":
# four observers (rows) by twelve units (columns), None where a value is missing.
K2011 = [
    [1, 2, 3, 3, 2, 1, 4, 1, 2, None, None, None],
    [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, None, 3],
    [None, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, None],
    [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, None],
]
UNITS = [list(col) for col in zip(*K2011, strict=True)]
PUBLISHED = {"nominal": 0.743, "ordinal": 0.815, "interval": 0.849, "ratio": 0.797}


@pytest.mark.parametrize("level", list(PUBLISHED))
def test_krippendorff_alpha_matches_published_worked_example(level):
    ours = krippendorff_alpha(UNITS, level=level)
    assert round(ours, 3) == PUBLISHED[level]
    ref = krippendorff.alpha(
        reliability_data=[[np.nan if x is None else x for x in row] for row in K2011],
        level_of_measurement=level,
    )
    assert ours == pytest.approx(ref, abs=1e-9)


def test_gwet_matches_published_irrcac_outputs_on_raw4raters():
    # Gwet's irrCAC vignettes print AC1 = 0.77544 (pa 0.8181818, pe 0.1903212) and quadratic
    # AC2 = 0.914 for cac.raw4raters, which is the Krippendorff (2011) data transposed.
    assert round(gwet_ac(UNITS), 5) == 0.77544
    assert round(gwet_ac(UNITS, weights="quadratic"), 3) == 0.914


def test_gwet_ac1_hand_worked_two_rater_example():
    # Eight agreeing units and two split units: pa = 0.8, prevalences 0.9 and 0.1,
    # pe = sum(pi * (1 - pi)) / (q - 1) = 0.18, AC1 = (0.8 - 0.18) / 0.82.
    table = [["a", "a"]] * 8 + [["a", "b"], ["b", "a"]]
    assert gwet_ac(table) == pytest.approx(0.62 / 0.82)


def test_gwet_ac1_is_one_under_perfect_agreement_and_handles_missing():
    table = [[1, 1, None], [2, 2, 2], [3, None, 3], [1, 1, 1]]
    assert gwet_ac(table) == pytest.approx(1.0)


def test_gwet_ac2_quadratic_weights_credit_near_misses():
    near = [[1, 2], [2, 3], [3, 3], [1, 1], [2, 2]]
    far = [[1, 3], [3, 1], [3, 3], [1, 1], [2, 2]]
    assert gwet_ac(near, weights="quadratic") > gwet_ac(far, weights="quadratic")
    assert gwet_ac(near, weights="quadratic") > gwet_ac(near)


def test_weight_matrices():
    w = gwet_weights([1, 2, 3], "quadratic")
    assert w[0, 2] == 0.0 and w[0, 1] == pytest.approx(0.75) and np.all(np.diag(w) == 1)
    lin = gwet_weights([1, 2, 3], "linear")
    assert lin[0, 1] == pytest.approx(0.5)
    ordw = gwet_weights(["low", "mid", "high"], "ordinal")
    assert ordw[0, 2] == 0.0 and ordw[0, 1] == pytest.approx(2 / 3)


def test_alpha_undefined_without_variation():
    with pytest.raises(ValueError):
        krippendorff_alpha([[1, 1], [1, 1]])


def test_agreement_ci_resamples_units_and_is_seeded():
    a = agreement_ci(UNITS, lambda t: krippendorff_alpha(t, "interval"), seed=3)
    b = agreement_ci(UNITS, lambda t: krippendorff_alpha(t, "interval"), seed=3)
    assert (a.low, a.high) == (b.low, b.high)
    assert a.low <= a.estimate <= a.high
    assert not math.isnan(a.low)
