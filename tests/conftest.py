from __future__ import annotations

from pathlib import Path

import pytest

from src.analyzers.base import BaseLanguageAnalyzer
from src.models import Article, CandidatePhrase

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_ARTICLE = REPO_ROOT / "examples" / "sample_article.md"


@pytest.fixture(scope="session")
def en_analyzer():
    pytest.importorskip("en_core_web_sm")
    from src.analyzers.english import EnglishAnalyzer

    return EnglishAnalyzer()


@pytest.fixture
def data_dir(tmp_path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def output_dir(tmp_path) -> Path:
    return tmp_path / "output"


@pytest.fixture
def article() -> Article:
    return Article(
        title="Test Article: Night Trains!",
        text="Operators doubled down on sleeper routes.",
        source="Unit Test Gazette",
        url="https://example.com/night-trains",
        published_at="2026-01-01",
    )


def make_candidate(lemma, sentence_index=0, priority=1.0, span=(0, 1), ctype=None, sentence=None):
    words = len(lemma.split())
    return CandidatePhrase(
        lemma=lemma,
        surface_form=lemma,
        sentence=sentence or f"Sentence number {sentence_index} with {lemma}.",
        sentence_index=sentence_index,
        candidate_type=ctype or ("collocation" if words > 1 else "single_word"),
        features={"zipf_score": 4.0, "word_count": words},
        priority_score=priority,
        token_span=span,
    )


class FakeAnalyzer(BaseLanguageAnalyzer):
    """Deterministic, spaCy-free analyzer for testing shared selection logic."""

    lang = "xx"

    def __init__(self, candidates=None, freqs=None, config=None):
        super().__init__(config)
        self._candidates = candidates or []
        self._freqs = freqs or {}

    def tokenize(self, text):
        return text.split()

    def extract_candidates(self, text):
        return [CandidatePhrase(**{**c.__dict__, "features": dict(c.features)}) for c in self._candidates]

    def score_frequency(self, lemma):
        return self._freqs.get(lemma, 4.0)
