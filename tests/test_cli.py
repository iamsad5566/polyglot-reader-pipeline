import json

import pytest

from src import cli
from src.pipeline import process_article
from src.state.feedback import FeedbackLogger
from src.state.vocab_store import VocabStore
from tests.conftest import SAMPLE_ARTICLE

pytestmark = pytest.mark.usefixtures("en_analyzer")


def run(args, data_dir, output_dir):
    return cli.main([*args, "--data-dir", str(data_dir), "--output-dir", str(output_dir)])


def test_cli_requires_a_source():
    with pytest.raises(SystemExit):
        cli.main([])


def test_cli_local_file_non_interactive(data_dir, output_dir):
    assert run(["--file", str(SAMPLE_ARTICLE), "--non-interactive"], data_dir, output_dir) == 0

    packets = list(output_dir.iterdir())
    assert len(packets) == 1
    assert packets[0].name.endswith("_the-quiet-return-of-the-night-train")
    highlights = json.loads((packets[0] / "highlights.json").read_text())["highlights"]
    assert 5 <= len(highlights) <= 8
    assert all(h["label"] is None for h in highlights)
    assert (packets[0] / "review_prompt.md").read_text().count("### ") >= 5

    # raw article stored, every shown candidate logged as an impression
    assert len(list((data_dir / "raw_articles").glob("*.json"))) == 1
    events = list(FeedbackLogger.for_data_dir(data_dir, "en").iter_events())
    assert len(events) == len(highlights)
    assert all(e["event_type"] == "impression" and e["label"] is None for e in events)

    # vocab encounters recorded but status untouched
    vocab = VocabStore.for_lang(data_dir, "en")
    assert all(vocab.get_status(h["lemma"]) == "NEW" for h in highlights)
    assert all(vocab.get_encounters(h["lemma"]) == 1 for h in highlights)


def test_cli_dedup_and_force(data_dir, output_dir, capsys):
    args = ["--file", str(SAMPLE_ARTICLE), "--non-interactive"]
    run(args, data_dir, output_dir)
    capsys.readouterr()
    run(args, data_dir, output_dir)
    assert "already ingested" in capsys.readouterr().out
    run([*args, "--force"], data_dir, output_dir)
    assert "exported" in capsys.readouterr().out


def test_cli_missing_file(data_dir, output_dir, capsys):
    assert run(["--file", "does/not/exist.md"], data_dir, output_dir) == 1


def test_interactive_pipeline_updates_state_and_excludes_next_time(en_analyzer, data_dir, output_dir):
    from src.ingestion.local import load_local_article

    article = load_local_article(SAMPLE_ARTICLE)
    keys = iter("ymnnnnnn")
    result = process_article(article, en_analyzer, data_dir, output_dir, key_reader=lambda p: next(keys))
    lemmas = [c.lemma for c in result.candidates]
    assert [c.lemma for c in result.review.useful] == [lemmas[0]]
    assert result.output_dir is not None

    vocab = VocabStore.for_lang(data_dir, "en")
    assert vocab.get_status(lemmas[0]) == "LEARNING"
    assert vocab.get_status(lemmas[1]) == "MASTERED"
    assert vocab.get_status(lemmas[2]) == "IGNORED"

    examples = FeedbackLogger.for_data_dir(data_dir, "en").load_labeled_examples()
    assert [e["label"] for e in examples][:3] == [1, 0, -1]

    # second pass: mastered/ignored gone, learning item boosted and flagged
    second = en_analyzer.analyze(article.text, VocabStore.for_lang(data_dir, "en"))
    second_lemmas = [c.lemma for c in second]
    assert not set(lemmas[1:]) & set(second_lemmas)
    assert second[0].lemma == lemmas[0]
    assert second[0].features["is_learning_repeat"] is True
    assert second[0].features["prior_encounters"] == 1


def test_nothing_useful_exports_nothing(en_analyzer, data_dir, output_dir):
    from src.ingestion.local import load_local_article

    article = load_local_article(SAMPLE_ARTICLE)
    result = process_article(article, en_analyzer, data_dir, output_dir, key_reader=lambda p: "n")
    assert result.output_dir is None
    assert not output_dir.exists()


# ---- input modes -------------------------------------------------------------

SAMPLE_TEXT = SAMPLE_ARTICLE.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "argv",
    [
        ["--file", "a.md", "--clipboard"],
        ["--url", "https://a.com", "--rss"],
        ["--clipboard", "--rss", "x"],
    ],
)
def test_input_modes_are_mutually_exclusive(argv):
    with pytest.raises(SystemExit):
        cli.main(argv)


def test_invalid_limit(data_dir, output_dir):
    assert run(["--rss", "--limit", "0"], data_dir, output_dir) == 2


def test_cli_clipboard_text(monkeypatch, data_dir, output_dir, capsys):
    monkeypatch.setattr("src.ingestion.clipboard.read_clipboard", lambda: SAMPLE_TEXT)
    assert run(["--clipboard", "--non-interactive"], data_dir, output_dir) == 0
    (packet,) = output_dir.iterdir()
    data = json.loads((packet / "highlights.json").read_text())
    assert data["article"]["source"] == "clipboard"
    assert data["article"]["title"] == "The Quiet Return of the Night Train"
    # same clipboard again -> deduplicated by content hash
    run(["--clipboard", "--non-interactive"], data_dir, output_dir)
    assert "already ingested" in capsys.readouterr().out


def test_cli_clipboard_url_fetches_article(monkeypatch, data_dir, output_dir):
    from tests.test_ingestion import ARTICLE_HTML

    fetched = []

    def fake_fetch(url, limiter=None):
        fetched.append(url)
        return ARTICLE_HTML.encode()

    monkeypatch.setattr("src.ingestion.clipboard.read_clipboard", lambda: " https://example.com/story \n")
    monkeypatch.setattr("src.ingestion.web.fetch_bytes", fake_fetch)
    assert run(["--clipboard", "--non-interactive"], data_dir, output_dir) == 0
    assert fetched == ["https://example.com/story"]
    (stored,) = (data_dir / "raw_articles").glob("*.json")
    assert json.loads(stored.read_text())["url"] == "https://example.com/story"


def test_cli_clipboard_empty(monkeypatch, data_dir, output_dir, capsys):
    monkeypatch.setattr("src.ingestion.clipboard.read_clipboard", lambda: "  ")
    assert run(["--clipboard"], data_dir, output_dir) == 1
    assert "empty" in capsys.readouterr().err


def _feed_xml(items):
    body = SAMPLE_TEXT.split("\n", 2)[2]
    entries = "".join(
        f"<item><title>{t}</title><link>https://news.test/{slug}</link><pubDate>{date}</pubDate>"
        f"<content:encoded><![CDATA[<p>{body}</p>]]></content:encoded></item>"
        for t, slug, date in items
    )
    return (
        '<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">'
        f"<channel><title>News Test</title>{entries}</channel></rss>"
    ).encode()


@pytest.fixture
def feeds_env(tmp_path, monkeypatch):
    config = tmp_path / "feeds.yaml"
    config.write_text(
        "defaults: {limit: 1}\n"
        "feeds:\n"
        "  - {name: news, url: 'https://news.test/feed'}\n"
        "  - {name: 'off', url: 'https://off.test/feed', enabled: false}\n"
    )
    feeds = {
        "https://news.test/feed": _feed_xml([
            ("Old Story", "old", "Mon, 01 Jan 2024 00:00:00 GMT"),
            ("New Story", "new", "Tue, 01 Dec 2026 00:00:00 GMT"),
        ]),
        "https://off.test/feed": _feed_xml([("Off Story", "off", "Tue, 01 Dec 2026 00:00:00 GMT")]),
    }
    calls = []

    def fake_fetch(url, limiter=None):
        calls.append(url)
        return feeds[url]

    monkeypatch.setattr("src.ingestion.web.fetch_bytes", fake_fetch)
    return config, calls


def test_cli_rss_reads_config_newest_unread_first(feeds_env, data_dir, output_dir):
    config, calls = feeds_env
    args = ["--rss", "--feeds-config", str(config), "--non-interactive"]

    assert run(args, data_dir, output_dir) == 0
    stored = [json.loads(p.read_text())["title"] for p in (data_dir / "raw_articles").glob("*.json")]
    assert stored == ["New Story"]
    assert "https://off.test/feed" not in calls  # disabled feed not fetched

    # second run: newest is already read, so the next unread one is picked
    assert run(args, data_dir, output_dir) == 0
    stored = {json.loads(p.read_text())["title"] for p in (data_dir / "raw_articles").glob("*.json")}
    assert stored == {"New Story", "Old Story"}

    # third run: nothing unread left
    assert run(args, data_dir, output_dir) == 0
    assert len(list((data_dir / "raw_articles").glob("*.json"))) == 2


def test_cli_rss_named_feed_and_limit_override(feeds_env, data_dir, output_dir):
    config, calls = feeds_env
    assert run(["--rss", "off", "--feeds-config", str(config), "--non-interactive"], data_dir, output_dir) == 0
    assert calls == ["https://off.test/feed"]
    assert run(["--rss", "news", "--limit", "5", "--feeds-config", str(config), "--non-interactive"],
               data_dir, output_dir) == 0
    assert len(list((data_dir / "raw_articles").glob("*.json"))) == 3


def test_cli_rss_unknown_feed(feeds_env, data_dir, output_dir, capsys):
    config, _ = feeds_env
    assert run(["--rss", "nope", "--feeds-config", str(config)], data_dir, output_dir) == 1
    assert "Unknown feed" in capsys.readouterr().err


def test_cli_rss_missing_config(data_dir, output_dir, tmp_path, capsys):
    assert run(["--rss", "--feeds-config", str(tmp_path / "missing.yaml")], data_dir, output_dir) == 1
    assert "Feed config not found" in capsys.readouterr().err


def test_cli_rss_broken_feed_does_not_stop_others(feeds_env, data_dir, output_dir, monkeypatch, capsys):
    config, _ = feeds_env
    import src.ingestion.web as web

    real = web.fetch_bytes

    def flaky(url, limiter=None):
        if url == "https://off.test/feed":
            raise OSError("boom")
        return real(url, limiter)

    monkeypatch.setattr("src.ingestion.web.fetch_bytes", flaky)
    assert run(["--rss", "off", "news", "--feeds-config", str(config), "--non-interactive"],
               data_dir, output_dir) == 0
    assert "feed failed: boom" in capsys.readouterr().err
    assert len(list((data_dir / "raw_articles").glob("*.json"))) == 1
