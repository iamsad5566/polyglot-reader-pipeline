import io

from src.state.cli_review import accept_all, review_candidates
from src.state.feedback import FeedbackLogger
from src.state.vocab_store import VocabStore
from tests.conftest import make_candidate


def scripted(keys):
    it = iter(keys)
    return lambda prompt: next(it)


def setup(tmp_path, lemmas):
    vocab = VocabStore(tmp_path / "v.json")
    logger = FeedbackLogger(tmp_path / "f.jsonl")
    cands = [make_candidate(w, sentence_index=i) for i, w in enumerate(lemmas)]
    imps = [logger.log_impression(c) for c in cands]
    return vocab, logger, cands, imps


def test_y_m_n_transitions_and_labels(tmp_path):
    vocab, logger, cands, imps = setup(tmp_path, ["learn me", "too easy", "noise"])
    result = review_candidates(cands, imps, vocab, logger, key_reader=scripted("ymn"), out=io.StringIO())
    assert [c.lemma for c in result.useful] == ["learn me"]
    assert result.labels == {"learn me": 1, "too easy": 0, "noise": -1}
    reloaded = VocabStore(tmp_path / "v.json")  # saved to disk
    assert reloaded.get_status("learn me") == "LEARNING"
    assert reloaded.get_status("too easy") == "MASTERED"
    assert reloaded.get_status("noise") == "IGNORED"
    labels = [(e["lemma"], e["label"]) for e in logger.load_labeled_examples()]
    assert labels == [("learn me", 1), ("too easy", 0), ("noise", -1)]


def test_invalid_key_reprompts(tmp_path):
    vocab, logger, cands, imps = setup(tmp_path, ["a"])
    out = io.StringIO()
    result = review_candidates(cands, imps, vocab, logger, key_reader=scripted(["x", "", "y"]), out=out)
    assert result.labels == {"a": 1}
    assert out.getvalue().count("please press") == 2


def test_skip_writes_no_label(tmp_path):
    vocab, logger, cands, imps = setup(tmp_path, ["a", "b"])
    result = review_candidates(cands, imps, vocab, logger, key_reader=scripted("sy"), out=io.StringIO())
    assert result.labels == {"a": None, "b": 1}
    assert vocab.get_status("a") == "NEW"
    assert [e["lemma"] for e in logger.load_labeled_examples()] == ["b"]


def test_quit_stops_and_still_saves(tmp_path):
    vocab, logger, cands, imps = setup(tmp_path, ["a", "b", "c"])
    result = review_candidates(cands, imps, vocab, logger, key_reader=scripted("yq"), out=io.StringIO())
    assert result.quit_early
    assert list(result.labels) == ["a"]
    assert VocabStore(tmp_path / "v.json").get_status("a") == "LEARNING"


def test_learning_repeat_is_shown(tmp_path):
    vocab, logger, cands, imps = setup(tmp_path, ["again"])
    vocab.set_status("again", "LEARNING")
    out = io.StringIO()
    review_candidates(cands, imps, vocab, logger, key_reader=scripted("y"), out=out)
    assert "LEARNING repeat" in out.getvalue()


def test_accept_all_non_interactive():
    cands = [make_candidate("a"), make_candidate("b", sentence_index=1)]
    result = accept_all(cands)
    assert result.useful == cands
    assert result.labels == {"a": None, "b": None}
