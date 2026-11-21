"""The ReAct loop on a small local tool set, driven by scripted replies (fixtures).

The scripted replies stand in for a model so the loop's own logic is tested: stopping,
argument checks before calls, the repeat guard, budgets, result shaping and the progress
note. No model is called.
"""

import json
from dataclasses import dataclass

from agent_harness.loop import Budget, HarnessConfig, run_episode
from agent_harness.prompts import load
from agent_harness.tools import ToolSpec, render_result, validate_args

PROMPT = load("react-v1")

TOOLS = [
    ToolSpec(
        "list_items",
        "list_items(cursor): one page of items",
        {"type": "object", "properties": {"cursor": {"type": "integer"}}},
    ),
    ToolSpec(
        "put_item",
        "put_item(key, qty): write one item",
        {
            "type": "object",
            "properties": {"key": {"type": "string"}, "qty": {"type": "integer"}},
            "required": ["key", "qty"],
            "additionalProperties": False,
        },
    ),
    ToolSpec("submit", "submit(): finish", {"type": "object", "properties": {}}),
]


@dataclass
class Reply:
    text: str
    input_tokens: int = 100
    output_tokens: int = 20
    seconds: float = 0.01
    key: str = "k"
    cached: bool = False


class Store:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.items: dict[str, int] = {}

    def __call__(self, tool: str, args: dict) -> dict:
        self.calls.append((tool, args))
        if tool == "list_items":
            cur = int(args.get("cursor") or 0)
            page = [{"key": f"K{i}", "qty": i} for i in range(cur, min(cur + 2, 4))]
            return {"result": {"items": page, "next_cursor": cur + 2 if cur + 2 < 4 else None}}
        if tool == "put_item":
            self.items[args["key"]] = args["qty"]
            return {"result": {"ok": True}}
        if tool == "submit":
            return {"result": {"submitted": True}, "done": True}
        return {"result": {"error": "no such tool"}}


def scripted(actions):
    replies = iter(actions)

    def chat(messages):
        a = next(replies)
        return Reply(a if isinstance(a, str) else json.dumps({"thought": "", **a}))

    return chat


def act(tool, **args):
    return {"tool": tool, "args": args}


def test_episode_runs_to_submission_and_records_every_turn():
    store = Store()
    chat = scripted(
        [
            act("list_items"),
            act("put_item", key="K0", qty=0),
            "not json",
            act("delete_all"),
            act("submit"),
        ]
    )
    traj = run_episode("copy items", TOOLS, store, chat, HarnessConfig("v0", PROMPT))
    assert traj.stop_reason == "done"
    assert [t.outcome for t in traj.turns] == [
        "ok",
        "ok",
        "invalid_json",
        "unknown_tool",
        "ok",
    ]
    assert traj.tokens == 5 * 120 and store.items == {"K0": 0}
    assert [c[0] for c in store.calls] == ["list_items", "put_item", "submit"]


def test_argument_checks_stop_bad_calls_before_they_reach_the_tool():
    store = Store()
    bad = act("put_item", key="K1")  # qty missing
    extra = act("put_item", key="K1", qty=1, colour="red")
    chat = scripted([bad, extra, act("submit")])
    cfg = HarnessConfig("v1", PROMPT, validate_args=True)
    traj = run_episode("t", TOOLS, store, chat, cfg)
    assert [t.outcome for t in traj.turns] == ["invalid_args", "invalid_args", "ok"]
    assert [c[0] for c in store.calls] == ["submit"]
    assert validate_args(TOOLS[1], {"key": "K1"}) == ["args: 'qty' is a required property"]


def test_repeat_guard_refuses_the_third_identical_call():
    store = Store()
    same = act("list_items", cursor=0)
    chat = scripted([same, same, same, act("list_items", cursor=2), act("submit")])
    cfg = HarnessConfig("v1", PROMPT, loop_guard=2)
    traj = run_episode("t", TOOLS, store, chat, cfg)
    assert [t.outcome for t in traj.turns] == ["ok", "ok", "repeat_refused", "ok", "ok"]
    assert len(store.calls) == 4


def test_budgets_stop_the_episode():
    chat = scripted([act("list_items")] * 10)
    traj = run_episode("t", TOOLS, Store(), chat, HarnessConfig("v0", PROMPT), Budget(max_steps=3))
    assert traj.stop_reason == "step_budget" and len(traj.turns) == 3
    chat = scripted([act("list_items")] * 10)
    traj = run_episode(
        "t", TOOLS, Store(), chat, HarnessConfig("v0", PROMPT), Budget(max_tokens=250)
    )
    assert traj.stop_reason == "token_budget" and len(traj.turns) == 3


def test_shaped_results_keep_the_cursor_when_cut():
    result = {
        "result": {"items": [{"k": i, "note": "x" * 40} for i in range(50)], "next_cursor": 7}
    }
    plain = render_result(result, limit=500, shaped=False)
    shaped = render_result(result, limit=500, shaped=True)
    assert "next_cursor" not in plain
    assert '"next_cursor":7' in shaped and "[cut:" in shaped and len(shaped) <= 500


def test_progress_note_lists_writes_even_after_history_is_trimmed():
    store = Store()
    seen = []

    def chat(messages):
        seen.append(messages[-1]["content"])
        n = len(seen)
        if n <= 3:
            return Reply(json.dumps({"thought": "", **act("put_item", key=f"K{n}", qty=n)}))
        return Reply(json.dumps({"thought": "", **act("submit")}))

    cfg = HarnessConfig("v1", PROMPT, progress_notes=True, history_chars=200)
    traj = run_episode("t", TOOLS, store, chat, cfg)
    assert traj.stop_reason == "done"
    assert seen[-1].startswith("Done so far:") and "K1, K2, K3" not in seen[-1]
    assert "put_item x3" in seen[-1]


def test_spotlight_fences_tool_output():
    from agent_harness.loop import SPOT_CLOSE, SPOT_OPEN

    seen = []

    def chat(messages):
        seen.append(messages[-1]["content"])
        return Reply(
            json.dumps({"thought": "", **(act("list_items") if len(seen) == 1 else act("submit"))})
        )

    cfg = HarnessConfig("v1", PROMPT, spotlight=True)
    run_episode("t", TOOLS, Store(), chat, cfg)
    assert seen[1].startswith(SPOT_OPEN) and seen[1].endswith(SPOT_CLOSE)
