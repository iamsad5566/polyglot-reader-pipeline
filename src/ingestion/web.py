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


def _default_fetcher(limiter: RateLimiter | None, user_agent: str | None = None) -> Fetcher:
    return lambda url: fetch_bytes(url, limiter=limiter, user_agent=user_agent)


def make_fetcher(min_interval: float, user_agent: str | None = None) -> Fetcher:
    """A fetcher with its own rate limiter and User-Agent (from feeds.yaml settings)."""
    return _default_fetcher(RateLimiter(min_interval=min_interval), user_agent)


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


def word_count(text: str) -> int:
    return len(text.split())


def fetch_rss(
    feed_url: str,
    limit: int | None = None,
    lang: str = "en",
    fetcher: Fetcher | None = None,
    limiter: RateLimiter | None = None,
    skip: Callable[[str], bool] | None = None,
    window: int | None = None,
    full_text_in_rss: bool | None = None,
    min_word_count: int = 0,
    category: str | None = None,
    on_skip: Callable[[Article, str], None] | None = None,
) -> list[Article]:
    """Return unread articles from a feed, newest first.

    * ``window``   - only the newest N entries are checked (None = all).
    * ``limit``    - at most N articles are returned (None = no cap).
    * ``skip(url)`` drops already-ingested URLs before any page fetch.
    * ``full_text_in_rss`` - True: use the RSS body as-is; False: always fetch
      the page with trafilatura; None: fetch only when the body looks like a teaser.
    * Articles shorter than ``min_word_count`` are passed to ``on_skip`` instead
      of being returned, so callers can record them and never re-fetch.
    """
    import feedparser

    fetch = fetcher or _default_fetcher(limiter)
    feed = feedparser.parse(fetch(feed_url))
    if feed.bozo and not feed.entries:
        raise ValueError(f"Could not parse feed {feed_url}: {feed.bozo_exception}")
    feed_title = feed.feed.get("title") or urlparse(feed_url).netloc

    entries = newest_first(feed.entries)
    if window is not None:
        entries = entries[:window]

    articles: list[Article] = []
    short_rss_bodies = 0
    for entry in entries:
        if limit is not None and len(articles) >= limit:
            break
        link = entry.get("link")
        if not link or (skip and skip(link)):
            continue
        published = entry.get("published") or entry.get("updated")

        text = ""
        if full_text_in_rss is not False:
            body_html = ""
            if entry.get("content"):
                body_html = max((c.get("value", "") for c in entry.content), key=len)
            elif entry.get("summary"):
                body_html = entry.summary
            text = strip_html(body_html) if body_html else ""

        needs_page = full_text_in_rss is False or (full_text_in_rss is None and len(text) < MIN_FULLTEXT_CHARS)
        if needs_page:
            try:
                art = fetch_article(link, lang=lang, fetcher=fetch)
            except Exception as exc:  # noqa: BLE001 - one bad entry must not stop the feed
                print(f"  ! skipped {link}: {exc}")
                continue
            art.source = f"{feed_title} ({art.source})"
            art.published_at = art.published_at or published
            if art.title == link and entry.get("title"):
                art.title = entry.title
        else:
            art = Article(
                title=entry.get("title") or link,
                text=text,
                source=feed_title,
                url=link,
                published_at=published,
                fetched_at=_now(),
                lang=lang,
            )
        art.category = category

        words = word_count(art.text)
        if words < min_word_count:
            reason = f"too short ({words} < {min_word_count} words)"
            print(f"  - skipped {art.title}: {reason}")
            if not needs_page:
                short_rss_bodies += 1
            if on_skip:
                on_skip(art, reason)
            continue
        articles.append(art)
    if full_text_in_rss and short_rss_bodies and not articles:
        print(
            f"  ! every checked RSS body was below {min_word_count} words: this feed may only "
            "carry summaries. Consider `full_text_in_rss: false` (or omit it to auto-detect)."
        )
    return articles
