"""Known-answer tests for WER and critical-token accuracy."""

import pytest

from voice_intake.wer import (
    compact,
    corpus_wer,
    critical_token_accuracy,
    edits,
    identifier_found,
    normalise,
    utterance_edits,
)


def test_textbook_alignment_counts():
    # "the cat sat on the mat" -> "the cat sit on mat": one substitution, one deletion.
    e = utterance_edits("The cat sat on the mat.", "the cat sit on mat")
    assert (e.substitutions, e.deletions, e.insertions, e.reference_words) == (1, 1, 0, 6)
    assert e.wer == pytest.approx(2 / 6)
    e = edits(["a", "b"], ["a", "x", "b", "c"])
    assert (e.substitutions, e.deletions, e.insertions) == (0, 0, 2) and e.wer == 1.0
    assert edits([], []).reference_words == 0


def test_normalisation_and_identifier_forms():
    assert normalise("Lot L-4471, serial S/88.") == ["lot", "l", "4471", "serial", "s", "88"]
    assert compact("L four four seven one") == compact("l 4471") == "l4471"
    assert identifier_found("LT92559", "the lot is L T nine two five five nine")
    assert not identifier_found("LT92559", "the lot is L T nine two five five")


def test_corpus_wer_is_a_ratio_of_sums_with_an_interval():
    pairs = [("one two three four", "one two three four"), ("a b", "a c")]
    point, iv = corpus_wer(pairs, seed=1)
    assert point == pytest.approx(1 / 6)
    assert iv.low <= point <= iv.high and iv.n == 2


def test_critical_token_accuracy_uses_wilson():
    iv = critical_token_accuracy([("A1", "a 1"), ("B2", "b three")])
    assert iv.estimate == 0.5 and iv.method.lower().startswith("wilson")


def test_identifier_must_match_whole_words_exactly():
    assert identifier_found("L4471", "the lot is L 4 4 7 1")
    assert identifier_found("L4471", "l four four seven one, yes")
    assert not identifier_found("L42", "all 42 of them")
    assert not identifier_found("345", "serial 12345")
    assert not identifier_found("4512", "lot 14512")
    assert not identifier_found("12", "dated 2012")
