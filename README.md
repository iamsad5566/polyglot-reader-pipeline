# Polyglot i+1 Reader & Column Generator

> 從真實英文文章中，以**純規則與語料統計（不依賴本地 LLM）**挑出 5–8 個「剛好比你程度高一點（i+1）」的道地表達，
> 透過終端機單鍵標記更新個人詞彙狀態，最後輸出一份可直接貼給網頁版 LLM 的解析提示與部落格專欄素材。

A deterministic pipeline that reads real-world articles, extracts the 5–8 highest-ROI native expressions
in your *i+1* zone, lets you label them with single keystrokes, and exports a copy-paste-ready prompt packet
for any web LLM (nuance explanations + a blog column draft).

```
article (.md / RSS / URL)
   └─► ingestion ──► analyzer (spaCy + wordfreq) ──► learner-state filter ──► CLI review (y/m/n)
                                                         │                         │
                                           data/user_state/en_vocab.json   data/feedback_log.jsonl
                                                                                   │
                                              output/<date>_<slug>/review_prompt.md + highlights.json
```

## Features

- **No local LLM / GPU.** Extraction uses spaCy dependency parsing (`en_core_web_sm`) and `wordfreq` Zipf scores.
- **i+1 sweet spot.** Keeps candidates in the Zipf band `[2.8, 5.2]`. Anything more common (beginner words) or
  rarer (jargon) is dropped.
- **Multi-word expressions first.** Curated idioms (matched on lemma, so *fallen through the cracks* is caught),
  phrasal verbs (*double down on*, *phase out*, *hinge on*), and collocations (ADJ+NOUN, ADV+ADJ, VERB+OBJ) rank
  above single words.
- **One expression per sentence** unless more are needed to reach 5 and they don't overlap.
- **Personalized.** `MASTERED` and `IGNORED` items are never shown again. `LEARNING` items get a spaced-repetition boost.
- **Frozen feature logging.** Every shown candidate's feature vector is appended to `feedback_log.jsonl` at extraction
  time, so you can later train a personal ranker without feature drift.
- **Polite ingestion.** At least 2 s between HTTP requests, URL SHA-256 deduplication, and source attribution kept with every article.
- **Pluggable languages.** Every analyzer implements `BaseLanguageAnalyzer` (`tokenize`, `extract_candidates`,
  `score_frequency`). Japanese (`fugashi` + `unidic-lite`) is planned.

## Quick start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone <this-repo> && cd polyglot-reader-pipeline
uv sync --all-groups          # installs deps, including the pinned en_core_web_sm model
uv run pytest                 # run the test suite
cp config/feeds.example.yaml config/feeds.yaml   # your personal feed list (git-ignored)

# Try it on the bundled (original, copyright-free) sample article
uv run polyglot --file examples/sample_article.md

# Or pull the newest unread articles from config/feeds.yaml
uv run polyglot --rss
```

The `en_core_web_sm` model is declared in `pyproject.toml` as a pinned wheel URL, so `uv sync` installs it.
You don't need to run `spacy download`.

## Usage

Pick exactly one input mode:

```bash
# 1. Local .txt / .md (a leading "# Heading" becomes the title)
uv run polyglot --file path/to/article.md

# 2. One or more article URLs (full text extracted with trafilatura)
uv run polyglot --url https://example.com/article-a --url https://example.com/article-b

# 3. System clipboard: copy article text (or a single article URL) and run
uv run polyglot --clipboard

# 4. RSS: newest unread entries from config/feeds.yaml
uv run polyglot --rss                       # every enabled feed
uv run polyglot --rss aeon npr              # only these feed names
uv run polyglot --rss https://x.com/feed    # an ad-hoc feed URL
```

| Option | Description |
| --- | --- |
| `--file PATH` | Local article, repeatable |
| `--url URL` | Article URL, repeatable |
| `--clipboard` | Read from the clipboard (`pbpaste` on macOS, PowerShell on Windows, `wl-paste`/`xclip`/`xsel` on Linux). If the clipboard holds only a URL, that page is fetched. Otherwise the text is used directly; a markdown heading or a short headline-like first line becomes the title. |
| `--rss [FEED ...]` | Feeds from `--feeds-config` |
| `--feeds-config PATH` | Default `config/feeds.yaml` |
| `--limit N` | Max unread entries per feed (overrides `feeds.yaml`) |
| `--lang` | Article language (default `en`; for `--rss`, each feed's `lang`) |
| `--non-interactive` | Accept all candidates without review |
| `--force` | Re-process articles that were already ingested |
| `--data-dir`, `--output-dir` | Override `data/` and `output/` |

### Feed config (`config/feeds.yaml`)

`config/feeds.yaml` is personal and git-ignored. Start from the committed template
`config/feeds.example.yaml`.

```yaml
defaults:
  lang: en
  limit: 2            # unread articles per feed per run
feeds:
  - name: aeon
    url: https://aeon.co/feed.rss
    limit: 1
  - name: guardian-science
    url: https://www.theguardian.com/science/rss
    enabled: false    # skipped by bare --rss, still usable as --rss guardian-science
```

An article counts as *unread* until it has been processed, meaning it is stored in `data/raw_articles/` and
deduplicated by URL SHA-256. Each feed is read newest-first, and each run takes the next `limit` unread entries.
Entries that only carry a teaser are fetched in full with trafilatura, with at least 2 s between requests.
If one feed fails, the rest are still processed.
Quote names YAML treats as booleans, for example `name: 'off'`.

### Review keys

| Key | Meaning | State change | Logged label |
| --- | --- | --- | --- |
| `y` | Useful, I want to learn it | → `LEARNING`, `positive_reviews += 1` (3 → auto `MASTERED`) | `1` |
| `m` | Already know it / too easy | → `MASTERED` | `0` |
| `n` | Not interested / noise | → `IGNORED` | `-1` |
| `s` | Skip | unchanged | none |
| `q` | Quit (progress is saved) | — | — |

Only items marked `y` (or all items with `--non-interactive`) are exported to
`output/<YYYY-MM-DD>_<slug>/`:

- `review_prompt.md`: paste it into ChatGPT / Claude / Gemini. For each expression it asks for nuance & register,
  a flat-vs-native upgrade table, and a Traditional Chinese active-recall exercise. It ends with a request for an
  ~800-word column draft.
- `highlights.json`: structured candidates with article metadata, labels, and features.

## Project layout

```
config/feeds.example.yaml  RSS feed template (copy to config/feeds.yaml, git-ignored)
data/corpora/          curated expression lists (committed)
data/raw_articles/     fetched article JSON            (git-ignored)
data/user_state/       <lang>_vocab.json mastery state (git-ignored)
data/feedback_log.jsonl frozen features + labels       (git-ignored)
output/                per-article prompt packets      (git-ignored)
examples/              sample article for offline runs
src/ingestion/         local files, clipboard, feeds config, RSS (feedparser), URLs (trafilatura), rate limiter, store
src/analyzers/         base.py (contract + selection), english.py
src/state/             vocab_store.py, feedback.py, cli_review.py
src/publisher/         prompt_builder.py
src/pipeline.py        single-article orchestration
src/cli.py             `polyglot` entry point
tests/                 pytest suites
```

## Data & privacy

Everything personal or third-party stays on your machine and is excluded by `.gitignore`:
your vocabulary state, your review labels, fetched article text (which belongs to the original publishers),
the generated prompt packets, and your feed list (`config/feeds.yaml`). Only code, tests, the curated expression list, and the original sample
article are meant to be committed.

### Feedback log format

`data/feedback_log.jsonl` is append-only and holds two event types:

```jsonc
// written at extraction time for every shown candidate
{"event_type": "impression", "event_id": "…", "lemma": "hinge on", "features": {…}, "label": null, …}
// written after review; features are copied from the impression, never recomputed
{"event_type": "label", "impression_id": "…", "lemma": "hinge on", "features": {…}, "label": 1, …}
```

`FeedbackLogger.load_labeled_examples()` returns the `label` events, ready to use as training rows.

## Extending to a new language

1. Create `src/analyzers/<lang>.py` with a subclass of `BaseLanguageAnalyzer`, and implement
   `tokenize`, `extract_candidates`, and `score_frequency`.
2. Register it in `src/analyzers/__init__.py:get_analyzer`.
3. Shared logic is inherited: state filtering, the LEARNING boost, the one-per-sentence rule, and top 5–8 selection.

## Development

```bash
uv run pytest            # all tests are offline: network calls are injected/mocked
```

Run the tests after changing any analyzer, state transition, or feedback-logging module.

## License

[MIT](LICENSE). Article text fetched by the pipeline belongs to its original publishers and is never committed.
