"""Language-agnostic analyzer contract and candidate selection logic.

Every language plugin implements three methods:

* ``tokenize(text)``            -> list of tokens (strings)
* ``extract_candidates(text)``  -> list of raw ``CandidatePhrase`` objects
* ``score_frequency(lemma)``    -> Zipf frequency (float)

Selection (learner-state filtering, spaced-repetition boosting, one candidate
per sentence, top 5-8) is shared here so every language behaves identically.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.models import CandidatePhrase

if TYPE_CHECKING:
    from src.state.vocab_store import VocabStore

ZIPF_MIN = 2.8
ZIPF_MAX = 5.2
MULTIWORD_BOOST = 0.5
LEARNING_BOOST = 1.0


@dataclass(frozen=True)
class SelectionConfig:
    min_items: int = 5
    max_items: int = 8
    zipf_min: float = ZIPF_MIN
    zipf_max: float = ZIPF_MAX


class BaseLanguageAnalyzer(ABC):
    """Abstract base for all language analyzers."""

    lang: str = ""

    def __init__(self, config: SelectionConfig | None = None) -> None:
        self.config = config or SelectionConfig()

    # ---- language-specific contract -------------------------------------
    @abstractmethod
    def tokenize(self, text: str) -> list[str]:
        """Split text into surface tokens."""

    @abstractmethod
    def extract_candidates(self, text: str) -> list[CandidatePhrase]:
        """Return every in-band candidate with base features and priority."""

    @abstractmethod
    def score_frequency(self, lemma: str) -> float:
        """Return the Zipf frequency of a (possibly multi-word) lemma."""

    # ---- shared helpers ---------------------------------------------------
    def in_band(self, zipf: float) -> bool:
        return self.config.zipf_min <= zipf <= self.config.zipf_max

    def base_priority(self, zipf: float, word_count: int) -> float:
        """Peak value in the middle of the i+1 band, +0.5 for multi-word."""
        mid = (self.config.zipf_min + self.config.zipf_max) / 2
        half = (self.config.zipf_max - self.config.zipf_min) / 2
        closeness = max(0.0, 1.0 - abs(zipf - mid) / half)
        bonus = MULTIWORD_BOOST if word_count > 1 else 0.0
        return round(closeness + bonus, 4)

    def analyze(self, text: str, vocab: "VocabStore | None" = None) -> list[CandidatePhrase]:
        """Extract, personalize, and select the final 5-8 candidates."""
        candidates = self.extract_candidates(text)
        return self.select(candidates, vocab)

    def select(
        self, candidates: list[CandidatePhrase], vocab: "VocabStore | None" = None
    ) -> list[CandidatePhrase]:
        personalized = self._apply_learner_state(candidates, vocab)
        ranked = sorted(personalized, key=lambda c: (-c.priority_score, c.lemma, c.sentence_index))

        selected: list[CandidatePhrase] = []
        used_sentences: set[int] = set()
        used_lemmas: set[str] = set()
        deferred: list[CandidatePhrase] = []

        for cand in ranked:
            if len(selected) >= self.config.max_items:
                break
            if cand.lemma in used_lemmas or self._is_subsumed(cand, selected):
                continue
            if cand.sentence_index in used_sentences:
                deferred.append(cand)
                continue
            selected.append(cand)
            used_sentences.add(cand.sentence_index)
            used_lemmas.add(cand.lemma)

        # Only reuse a sentence when we are short of the minimum AND the
        # candidate shares no tokens with what was already picked there.
        for cand in deferred:
            if len(selected) >= self.config.min_items:
                break
            if cand.lemma in used_lemmas or self._is_subsumed(cand, selected):
                continue
            if self._overlaps_same_sentence(cand, selected):
                continue
            selected.append(cand)
            used_lemmas.add(cand.lemma)

        return selected

    # ---- internals --------------------------------------------------------
    def _apply_learner_state(
        self, candidates: list[CandidatePhrase], vocab: "VocabStore | None"
    ) -> list[CandidatePhrase]:
        result = []
        for cand in candidates:
            status = vocab.get_status(cand.lemma) if vocab else "NEW"
            if status in ("MASTERED", "IGNORED"):
                continue
            is_learning = status == "LEARNING"
            cand.features["is_learning_repeat"] = is_learning
            cand.features["prior_encounters"] = vocab.get_encounters(cand.lemma) if vocab else 0
            if is_learning:
                cand.priority_score = round(cand.priority_score + LEARNING_BOOST, 4)
            cand.features["priority_score"] = cand.priority_score
            result.append(cand)
        return result

    @staticmethod
    def _is_subsumed(cand: CandidatePhrase, selected: list[CandidatePhrase]) -> bool:
        """Skip a single word already covered by a chosen multi-word lemma."""
        if cand.is_multiword:
            return False
        return any(cand.lemma in s.lemma.split() for s in selected if s.is_multiword)

    @staticmethod
    def _overlaps_same_sentence(cand: CandidatePhrase, selected: list[CandidatePhrase]) -> bool:
        a0, a1 = cand.token_span
        for s in selected:
            if s.sentence_index != cand.sentence_index:
                continue
            b0, b1 = s.token_span
            if a0 < b1 and b0 < a1:
                return True
        return False
