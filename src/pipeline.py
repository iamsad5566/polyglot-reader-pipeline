"""End-to-end orchestration for a single article."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from src.analyzers.base import BaseLanguageAnalyzer
from src.models import Article, CandidatePhrase
from src.publisher.prompt_builder import export_packet
from src.state.cli_review import ReviewResult, accept_all, read_single_key, review_candidates
from src.state.feedback import FeedbackLogger
from src.state.vocab_store import VocabStore


@dataclass
class PipelineResult:
    article: Article
    candidates: list[CandidatePhrase]
    review: ReviewResult
    output_dir: Path | None


def process_article(
    article: Article,
    analyzer: BaseLanguageAnalyzer,
    data_dir: Path | str,
    output_root: Path | str,
    interactive: bool = True,
    key_reader: Callable[[str], str] = read_single_key,
) -> PipelineResult:
    data_dir = Path(data_dir)
    # Guardrail 3: always read learner state before extraction.
    vocab = VocabStore.for_lang(data_dir, article.lang)
    logger = FeedbackLogger.for_data_dir(data_dir, article.lang)

    candidates = analyzer.analyze(article.text, vocab)

    # Freeze the feature snapshot for every shown candidate *before* review.
    impressions = [logger.log_impression(c, article.article_id) for c in candidates]
    for c in candidates:
        vocab.record_encounter(c.lemma, c.sentence)
    vocab.save()

    if not candidates:
        return PipelineResult(article, [], ReviewResult(), None)

    if interactive:
        review = review_candidates(candidates, impressions, vocab, logger, key_reader=key_reader)
    else:
        review = accept_all(candidates)

    out_dir = None
    if review.useful:
        out_dir = export_packet(article, review.useful, output_root, labels=review.labels)
    return PipelineResult(article, candidates, review, out_dir)
