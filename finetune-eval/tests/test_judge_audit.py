"""Judge protocol and preference audit on small hand-made data (no model calls)."""

from dataclasses import dataclass

import pytest

from finetune_eval import judge, prefaudit
from finetune_eval.mtbench import Item


def item(key_q=81, la="short", lb="a much longer answer with more detail", turn=1):
    return Item(
        key_q,
        "model-x",
        "model-y",
        turn,
        (("user", "q1"), ("assistant", la)),
        (("user", "q1"), ("assistant", lb)),
    )


def test_render_puts_answers_in_the_requested_order():
    it = item()
    ab = judge.render(it, swap=False)[1]["content"]
    ba = judge.render(it, swap=True)[1]["content"]
    assert ab.index("short") < ab.index("much longer")
    assert ba.index("much longer") < ba.index("short")


def test_verdict_mapping_and_reconciliation():
    assert judge.parse_verdict('{"verdict": "B"}') == "B"
    assert judge.parse_verdict("verdict: tie") == "tie"
    assert judge.parse_verdict("no idea") is None
    assert judge.to_winner("A", swap=False) == "model_a"
    assert judge.to_winner("A", swap=True) == "model_b"
    assert judge.reconcile("model_a", "model_a") == "model_a"
    assert judge.reconcile("model_a", "model_b") == "tie"  # order-dependent
    assert judge.reconcile(None, "model_a") == "tie"


@dataclass
class Reply:
    text: str
    cached: bool = False
    seconds: float = 0.0
    input_tokens: int = 1
    output_tokens: int = 1


def test_position_bias_and_length_probe_on_a_biased_scripted_judge():
    items = {f"k{i}": item(81 + i) for i in range(10)}
    rows = []

    def always_first(messages, seed):
        return Reply('{"verdict": "A"}')

    def collect(row):
        rows.append(row)

    judge.run_judge(always_first, list(items.values()), [0], collect)
    labels = judge.labels_from_rows("biased", rows)
    pos = judge.position_bias(labels)
    assert pos["flip_rate"] == 1.0 and pos["first_position_win_rate"] == 1.0
    assert set(labels.final.values()) == {"tie"}
    longer = {k: "model_b" for k in items}
    assert judge.longer_win_rate(
        {it.key: w for it, w in zip(items.values(), longer.values(), strict=True)},
        {it.key: it for it in items.values()},
    ) == (1.0, 10)


def test_agreement_is_perfect_when_the_judge_matches_humans():
    labels = {"a": "model_a", "b": "model_b", "c": "tie", "d": "model_a"}
    votes = [{"item": k, "judge": "h", "winner": w} for k, w in labels.items()]
    votes += [{"item": "a", "judge": "h2", "winner": "model_a"}]
    res = judge.agreement(labels, votes, seed=1)
    assert res["ac2"].estimate == pytest.approx(1.0) and res["exact"] == 1.0


def test_error_dependence_of_identical_judges_gives_one_effective_judge():
    truth = {k: "model_a" for k in "abcdef"}
    a = {"a": "model_b", "b": "model_b", "c": "model_a", "d": "model_a", "e": "tie", "f": "model_a"}
    dep = judge.error_dependence(a, dict(a), truth)
    assert dep["error_correlation"] == pytest.approx(1.0)
    assert dep["effective_judges"] == pytest.approx(1.0)


def test_prefaudit_finds_planted_length_position_and_format_bias():
    pairs = [
        prefaudit.Pair(f"q{i}", "- point one\n- point two, much longer and **bold**", "short", True)
        for i in range(30)
    ]
    pairs += [prefaudit.Pair("dup", "same text here", "same text here!", False)]
    a = prefaudit.audit(pairs)
    assert a.rates["chosen_is_longer"].estimate == pytest.approx(30 / 31)
    assert a.rates["chosen_has_list_when_only_one_does"].estimate == 1.0
    assert a.rates["chosen_shown_first"].estimate == pytest.approx(30 / 31)
    assert a.rates["near_duplicate_pair"].estimate == pytest.approx(1 / 31)
    assert a.counts["duplicate_prompts"] == 0
    assert "| chosen_is_longer |" in prefaudit.card("planted", a, "test")
