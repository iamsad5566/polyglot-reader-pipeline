"""Load and select RSS feed definitions from config/feeds.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_FEEDS_PATH = Path("config") / "feeds.yaml"
EXAMPLE_FEEDS_PATH = Path("config") / "feeds.example.yaml"
DEFAULT_LIMIT = 3


@dataclass(frozen=True)
class FeedSpec:
    name: str
    url: str
    lang: str = "en"
    limit: int = DEFAULT_LIMIT
    enabled: bool = True


def _is_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def load_feeds_config(path: Path | str = DEFAULT_FEEDS_PATH) -> list[FeedSpec]:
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

    defaults = raw.get("defaults") or {}
    feeds = raw.get("feeds")
    if not isinstance(feeds, list) or not feeds:
        raise ValueError(f"{path}: 'feeds' must be a non-empty list")

    specs: list[FeedSpec] = []
    names: set[str] = set()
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
        if name in names:
            raise ValueError(f"{path}: duplicate feed name {name!r}")
        names.add(name)
        limit = int(item.get("limit", defaults.get("limit", DEFAULT_LIMIT)))
        if limit < 1:
            raise ValueError(f"{path}: feed {name!r} limit must be >= 1")
        specs.append(
            FeedSpec(
                name=name,
                url=url,
                lang=str(item.get("lang", defaults.get("lang", "en"))),
                limit=limit,
                enabled=bool(item.get("enabled", True)),
            )
        )
    return specs


def select_feeds(specs: list[FeedSpec], selectors: list[str] | None) -> list[FeedSpec]:
    """No selectors -> all enabled feeds. Otherwise match by name (even if
    disabled) or accept an ad-hoc URL."""
    if not selectors:
        return [s for s in specs if s.enabled]
    by_name = {s.name: s for s in specs}
    chosen: list[FeedSpec] = []
    for sel in selectors:
        if sel in by_name:
            chosen.append(by_name[sel])
        elif _is_url(sel):
            chosen.append(next((s for s in specs if s.url == sel), FeedSpec(name=sel, url=sel)))
        else:
            known = ", ".join(sorted(by_name)) or "(none)"
            raise ValueError(f"Unknown feed {sel!r}. Known feeds: {known}")
    return chosen
