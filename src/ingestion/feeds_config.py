"""Load and select RSS feed definitions from config/feeds.yaml.

Schema::

    settings:
      user_agent: "PolyglotReaderBot/1.0 (...)"
      request_delay_sec: 2.0       # >= 2.0 (polite-ingestion guardrail)
      min_word_count: 350          # shorter articles are skipped (and not re-fetched)
      max_articles_per_feed: 5     # how many of the newest entries to check per run
      lang: en
    feeds:
      - name: "The Conversation - Global"
        url: https://theconversation.com/global/articles.atom
        category: analysis          # optional, copied into highlights.json
        full_text_in_rss: true      # optional: true = trust RSS body, false = always fetch page
        enabled: true               # optional
        lang: en                    # optional, overrides settings.lang
        max_articles_per_feed: 3    # optional, overrides settings
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from src.ingestion.http import MIN_INTERVAL_SECONDS, USER_AGENT

DEFAULT_FEEDS_PATH = Path("config") / "feeds.yaml"
EXAMPLE_FEEDS_PATH = Path("config") / "feeds.example.yaml"
DEFAULT_MAX_ARTICLES = 5


@dataclass(frozen=True)
class FeedSettings:
    user_agent: str = USER_AGENT
    request_delay_sec: float = MIN_INTERVAL_SECONDS
    min_word_count: int = 0
    max_articles_per_feed: int = DEFAULT_MAX_ARTICLES
    lang: str = "en"


@dataclass(frozen=True)
class FeedSpec:
    name: str
    url: str
    lang: str = "en"
    max_articles: int = DEFAULT_MAX_ARTICLES
    enabled: bool = True
    category: str | None = None
    full_text_in_rss: bool | None = None  # None = auto-detect teaser vs full text


@dataclass(frozen=True)
class FeedsConfig:
    settings: FeedSettings = field(default_factory=FeedSettings)
    feeds: list[FeedSpec] = field(default_factory=list)


def _is_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def feed_key(name: str) -> str:
    """'The Conversation - Global' -> 'the-conversation-global'."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _positive_int(value, what: str, path: Path, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{path}: {what} must be an integer >= {minimum}, got {value!r}")
    return value


def _load_settings(raw: dict, path: Path) -> FeedSettings:
    s = raw.get("settings") or {}
    if not isinstance(s, dict):
        raise ValueError(f"{path}: 'settings' must be a mapping")
    delay = s.get("request_delay_sec", MIN_INTERVAL_SECONDS)
    if isinstance(delay, bool) or not isinstance(delay, (int, float)) or delay < MIN_INTERVAL_SECONDS:
        raise ValueError(f"{path}: settings.request_delay_sec must be >= {MIN_INTERVAL_SECONDS}, got {delay!r}")
    ua = s.get("user_agent", USER_AGENT)
    if not isinstance(ua, str) or not ua.strip():
        raise ValueError(f"{path}: settings.user_agent must be a non-empty string")
    return FeedSettings(
        user_agent=ua.strip(),
        request_delay_sec=float(delay),
        min_word_count=_positive_int(s.get("min_word_count", 0), "settings.min_word_count", path, minimum=0),
        max_articles_per_feed=_positive_int(
            s.get("max_articles_per_feed", DEFAULT_MAX_ARTICLES), "settings.max_articles_per_feed", path
        ),
        lang=str(s.get("lang", "en")),
    )


def load_feeds_config(path: Path | str = DEFAULT_FEEDS_PATH) -> FeedsConfig:
    import yaml

    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"Feed config not found: {path}. Create it from the template: "
            f"cp {EXAMPLE_FEEDS_PATH} {DEFAULT_FEEDS_PATH} "
            "(or pass a feed URL: --rss https://example.com/feed.xml)"
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: top level must be a mapping with a 'feeds' list")

    settings = _load_settings(raw, path)
    feeds = raw.get("feeds")
    if not isinstance(feeds, list) or not feeds:
        raise ValueError(f"{path}: 'feeds' must be a non-empty list")

    specs: list[FeedSpec] = []
    keys: set[str] = set()
    for i, item in enumerate(feeds, start=1):
        if not isinstance(item, dict) or not item.get("url"):
            raise ValueError(f"{path}: feed #{i} needs a 'url'")
        url = str(item["url"]).strip()
        if not _is_url(url):
            raise ValueError(f"{path}: feed #{i} url must start with http(s)://: {url!r}")
        name = item.get("name", url)
        if not isinstance(name, str) or not name.strip():
            # YAML 1.1 turns unquoted on/off/yes/no into booleans.
            raise ValueError(f"{path}: feed #{i} name must be a string (quote it): {name!r}")
        name = name.strip()
        if feed_key(name) in keys:
            raise ValueError(f"{path}: duplicate feed name {name!r}")
        keys.add(feed_key(name))
        full_text = item.get("full_text_in_rss")
        if full_text is not None and not isinstance(full_text, bool):
            raise ValueError(f"{path}: feed {name!r} full_text_in_rss must be true or false")
        category = item.get("category")
        specs.append(
            FeedSpec(
                name=name,
                url=url,
                lang=str(item.get("lang", settings.lang)),
                max_articles=_positive_int(
                    item.get("max_articles_per_feed", settings.max_articles_per_feed),
                    f"feed {name!r} max_articles_per_feed",
                    path,
                ),
                enabled=bool(item.get("enabled", True)),
                category=str(category) if category is not None else None,
                full_text_in_rss=full_text,
            )
        )
    return FeedsConfig(settings=settings, feeds=specs)


def select_feeds(specs: list[FeedSpec], selectors: list[str] | None) -> list[FeedSpec]:
    """No selectors -> all enabled feeds. Otherwise match by name, by its slug
    ('the-conversation-global'), or by category (even if disabled); or accept
    an ad-hoc URL."""
    if not selectors:
        return [s for s in specs if s.enabled]
    by_key = {feed_key(s.name): s for s in specs}
    chosen: list[FeedSpec] = []
    for sel in selectors:
        if _is_url(sel):
            chosen.append(next((s for s in specs if s.url == sel), FeedSpec(name=sel, url=sel)))
        elif feed_key(sel) in by_key:
            chosen.append(by_key[feed_key(sel)])
        elif any(s.category == sel for s in specs):
            chosen.extend(s for s in specs if s.category == sel)
        else:
            known = ", ".join(sorted(by_key)) or "(none)"
            raise ValueError(f"Unknown feed or category {sel!r}. Known feeds: {known}")
    seen: set[str] = set()
    return [s for s in chosen if not (s.url in seen or seen.add(s.url))]
