import pytest

from src.ingestion.feeds_config import (
    DEFAULT_MAX_ARTICLES,
    FeedSettings,
    FeedSpec,
    feed_key,
    load_feeds_config,
    select_feeds,
)
from src.ingestion.http import USER_AGENT
from tests.conftest import REPO_ROOT


def write(tmp_path, text):
    p = tmp_path / "feeds.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_example_feeds_yaml_is_valid():
    cfg = load_feeds_config(REPO_ROOT / "config" / "feeds.example.yaml")
    assert cfg.feeds and all(s.url.startswith("https://") for s in cfg.feeds)
    assert any(s.enabled for s in cfg.feeds)
    assert cfg.settings.request_delay_sec >= 2.0


def test_full_schema(tmp_path):
    path = write(tmp_path, """
settings:
  user_agent: "TestBot/1.0"
  request_delay_sec: 3
  min_word_count: 350
  max_articles_per_feed: 5
feeds:
  - name: "The Conversation - Global"
    url: "https://theconversation.com/global/articles.atom"
    category: "analysis"
    full_text_in_rss: true
  - name: "The Atlantic"
    url: "https://www.theatlantic.com/feed/all/"
    full_text_in_rss: false
    max_articles_per_feed: 2
    lang: en
    enabled: false
  - url: "https://c.com/feed"
""")
    cfg = load_feeds_config(path)
    assert cfg.settings == FeedSettings("TestBot/1.0", 3.0, 350, 5, "en")
    a, b, c = cfg.feeds
    assert a == FeedSpec("The Conversation - Global", "https://theconversation.com/global/articles.atom",
                         "en", 5, True, "analysis", True)
    assert (b.full_text_in_rss, b.max_articles, b.enabled, b.category) == (False, 2, False, None)
    assert c.name == "https://c.com/feed" and c.full_text_in_rss is None


def test_settings_defaults(tmp_path):
    cfg = load_feeds_config(write(tmp_path, "feeds:\n  - {url: 'https://a.com/f'}"))
    assert cfg.settings.user_agent == USER_AGENT
    assert cfg.settings.min_word_count == 0
    assert cfg.feeds[0].max_articles == DEFAULT_MAX_ARTICLES


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="cp config/feeds.example.yaml config/feeds.yaml"):
        load_feeds_config(tmp_path / "nope.yaml")


FEED = "feeds:\n  - {url: 'https://x'}"


@pytest.mark.parametrize(
    "text,match",
    [
        ("", "non-empty list"),
        ("- just a list", "mapping"),
        ("feeds: []", "non-empty list"),
        ("feeds:\n  - {name: a}", "needs a 'url'"),
        ("feeds:\n  - {url: 'ftp://x'}", "http"),
        ("feeds:\n  - {name: a, url: 'https://x'}\n  - {name: A, url: 'https://y'}", "duplicate"),
        ("feeds:\n  - {url: 'https://x', max_articles_per_feed: 0}", "max_articles_per_feed"),
        ("feeds:\n  - {name: off, url: 'https://x'}", "quote it"),
        ("feeds:\n  - {url: 'https://x', full_text_in_rss: maybe}", "true or false"),
        ("settings:\n  request_delay_sec: 0.5\n" + FEED, "request_delay_sec must be >= 2.0"),
        ("settings:\n  min_word_count: -1\n" + FEED, "min_word_count"),
        ("settings:\n  user_agent: ''\n" + FEED, "user_agent"),
        ("settings: [1]\n" + FEED, "'settings' must be a mapping"),
    ],
)
def test_invalid_configs(tmp_path, text, match):
    with pytest.raises(ValueError, match=match):
        load_feeds_config(write(tmp_path, text))


def test_feed_key():
    assert feed_key("Hacker News - Frontpage (High Score)") == "hacker-news-frontpage-high-score"


SPECS = [
    FeedSpec("The Verge", "https://verge.com/rss", category="tech"),
    FeedSpec("MIT Technology Review", "https://mit.com/feed", category="tech"),
    FeedSpec("NPR - News", "https://npr.org/rss", category="news", enabled=False),
]


def test_select_all_enabled_by_default():
    assert [s.name for s in select_feeds(SPECS, None)] == ["The Verge", "MIT Technology Review"]
    assert [s.name for s in select_feeds(SPECS, [])] == ["The Verge", "MIT Technology Review"]


def test_select_by_exact_name_or_slug_includes_disabled():
    assert [s.name for s in select_feeds(SPECS, ["NPR - News"])] == ["NPR - News"]
    assert [s.name for s in select_feeds(SPECS, ["npr-news", "the-verge"])] == ["NPR - News", "The Verge"]


def test_select_by_category():
    assert [s.name for s in select_feeds(SPECS, ["tech"])] == ["The Verge", "MIT Technology Review"]


def test_select_deduplicates():
    assert [s.name for s in select_feeds(SPECS, ["tech", "the-verge"])] == ["The Verge", "MIT Technology Review"]


def test_select_adhoc_url():
    (spec,) = select_feeds(SPECS, ["https://new.com/rss"])
    assert spec.url == "https://new.com/rss"
    (known,) = select_feeds(SPECS, ["https://npr.org/rss"])
    assert known.name == "NPR - News"


def test_select_unknown():
    with pytest.raises(ValueError, match="Known feeds: mit-technology-review, npr-news, the-verge"):
        select_feeds(SPECS, ["zzz"])
