import json

from src.state.feedback import FeedbackLogger
from tests.conftest import make_candidate


def test_impression_logged_with_null_label(tmp_path):
    logger = FeedbackLogger(tmp_path / "feedback_log.jsonl", lang="en")
    rec = logger.log_impression(make_candidate("hinge on"), article_id="abc")
    lines = (tmp_path / "feedback_log.jsonl").read_text().splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row == rec
    assert row["event_type"] == "impression"
    assert row["label"] is None
    assert row["lang"] == "en" and row["article_id"] == "abc"
    for key in ("event_id", "timestamp", "lemma", "surface_form", "sentence", "features"):
        assert key in row


def test_log_is_append_only(tmp_path):
    logger = FeedbackLogger(tmp_path / "f.jsonl")
    for w in ("a", "b", "c"):
        logger.log_impression(make_candidate(w))
    assert [e["lemma"] for e in logger.iter_events()] == ["a", "b", "c"]


def test_features_frozen_at_impression_time(tmp_path):
    logger = FeedbackLogger(tmp_path / "f.jsonl")
    cand = make_candidate("phase out")
    imp = logger.log_impression(cand)
    # Simulate later drift on the live object.
    cand.features["zipf_score"] = 99.0
    cand.features["new_feature"] = True
    lab = logger.log_label(cand, 1, imp)
    assert lab["features"]["zipf_score"] == 4.0
    assert "new_feature" not in lab["features"]
    assert lab["impression_id"] == imp["event_id"]
    stored = list(logger.iter_events())
    assert stored[0]["features"]["zipf_score"] == 4.0


def test_load_labeled_examples(tmp_path):
    logger = FeedbackLogger(tmp_path / "f.jsonl")
    c1, c2 = make_candidate("a"), make_candidate("b")
    i1, i2 = logger.log_impression(c1), logger.log_impression(c2)
    logger.log_label(c1, 1, i1)
    logger.log_label(c2, -1, i2)
    examples = logger.load_labeled_examples()
    assert [(e["lemma"], e["label"]) for e in examples] == [("a", 1), ("b", -1)]


def test_missing_file_yields_nothing(tmp_path):
    assert FeedbackLogger(tmp_path / "nope.jsonl").load_labeled_examples() == []


def test_unicode_preserved(tmp_path):
    logger = FeedbackLogger(tmp_path / "f.jsonl", lang="ja")
    logger.log_impression(make_candidate("取り組む", sentence="課題に取り組む。"))
    assert "取り組む" in (tmp_path / "f.jsonl").read_text(encoding="utf-8")
