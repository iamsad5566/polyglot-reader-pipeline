import pytest

from src.analyzers import get_analyzer
from src.analyzers.base import BaseLanguageAnalyzer, ZIPF_MAX, ZIPF_MIN
from src.state.vocab_store import VocabStore
from tests.conftest import SAMPLE_ARTICLE

REQUIRED_FEATURES = {
    "zipf_score",
    "word_count",
    "pos_pattern",
    "sentence_length",
    "clause_depth",
    "is_learning_repeat",
    "prior_encounters",
    "candidate_type",
    "feature_version",
}


@pytest.fixture(scope="module")
def sample_text():
    return SAMPLE_ARTICLE.read_text(encoding="utf-8")


def test_implements_base_contract(en_analyzer):
    assert isinstance(en_analyzer, BaseLanguageAnalyzer)
    assert en_analyzer.lang == "en"


def test_get_analyzer_factory():
    pytest.importorskip("en_core_web_sm")
    assert get_analyzer("en").lang == "en"
    with pytest.raises(ValueError):
        get_analyzer("klingon")


def test_tokenize(en_analyzer):
    assert en_analyzer.tokenize("They doubled down on it.") == ["They", "doubled", "down", "on", "it", "."]


def test_score_frequency_ordering(en_analyzer):
    assert en_analyzer.score_frequency("the") > ZIPF_MAX
    assert en_analyzer.score_frequency("zygomorphic") < ZIPF_MIN
    assert ZIPF_MIN <= en_analyzer.score_frequency("hinge") <= ZIPF_MAX


def test_all_candidates_inside_zipf_band(en_analyzer, sample_text):
    cands = en_analyzer.extract_candidates(sample_text)
    assert cands
    for c in cands:
        assert ZIPF_MIN <= c.features["zipf_score"] <= ZIPF_MAX, c.lemma


def test_no_ultra_common_or_jargon_single_words(en_analyzer):
    text = "People make good time. The zygomorphic perianth shows anisotropy."
    lemmas = {c.lemma for c in en_analyzer.extract_candidates(text)}
    # Zipf > 5.2 (beginner) and < 2.8 (jargon) must both be filtered out.
    assert not lemmas & {"the", "people", "make", "good", "time", "zygomorphic", "perianth", "anisotropy"}


@pytest.mark.parametrize(
    "sentence,lemma",
    [
        ("Regulators plan to phase out coal plants by 2030.", "phase out"),
        ("The company doubled down on its risky strategy.", "double down on"),
        ("Everything will hinge on the final vote.", "hinge on"),
    ],
)
def test_phrasal_verbs(en_analyzer, sentence, lemma):
    found = {c.lemma: c for c in en_analyzer.extract_candidates(sentence)}
    assert lemma in found
    assert found[lemma].candidate_type == "phrasal_verb"


def test_hyphenated_adjective_is_not_phrasal_verb(en_analyzer):
    lemmas = {c.lemma for c in en_analyzer.extract_candidates("There is pent-up demand among buyers.")}
    assert "pen up" not in lemmas


def test_idiom_matches_inflected_forms(en_analyzer):
    text = "These problems have fallen through the cracks for years."
    found = {c.lemma: c for c in en_analyzer.extract_candidates(text)}
    assert "fall through the cracks" in found
    assert found["fall through the cracks"].candidate_type == "idiom"
    assert found["fall through the cracks"].surface_form == "fallen through the cracks"


def test_collocation_adj_noun(en_analyzer):
    lemmas = {c.lemma for c in en_analyzer.extract_candidates("Travellers tolerate the occasional inconvenience.")}
    assert "occasional inconvenience" in lemmas


def test_named_entities_excluded(en_analyzer):
    lemmas = {c.lemma for c in en_analyzer.extract_candidates("Angela Merkel visited Brussels on Tuesday.")}
    assert not lemmas & {"angela", "merkel", "brussels"}


def test_multiword_outranks_single_word_at_same_zipf(en_analyzer):
    cands = en_analyzer.extract_candidates("Everything will hinge on the final vote.")
    by_lemma = {c.lemma: c for c in cands}
    single = [c for c in cands if c.candidate_type == "single_word"]
    assert all(by_lemma["hinge on"].priority_score > s.priority_score for s in single)


def test_features_complete(en_analyzer, sample_text):
    selected = en_analyzer.analyze(sample_text)
    for c in selected:
        assert REQUIRED_FEATURES <= set(c.features), c.lemma
        assert c.features["word_count"] == len(c.lemma.split())
        assert c.features["sentence_length"] > 0


def test_analyze_selects_5_to_8_distinct_sentences(en_analyzer, sample_text):
    selected = en_analyzer.analyze(sample_text)
    assert 5 <= len(selected) <= 8
    assert len({c.sentence_index for c in selected}) == len(selected)
    # multi-word expressions are prioritized
    assert sum(c.is_multiword for c in selected) >= len(selected) - 1


def test_analyze_is_deterministic(en_analyzer, sample_text):
    a = [c.lemma for c in en_analyzer.analyze(sample_text)]
    b = [c.lemma for c in en_analyzer.analyze(sample_text)]
    assert a == b


def test_analyze_respects_vocab_state(en_analyzer, sample_text, tmp_path):
    first = en_analyzer.analyze(sample_text)
    vocab = VocabStore(tmp_path / "en_vocab.json")
    vocab.set_status(first[0].lemma, "MASTERED")
    vocab.set_status(first[1].lemma, "IGNORED")
    second = [c.lemma for c in en_analyzer.analyze(sample_text, vocab)]
    assert first[0].lemma not in second
    assert first[1].lemma not in second
