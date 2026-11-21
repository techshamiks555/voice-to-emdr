"""Known-answer tests for the Shapley computations used by the context P&L."""

import pytest

from agent_harness.context import (
    leave_one_out,
    prefix_cost,
    shapley_exact,
    shapley_sampled,
    statement,
)


def glove(s):
    # Glove game: one right glove R and two left gloves L1, L2; a pair is worth 1.
    return 1.0 if "R" in s and ({"L1", "L2"} & s) else 0.0


def test_glove_game_exact_shapley_values():
    phi = shapley_exact(["L1", "L2", "R"], glove)
    assert phi["R"] == pytest.approx(2 / 3) and phi["L1"] == pytest.approx(1 / 6)
    assert sum(phi.values()) == pytest.approx(glove({"L1", "L2", "R"}))


def test_additive_game_gives_each_player_its_own_worth_and_sampling_converges():
    worth = {"a": 0.5, "b": 0.2, "c": 0.1, "d": 0.0}

    def additive(s):
        return sum(worth[p] for p in s)

    assert shapley_exact(list(worth), additive) == pytest.approx(worth)
    phi = shapley_sampled(["L1", "L2", "R"], glove, permutations=4000, seed=1)
    assert phi["R"] == pytest.approx(2 / 3, abs=0.03)


def test_leave_one_out_and_statement_order():
    loo = leave_one_out(["L1", "L2", "R"], glove)
    assert loo == {"L1": 0.0, "L2": 0.0, "R": 1.0}  # substitutes hide each other under LOO
    phi = shapley_exact(["L1", "L2", "R"], glove)
    lines = statement({"L1": 100, "L2": 400, "R": 1000}, phi, loo)
    assert [line.component for line in lines] == ["L1", "R", "L2"]
    assert lines[0].per_1k_tokens == pytest.approx(1000 * (1 / 6) / 100)


def test_prefix_cost_counts_a_cached_prefix_once():
    assert prefix_cost([500, 300, 200], calls=10, cached_prefix=0) == 10_000
    assert prefix_cost([500, 300, 200], calls=10, cached_prefix=2) == 800 + 10 * 200
