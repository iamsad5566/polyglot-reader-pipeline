"""Shared data models used across ingestion, analysis, state, and publishing."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any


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
    article_id: str = ""

    def __post_init__(self) -> None:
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
        return sha256_hex(url.strip())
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
