import pytest

from src.ingestion.feeds_config import FeedSpec, load_feeds_config, select_feeds
from tests.conftest import REPO_ROOT


def write(tmp_path, text):
    p = tmp_path / "feeds.yaml"
    p.write_text(text)
    return p


def test_example_feeds_yaml_is_valid():
    specs = load_feeds_config(REPO_ROOT / "config" / "feeds.example.yaml")
    assert specs and all(s.url.startswith("https://") for s in specs)
    assert any(s.enabled for s in specs)


def test_defaults_and_overrides(tmp_path):
    path = write(tmp_path, """
defaults: {lang: en, limit: 2}
feeds:
  - {name: a, url: "https://a.com/feed"}
  - {name: b, url: "https://b.com/feed", limit: 5, lang: ja, enabled: false}
  - {url: "https://c.com/feed"}
""")
    a, b, c = load_feeds_config(path)
    assert a == FeedSpec("a", "https://a.com/feed", "en", 2, True)
    assert b == FeedSpec("b", "https://b.com/feed", "ja", 5, False)
    assert c.name == "https://c.com/feed"


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="cp config/feeds.example.yaml config/feeds.yaml"):
        load_feeds_config(tmp_path / "nope.yaml")


@pytest.mark.parametrize(
    "text,match",
    [
        ("", "non-empty list"),
        ("- just a list", "mapping"),
        ("feeds: []", "non-empty list"),
        ("feeds:\n  - {name: a}", "needs a 'url'"),
        ("feeds:\n  - {url: 'ftp://x'}", "http"),
        ("feeds:\n  - {name: a, url: 'https://x'}\n  - {name: a, url: 'https://y'}", "duplicate"),
        ("feeds:\n  - {url: 'https://x', limit: 0}", "limit"),
        ("feeds:\n  - {name: off, url: 'https://x'}", "quote it"),
    ],
)
def test_invalid_configs(tmp_path, text, match):
    with pytest.raises(ValueError, match=match):
        load_feeds_config(write(tmp_path, text))


SPECS = [
    FeedSpec("a", "https://a.com/feed"),
    FeedSpec("b", "https://b.com/feed", enabled=False),
]


def test_select_all_enabled_by_default():
    assert [s.name for s in select_feeds(SPECS, None)] == ["a"]
    assert [s.name for s in select_feeds(SPECS, [])] == ["a"]


def test_select_by_name_includes_disabled():
    assert [s.name for s in select_feeds(SPECS, ["b", "a"])] == ["b", "a"]


def test_select_adhoc_url():
    (spec,) = select_feeds(SPECS, ["https://new.com/rss"])
    assert spec.url == "https://new.com/rss"
    (known,) = select_feeds(SPECS, ["https://b.com/feed"])
    assert known.name == "b"


def test_select_unknown_name():
    with pytest.raises(ValueError, match="Known feeds: a, b"):
        select_feeds(SPECS, ["zzz"])
