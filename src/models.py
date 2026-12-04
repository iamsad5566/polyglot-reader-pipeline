"""Shared data models used across ingestion, analysis, state, and publishing."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "ref_src", "cmpid", "smid"}


def canonical_url(url: str) -> str:
    """Drop tracking params (utm_*, fbclid, ...) and fragments so the same
    article always hashes to the same id."""
    parts = urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ""))


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass
class Article:
    """A cleaned plaintext article with source attribution."""

    title: str
    text: str
    source: str
    url: str | None = None
    published_at: str | None = None
    fetched_at: str | None = None
    lang: str = "en"
    category: str | None = None
    article_id: str = ""

    def __post_init__(self) -> None:
        if self.url:
            self.url = canonical_url(self.url)
        if not self.article_id:
            self.article_id = compute_article_id(self.url, self.text)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Article":
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**known)


def compute_article_id(url: str | None, text: str) -> str:
    """URL SHA-256 when a URL exists (dedup key), otherwise content SHA-256."""
    if url:
        return sha256_hex(canonical_url(url))
    return sha256_hex(text.strip())


@dataclass
class CandidatePhrase:
    """One extracted expression plus its frozen feature snapshot."""

    lemma: str
    surface_form: str
    sentence: str
    sentence_index: int
    candidate_type: str  # phrasal_verb | collocation | idiom | single_word
    features: dict[str, Any] = field(default_factory=dict)
    priority_score: float = 0.0
    token_span: tuple[int, int] = (0, 0)  # token indices [start, end) within the doc

    @property
    def is_multiword(self) -> bool:
        return len(self.lemma.split()) > 1

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["token_span"] = list(self.token_span)
        return data
