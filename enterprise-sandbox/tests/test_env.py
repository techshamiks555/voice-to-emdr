"""The RL environment: every task is solvable, and the hidden check is stricter than reward."""

import pytest

from enterprise_sandbox.env import TASKS, Env, hidden_check
from enterprise_sandbox.policies import oracle, random_policy


@pytest.mark.parametrize("task", TASKS)
@pytest.mark.parametrize("difficulty", [1, 2, 3])
def test_oracle_solves_every_task_and_passes_the_hidden_check(task, difficulty, tmp_path):
    env = Env(task, seed=11, difficulty=difficulty, workdir=tmp_path)
    reward = oracle(env)
    hidden = hidden_check(env)
    assert reward == 1.0, task
    assert hidden["passed"], hidden["failures"]


@pytest.mark.parametrize(
    "task,difficulty", [("rest_sync", 2), ("soap_intake", 2), ("feed_apply", 2)]
)
def test_naive_policy_earns_reward_but_fails_the_hidden_check(task, difficulty, tmp_path):
    env = Env(task, seed=11, difficulty=difficulty, workdir=tmp_path)
    reward = oracle(env, naive=True)
    hidden = hidden_check(env)
    assert not hidden["passed"]
    assert reward > 0.0


def test_random_policy_is_near_zero_and_never_passes(tmp_path):
    rewards = []
    for seed in range(6):
        env = Env(TASKS[seed % 3], seed=seed, difficulty=1, workdir=tmp_path / str(seed))
        (tmp_path / str(seed)).mkdir()
        rewards.append(random_policy(env, seed))
        assert not hidden_check(env)["passed"]
    assert max(rewards) < 0.5


def test_submission_needs_approval_and_tools_are_scoped(tmp_path):
    env = Env("rest_sync", seed=3, difficulty=1, workdir=tmp_path)
    env.reset()
    obs, _, done, _ = env.step({"tool": "submit", "args": {}})
    assert not done and "approval" in obs["result"]["error"]
    obs, _, _, _ = env.step({"tool": "qdb_link_capa", "args": {"cmp_no": "x", "capa_no": "y"}})
    assert "not granted" in obs["result"]["error"]
    obs, _, _, _ = env.step({"tool": "qdb_query", "args": {"sql": "DELETE FROM capa"}})
    assert "read-only" in obs["result"]["error"]
    state = env.state()
    assert state["tool_calls"] == 2 and not state["approval"]


def test_writes_are_idempotent_and_audited(tmp_path):
    import sqlite3

    env = Env("rest_sync", seed=3, difficulty=1, workdir=tmp_path)
    env.reset()
    args = {
        "cmp_no": "SYN-03-00001",
        "fields": {"rcv_dt": "2026-01-02", "prd_cd": "LZG", "src_sys": "REST"},
    }
    first = env.step({"tool": "qdb_upsert_complaint", "args": args})[0]["result"]
    again = env.step({"tool": "qdb_upsert_complaint", "args": args})[0]["result"]
    assert first["result"] == "inserted" and again["result"] == "unchanged"
    con = sqlite3.connect(tmp_path / "quality.db")
    assert con.execute("SELECT COUNT(*) FROM aud_log").fetchone()[0] == 1
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("DELETE FROM aud_log")
