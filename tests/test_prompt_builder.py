import json
from datetime import date

from src.publisher.prompt_builder import build_review_prompt, export_packet, output_dir_for
from tests.conftest import make_candidate


def test_output_dir_naming(article, output_dir):
    path = output_dir_for(article, output_dir, today=date(2026, 12, 4))
    assert path == output_dir / "2026-12-04_test-article-night-trains"


def test_export_creates_both_files(article, output_dir):
    cands = [make_candidate("double down on", ctype="phrasal_verb"), make_candidate("at stake", sentence_index=1)]
    out = export_packet(article, cands, output_dir, labels={"double down on": 1}, today=date(2026, 12, 4))
    data = json.loads((out / "highlights.json").read_text(encoding="utf-8"))
    assert data["article"]["url"] == article.url
    assert data["article"]["article_id"] == article.article_id
    assert [h["lemma"] for h in data["highlights"]] == ["double down on", "at stake"]
    assert data["highlights"][0]["label"] == 1
    assert data["highlights"][1]["label"] is None
    assert "features" in data["highlights"][0]
    assert (out / "review_prompt.md").exists()


def test_review_prompt_content(article):
    cands = [make_candidate("double down on", ctype="phrasal_verb", sentence="They doubled down on it.")]
    md = build_review_prompt(article, cands)
    assert "### 1. double down on" in md
    assert "They doubled down on it." in md
    assert "片語動詞" in md
    # three required sections + blog column
    for needle in ("Nuance & Register", "Flat vs. Native Upgrade", "Active Recall", "tw-yk.com"):
        assert needle in md
    # source attribution
    assert article.source in md and article.url in md


def test_review_prompt_without_url(article):
    article.url = None
    md = build_review_prompt(article, [make_candidate("x")])
    assert "None" not in md
