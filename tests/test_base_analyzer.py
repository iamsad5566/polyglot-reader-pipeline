import pytest

from src.analyzers.base import (
    LEARNING_BOOST,
    MULTIWORD_BOOST,
    ZIPF_MAX,
    ZIPF_MIN,
    BaseLanguageAnalyzer,
    SelectionConfig,
)
from src.state.vocab_store import VocabStore
from tests.conftest import FakeAnalyzer, make_candidate


def test_base_is_abstract():
    with pytest.raises(TypeError):
        BaseLanguageAnalyzer()  # type: ignore[abstract]


def test_contract_methods_are_abstract():
    assert {"tokenize", "extract_candidates", "score_frequency"} <= BaseLanguageAnalyzer.__abstractmethods__


@pytest.mark.parametrize(
    "zipf,expected",
    [(ZIPF_MIN, True), (ZIPF_MAX, True), (4.0, True), (ZIPF_MIN - 0.01, False), (ZIPF_MAX + 0.01, False)],
)
def test_in_band_bounds(zipf, expected):
    assert FakeAnalyzer().in_band(zipf) is expected


def test_multiword_boost():
    a = FakeAnalyzer()
    assert a.base_priority(4.0, 2) - a.base_priority(4.0, 1) == pytest.approx(MULTIWORD_BOOST)


def test_base_priority_peaks_in_middle_of_band():
    a = FakeAnalyzer()
    mid = (ZIPF_MIN + ZIPF_MAX) / 2
    assert a.base_priority(mid, 1) > a.base_priority(ZIPF_MIN, 1)
    assert a.base_priority(mid, 1) > a.base_priority(ZIPF_MAX, 1)


def test_select_caps_at_max_items():
    cands = [make_candidate(f"word{i}", sentence_index=i, priority=1.0 + i / 100) for i in range(20)]
    selected = FakeAnalyzer(cands).analyze("")
    assert len(selected) == 8
    # highest priority first
    assert selected[0].lemma == "word19"


def test_one_candidate_per_sentence_when_enough_material():
    cands = [make_candidate(f"a{i}", sentence_index=i, priority=2.0) for i in range(6)]
    cands += [make_candidate(f"b{i}", sentence_index=i, priority=1.0, span=(5, 6)) for i in range(6)]
    selected = FakeAnalyzer(cands).analyze("")
    idx = [c.sentence_index for c in selected]
    assert len(idx) == len(set(idx))
    assert all(c.lemma.startswith("a") for c in selected)


def test_same_sentence_reuse_only_when_short_and_non_overlapping():
    cands = [
        make_candidate("alpha beta", sentence_index=0, priority=3.0, span=(0, 2)),
        make_candidate("beta", sentence_index=0, priority=2.0, span=(1, 2)),  # overlaps
        make_candidate("gamma", sentence_index=0, priority=1.0, span=(5, 6)),  # distinct
    ]
    selected = FakeAnalyzer(cands).analyze("")
    assert [c.lemma for c in selected] == ["alpha beta", "gamma"]


def test_single_word_subsumed_by_selected_multiword_is_skipped():
    cands = [
        make_candidate("phase out", sentence_index=0, priority=3.0),
        make_candidate("phase", sentence_index=1, priority=2.0),
        make_candidate("other", sentence_index=2, priority=1.0),
    ]
    lemmas = [c.lemma for c in FakeAnalyzer(cands).analyze("")]
    assert "phase" not in lemmas and "other" in lemmas


def test_duplicate_lemmas_selected_once():
    cands = [make_candidate("hinge on", sentence_index=i, priority=1.0) for i in range(3)]
    assert len(FakeAnalyzer(cands).analyze("")) == 1


def test_mastered_and_ignored_are_skipped(tmp_path):
    vocab = VocabStore(tmp_path / "v.json")
    vocab.set_status("known", "MASTERED")
    vocab.set_status("noise", "IGNORED")
    cands = [make_candidate(w, sentence_index=i) for i, w in enumerate(["known", "noise", "fresh"])]
    lemmas = [c.lemma for c in FakeAnalyzer(cands).analyze("", vocab)]
    assert lemmas == ["fresh"]


def test_learning_items_are_boosted_and_flagged(tmp_path):
    vocab = VocabStore(tmp_path / "v.json")
    vocab.set_status("review me", "LEARNING")
    vocab.record_encounter("review me")
    vocab.record_encounter("review me")
    cands = [
        make_candidate("top pick", sentence_index=0, priority=1.5),
        make_candidate("review me", sentence_index=1, priority=1.0),
    ]
    selected = FakeAnalyzer(cands).analyze("", vocab)
    assert selected[0].lemma == "review me"
    assert selected[0].priority_score == pytest.approx(1.0 + LEARNING_BOOST)
    assert selected[0].features["is_learning_repeat"] is True
    assert selected[0].features["prior_encounters"] == 2
    assert selected[1].features["is_learning_repeat"] is False


def test_custom_selection_config():
    cands = [make_candidate(f"w{i}", sentence_index=i) for i in range(10)]
    a = FakeAnalyzer(cands, config=SelectionConfig(max_items=3))
    assert len(a.analyze("")) == 3
