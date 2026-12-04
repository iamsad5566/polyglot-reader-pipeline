"""RSS feeds (feedparser) and single article URLs (trafilatura)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import urlparse

from src.ingestion.http import RateLimiter, fetch_bytes
from src.ingestion.text_utils import normalize_text, strip_html
from src.models import Article

# RSS bodies shorter than this are treated as teasers and the full page is fetched.
MIN_FULLTEXT_CHARS = 1500

Fetcher = Callable[[str], bytes]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default_fetcher(limiter: RateLimiter | None) -> Fetcher:
    return lambda url: fetch_bytes(url, limiter=limiter)


def extract_article_html(html: str, url: str) -> dict:
    """Run trafilatura on HTML and return {title, text, date, sitename}."""
    import trafilatura

    result = trafilatura.extract(
        html,
        url=url,
        output_format="json",
        with_metadata=True,
        include_comments=False,
        include_tables=False,
    )
    return json.loads(result) if result else {}


def fetch_article(
    url: str,
    lang: str = "en",
    fetcher: Fetcher | None = None,
    limiter: RateLimiter | None = None,
) -> Article:
    fetch = fetcher or _default_fetcher(limiter)
    html = fetch(url).decode("utf-8", errors="replace")
    data = extract_article_html(html, url)
    text = normalize_text(data.get("text") or data.get("raw_text") or "")
    if not text:
        raise ValueError(f"Could not extract article text from {url}")
    return Article(
        title=data.get("title") or url,
        text=text,
        source=data.get("sitename") or urlparse(url).netloc,
        url=url,
        published_at=data.get("date"),
        fetched_at=_now(),
        lang=lang,
    )


def _entry_time(entry) -> tuple:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    return tuple(parsed[:6]) if parsed else ()


def newest_first(entries: list) -> list:
    """Sort by published/updated date, newest first; undated entries keep feed order at the end."""
    dated = [e for e in entries if _entry_time(e)]
    undated = [e for e in entries if not _entry_time(e)]
    return sorted(dated, key=_entry_time, reverse=True) + undated


def fetch_rss(
    feed_url: str,
    limit: int = 3,
    lang: str = "en",
    fetcher: Fetcher | None = None,
    limiter: RateLimiter | None = None,
    skip: Callable[[str], bool] | None = None,
) -> list[Article]:
    """Return up to ``limit`` unread articles from a feed, newest first.

    ``skip(url)`` lets the caller drop already-ingested URLs before any page
    fetch happens (saves requests and respects rate limits).
    """
    import feedparser

    fetch = fetcher or _default_fetcher(limiter)
    feed = feedparser.parse(fetch(feed_url))
    if feed.bozo and not feed.entries:
        raise ValueError(f"Could not parse feed {feed_url}: {feed.bozo_exception}")
    feed_title = feed.feed.get("title") or urlparse(feed_url).netloc

    articles: list[Article] = []
    for entry in newest_first(feed.entries):
        if len(articles) >= limit:
            break
        link = entry.get("link")
        if not link or (skip and skip(link)):
            continue
        body_html = ""
        if entry.get("content"):
            body_html = max((c.get("value", "") for c in entry.content), key=len)
        elif entry.get("summary"):
            body_html = entry.summary
        text = strip_html(body_html) if body_html else ""
        published = entry.get("published") or entry.get("updated")

        if len(text) < MIN_FULLTEXT_CHARS:
            try:
                art = fetch_article(link, lang=lang, fetcher=fetch)
            except Exception as exc:  # noqa: BLE001 - one bad entry must not stop the feed
                print(f"  ! skipped {link}: {exc}")
                continue
            art.source = f"{feed_title} ({art.source})"
            art.published_at = art.published_at or published
            articles.append(art)
            continue

        articles.append(
            Article(
                title=entry.get("title") or link,
                text=text,
                source=feed_title,
                url=link,
                published_at=published,
                fetched_at=_now(),
                lang=lang,
            )
        )
    return articles
