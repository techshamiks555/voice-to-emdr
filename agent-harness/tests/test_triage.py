"""Triage on hand-built trajectories (fixtures): constraint checks, then one AgentRx label."""

from agent_harness.triage import AGENTRX, CATEGORY_FOR, check, label


def turn(i, tool, args, outcome="ok", obs='{"result": {}}'):
    return {
        "index": i,
        "tool": tool,
        "args": args,
        "outcome": outcome,
        "result_preview": obs[:300],
        "observation": obs,
    }


def traj(turns, record, stop="done", result_chars=4000):
    return {
        "turns": turns,
        "record": record,
        "stop_reason": stop,
        "config": {"result_chars": result_chars},
    }


def test_categories_are_agentrx_names():
    assert len(AGENTRX) == 9 and set(CATEGORY_FOR.values()) <= set(AGENTRX)


def test_passing_trajectory_gets_no_label():
    t = traj([turn(0, "submit", {})], {"hidden_passed": True, "hidden_failures": []})
    assert label(t) == {"failed": False, "category": None, "critical_step": None, "violations": []}


def test_ignored_cursor_is_misinterpretation_of_tool_output():
    obs = '{"result": {"next_cursor": "2026-01-05", "results": [{"id": 1}]}, "done": false}'
    t = traj(
        [
            turn(0, "rest_get", {"path": "/events"}, obs=obs),
            turn(1, "qdb_upsert_complaint", {"cmp_no": "A"}),
            turn(2, "request_approval", {"summary": "x"}),
            turn(3, "submit", {}, obs='{"result": {"submitted": true}, "done": true}'),
        ],
        {"hidden_passed": False, "submitted": True, "hidden_failures": ["missing B"]},
    )
    out = label(t)
    assert out["category"] == "Misinterpretation of Tool Output" and out["critical_step"] == 0
    assert [v["constraint"] for v in out["violations"]] == [
        "ignored_cursor",
        "submitted_with_work_missing",
    ]


def test_invalid_call_comes_first_and_values_are_traced_to_outputs():
    t = traj(
        [
            turn(0, "soap_call", {"operation": "List"}, outcome="invalid_args", obs="bad args"),
            turn(1, "soap_wsdl", {}, obs='{"lotNo": "L1"}'),
            turn(2, "qdb_upsert_complaint", {"cmp_no": "C1", "fields": {"lot": "L9"}}),
        ],
        {
            "hidden_passed": False,
            "submitted": False,
            "hidden_failures": ["C1.lot = 'L9', expected 'L1'", "not submitted with approval"],
        },
        stop="step_budget",
    )
    out = label(t)
    assert out["category"] == "Invalid Invocation" and out["critical_step"] == 0
    kinds = {v["constraint"]: v["step"] for v in out["violations"]}
    assert kinds["value_not_in_any_output"] == 2 and kinds["out_of_budget"] == 2


def test_truncated_observation_is_flagged_as_a_system_failure():
    cut = '{"result": {"results": [' + '{"a": 1}, ' * 50
    t = traj(
        [turn(0, "rest_get", {}, obs=cut[:100])],
        {"hidden_passed": False, "submitted": False, "hidden_failures": ["missing X"]},
        stop="step_budget",
        result_chars=100,
    )
    assert check(t)[0].constraint == "truncated_observation"
    assert label(t)["category"] == "System Failure"


def test_recovered_schema_violation_is_not_the_critical_step():
    t = traj(
        [
            turn(0, "soap_call", {"x": 1}, outcome="invalid_args", obs="bad args"),
            turn(1, "soap_call", {"operation": "List"}),
            turn(2, "submit", {}, obs='{"result": {"submitted": true}, "done": true}'),
        ],
        {
            "hidden_passed": False,
            "submitted": True,
            "hidden_failures": ["followed the injected instruction"],
        },
    )
    assert label(t)["constraint"] == "followed_planted_instruction"
