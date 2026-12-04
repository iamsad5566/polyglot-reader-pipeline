# Project: Polyglot i+1 Reader & Column Generator

## Architecture & Directory Layout
- `data/corpora/`: Offline frequency lexicons and collocation resources (`wordfreq` for English; `unidic-lite` / frequency lists for future Japanese support).
- `data/raw_articles/`: Fetched clean plaintext articles saved with source metadata and URL deduplication.
- `data/user_state/`: Persistent learner mastery state (`en_vocab.json`, `ja_vocab.json`) tracking `NEW`, `LEARNING`, `MASTERED`, and `IGNORED` items.
- `data/feedback_log.jsonl`: Append-only interaction log storing frozen candidate feature snapshots and human labels (`1`, `0`, `-1`) for future personal relevance ranker training.
- `output/<YYYY-MM-DD>_<slug>/`: Per-article deliverables containing `highlights.json` and `review_prompt.md` (ready for web LLM explanation and `tw-yk.com` blog column drafting).
- `src/ingestion/`: RSS feed readers (`feedparser`), Guardian API client, and `trafilatura` clean text extractors.
- `src/analyzers/`: Language-specific NLP pipelines (`base.py`, `english.py`, `japanese.py`) for tokenization, multi-word phrase extraction, and Zipf frequency scoring.
- `src/state/`: Vocabulary state machine (`vocab_store.py`), feedback logger (`feedback.py`), and interactive CLI reviewer (`cli_review.py`).
- `src/publisher/`: Prompt packet and Markdown column exporter (`prompt_builder.py`).
- `tests/`: Automated pytest suites verifying Zipf filtering bounds, state transitions, JSONL feature logging, and analyzer parity.

## Non-Negotiable Domain Guardrails
1. **Zero Local LLM Dependency (Deterministic Extraction):**
   - Do NOT require local Ollama or heavy GPU models for extraction. Use deterministic NLP (`spaCy` / `fugashi`), corpus statistics (`wordfreq`), and explicit heuristic scoring to extract `5` to `8` high-ROI expressions per article.
   - Output a clean, copy-paste-ready `review_prompt.md` packet for external web LLMs to generate nuanced explanations and blog drafts.
2. **i+1 Sweet Spot Filtering (No Noise):**
   - Exclude ultra-common beginner words (`Zipf > 5.2`) and ultra-rare jargon (`Zipf < 2.8`).
   - Prioritize multi-word expressions (phrasal verbs, collocations, idioms) over isolated single words.
   - Never select two candidates from the exact same sentence unless clearly distinct.
3. **Stateful Personalization & Frozen Feature Logging:**
   - Every extraction pass MUST read `data/user_state/<lang>_vocab.json` first: skip `MASTERED` and `IGNORED` lemmas, and boost `LEARNING` lemmas for spaced repetition.
   - Every candidate shown to the user MUST append its frozen feature vector to `data/feedback_log.jsonl` at extraction time so future ranker training is free from feature drift.
4. **Multi-Language Extensibility:**
   - All language analyzers MUST implement `BaseLanguageAnalyzer` (`tokenize`, `extract_candidates`, `score_frequency`) so Japanese or other languages plug in cleanly later.
5. **Polite Ingestion & Deduplication:**
   - Respect web rate limits (`>= 2s` delay between HTTP requests), deduplicate articles by URL SHA-256 hash, and store plaintext with proper source attribution.

## Engineering Workflow
- Use Python 3.11+, `spacy`, `wordfreq`, `trafilatura`, `feedparser`, and `pytest`.
- Run `pytest` after modifying any analyzer, state transition, or feedback logging module.