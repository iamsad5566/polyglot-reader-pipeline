---
name: lang-corpus-extractor
description: Build local zero-LLM NLP pipelines to extract high-frequency native phrases, collocations, and i+1 vocabulary from English or Japanese articles, run interactive CLI feedback tagging (y/m/n) that updates learner vocab state and frozen feature logs, and export structured prompt packets for web LLMs and blog columns. Use when writing text extractors, spaCy/fugashi analyzers, Zipf frequency scorers, vocab state machines, or prompt builders.
---

# Polyglot Corpus Extractor & Prompt Packet Pipeline

Extract high-ROI native expressions from real-world articles using corpus frequency statistics, filter and update learner mastery state via fast CLI review, and generate structured prompt packets for external web LLMs.

## Step 1: Article Ingestion & Normalization (`src/ingestion/`)

- Support ingesting from:
  1. Full-text RSS feeds (`feedparser`, e.g., The Atlantic, The Conversation, NPR).
  2. Single article URLs via `trafilatura.fetch_url` + `trafilatura.extract` (`include_comments=False`, `include_tables=False`).
  3. Local `.txt` or `.md` files for offline testing.
- Normalize text, split into clean sentences, compute URL/content SHA-256 `article_id`, and save metadata (`article_id`, `title`, `source`, `url`, `published_at`, `fetched_at`, `text`) under `data/raw_articles/`.

## Step 2: Language-Specific Candidate Extraction (`src/analyzers/`)

All analyzers inherit from `BaseLanguageAnalyzer` and emit `CandidatePhrase` objects with `lemma`, `surface_form`, `sentence`, `features` (dict), and `priority_score`.

### English Analyzer (`src/analyzers/english.py`)
- Use `spacy` (`en_core_web_sm`) for dependency parsing, POS tagging, and lemmatization.
- Extract multi-word expressions before single words:
  1. **Phrasal Verbs:** `VERB` + particle/preposition (`ADP`/`PART`, e.g., *double down on*, *hinge on*, *phase out*).
  2. **Strong Collocations:** `ADJ + NOUN`, `ADV + ADJ`, or `VERB + NOUN` pairs.
  3. **Idiomatic / Discourse Expressions.**
- Score frequency via `wordfreq.zipf_frequency(lemma, "en")`:
  - Keep candidates within **`[2.8, 5.2]`** Zipf band.
  - Boost multi-word expressions by `+0.5` priority score over single words.
- Populate frozen `features` dict for each candidate: `zipf_score`, `word_count`, `pos_pattern`, `sentence_length`, `clause_depth`, `is_learning_repeat`, and `prior_encounters`.

### Japanese Analyzer (`src/analyzers/japanese.py`) — Future Plugin
- Use `fugashi` (`unidic-lite`) for morphological segmentation.
- Down-weight pure Kanji compound nouns (guessable by Chinese readers) and boost Hiragana adverbs/mimetics (擬態詞), compound verbs (複合動詞), and idiomatic patterns (慣用表現).

## Step 3: Learner Vocab State & Interactive Feedback Loop (`src/state/`)

1. **State Schema (`data/user_state/<lang>_vocab.json`):**
   - Keyed by normalized `lemma`: `{status, encounters, positive_reviews, last_seen, contexts}`.
   - Valid `status` values: `"NEW"`, `"LEARNING"`, `"MASTERED"`, `"IGNORED"`.
   - Filter out `"MASTERED"` and `"IGNORED"`; add `+1.0` priority boost to `"LEARNING"` items (spaced repetition).
   - Select top **`5` to `8`** distinct-sentence candidates per article.

2. **Interactive CLI Review (`src/state/cli_review.py`):**
   - Display each candidate phrase and its full context sentence cleanly in the terminal.
   - Accept single-key input per item:
     - `y` (Useful / Learn): sets status to `"LEARNING"`, increments `positive_reviews` (auto-promotes to `"MASTERED"` when `positive_reviews >= 3`), logs `label = 1`.
     - `m` (Already Mastered / Too Easy): sets status to `"MASTERED"`, logs `label = 0`.
     - `n` (Not Interested / Noise): sets status to `"IGNORED"`, logs `label = -1`.
   - Also support `--non-interactive` mode (auto-selects all top candidates without prompting, leaving `label = null` in feedback log).

3. **Frozen Feature Log (`data/feedback_log.jsonl`):**
   - Append one JSON line per reviewed candidate with `event_id`, `timestamp`, `lang`, `lemma`, `surface_form`, `sentence`, `features`, and `label` so future personal ranker training can read this file directly.

## Step 4: Prompt Packet & Column Export (`src/publisher/prompt_builder.py`)

- For all candidates marked useful (`y`) — or all top candidates in `--non-interactive` mode — generate `output/<YYYY-MM-DD>_<slug>/review_prompt.md` and `highlights.json`.
- Format `review_prompt.md` as a ready-to-paste prompt instructing an external LLM to provide for each expression:
  1. **Nuance & Register:** Subtle meaning, tone, and why a native speaker chose this phrasing.
  2. **Chinglish / Flat vs. Native Upgrade:** Side-by-side comparison.
  3. **Active Recall Exercise:** One Traditional Chinese scenario prompt for sentence-building practice.