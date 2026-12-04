"""Command-line entry point.

Input modes (exactly one):
    --file PATH       local .txt / .md article (repeatable)
    --url URL         article URL fetched with trafilatura (repeatable)
    --clipboard       article text, or a single article URL, from the system clipboard
    --rss [FEED ...]  newest unread entries from config/feeds.yaml
                      (no args = all enabled feeds; args = feed names or ad-hoc URLs)

Examples:
    uv run polyglot --file examples/sample_article.md
    uv run polyglot --clipboard
    uv run polyglot --rss
    uv run polyglot --rss aeon --limit 1 --non-interactive
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterator

from src.ingestion.feeds_config import DEFAULT_FEEDS_PATH
from src.ingestion.store import ArticleStore
from src.models import Article

DEFAULT_LANG = "en"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="polyglot", description="i+1 expression extractor & prompt packet generator")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--file", type=Path, action="append", metavar="PATH", help="local .txt/.md article (repeatable)")
    mode.add_argument("--url", action="append", metavar="URL", help="article URL (repeatable)")
    mode.add_argument("--clipboard", action="store_true", help="read article text or a URL from the clipboard")
    mode.add_argument(
        "--rss",
        nargs="*",
        metavar="FEED",
        help="newest unread entries from --feeds-config; optionally restrict to feed names or URLs",
    )
    p.add_argument("--feeds-config", type=Path, default=DEFAULT_FEEDS_PATH, help="default: config/feeds.yaml")
    p.add_argument("--limit", type=int, help="max new entries per feed (overrides feeds.yaml)")
    p.add_argument("--lang", help="article language (default: en; for --rss, the feed's lang)")
    p.add_argument("--non-interactive", action="store_true", help="accept all top candidates, no labels")
    p.add_argument("--force", action="store_true", help="re-process articles already ingested")
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    p.add_argument("--output-dir", type=Path, default=Path("output"))
    return p


def iter_articles(args, store: ArticleStore) -> Iterator[Article]:
    """Yield articles lazily so a quit during review stops further fetching."""
    lang = args.lang or DEFAULT_LANG
    skip = None if args.force else store.has_url

    if args.file:
        from src.ingestion.local import load_local_article

        for f in args.file:
            yield load_local_article(f, lang=lang)
        return

    from src.ingestion.web import fetch_article, fetch_rss

    if args.clipboard:
        from src.ingestion.clipboard import article_from_clipboard_text, clipboard_url, read_clipboard

        text = read_clipboard()
        url = clipboard_url(text)
        if url is None:
            yield article_from_clipboard_text(text, lang=lang)
        elif skip and skip(url):
            print(f"= already ingested: {url} (use --force to redo)")
        else:
            print(f"Clipboard contains a URL, fetching {url}")
            yield fetch_article(url, lang=lang)
        return

    if args.url:
        for url in args.url:
            if skip and skip(url):
                print(f"= already ingested: {url} (use --force to redo)")
                continue
            yield fetch_article(url, lang=lang)
        return

    from src.ingestion.feeds_config import FeedSpec, load_feeds_config, select_feeds

    adhoc_only = bool(args.rss) and all(s.startswith(("http://", "https://")) for s in args.rss)
    if adhoc_only and not args.feeds_config.exists():
        specs = [FeedSpec(name=u, url=u) for u in args.rss]
    else:
        specs = select_feeds(load_feeds_config(args.feeds_config), args.rss)
    if not specs:
        print(f"No enabled feeds in {args.feeds_config}.")
        return

    for spec in specs:
        limit = args.limit or spec.limit
        print(f"\n--- feed: {spec.name} (up to {limit} unread)")
        try:
            articles = fetch_rss(spec.url, limit=limit, lang=args.lang or spec.lang, skip=skip)
        except Exception as exc:  # noqa: BLE001 - one broken feed must not stop the rest
            print(f"  ! feed failed: {exc}", file=sys.stderr)
            continue
        if not articles:
            print("  no unread entries.")
        yield from articles


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.limit is not None and args.limit < 1:
        print("error: --limit must be >= 1", file=sys.stderr)
        return 2
    store = ArticleStore.for_data_dir(args.data_dir)

    from src.analyzers import get_analyzer
    from src.pipeline import process_article

    analyzers = {}
    processed = 0
    try:
        for article in iter_articles(args, store):
            if store.exists(article.article_id) and not args.force:
                print(f"= already ingested: {article.title} (use --force to redo)")
                continue
            if article.lang not in analyzers:
                analyzers[article.lang] = get_analyzer(article.lang)
            store.save(article)
            processed += 1
            print(f"\n=== {article.title}  [{article.source}]")
            result = process_article(
                article,
                analyzers[article.lang],
                data_dir=args.data_dir,
                output_root=args.output_dir,
                interactive=not args.non_interactive,
            )
            if not result.candidates:
                print("  no candidates in the i+1 band.")
            elif result.output_dir:
                print(f"  -> {len(result.review.useful)} expressions exported to {result.output_dir}")
            else:
                print("  nothing marked useful; no packet exported.")
            if result.review.quit_early:
                break
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if processed == 0:
        print("No new articles to process.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
