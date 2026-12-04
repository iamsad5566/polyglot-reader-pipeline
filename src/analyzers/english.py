"""English analyzer: spaCy parsing + wordfreq Zipf scoring.

Extraction order (multi-word first):
  1. Curated idioms / discourse expressions (PhraseMatcher)
  2. Phrasal verbs (VERB + particle [+ preposition]) and prepositional verbs
  3. Collocations: ADJ+NOUN, ADV+ADJ, VERB+NOUN(object)
  4. Single content words
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from wordfreq import zipf_frequency

from src.analyzers.base import BaseLanguageAnalyzer, SelectionConfig
from src.models import CandidatePhrase

FEATURE_VERSION = "en-v1"
DEFAULT_MODEL = "en_core_web_sm"
EXPRESSIONS_PATH = Path(__file__).resolve().parents[2] / "data" / "corpora" / "en_expressions.txt"

CONTENT_POS = {"NOUN", "VERB", "ADJ", "ADV"}
CLAUSAL_DEPS = {"ccomp", "xcomp", "advcl", "relcl", "acl", "csubj", "parataxis"}
PREP_VERB_PREPS = {"on", "with", "for", "into", "from", "about", "against", "upon", "over", "through"}
# Prepositions that form three-part phrasal verbs ("double down on", "make up for").
PARTICLE_PREPS = {"on", "with", "for", "against", "into", "to", "from", "about", "of"}
# Prepositional verbs are only interesting when the verb itself is not trivial.
PREP_VERB_MAX_VERB_ZIPF = 4.6
# Collocations whose modifier is extremely generic ("new", "big") are weak.
GENERIC_COMPONENT_ZIPF = 5.8
GENERIC_PENALTY = 0.3
IDIOM_BONUS = 0.4
PHRASAL_BONUS = 0.3


@lru_cache(maxsize=2)
def load_spacy(model: str = DEFAULT_MODEL):
    import spacy

    try:
        return spacy.load(model)
    except OSError as exc:  # pragma: no cover - environment guard
        raise RuntimeError(
            f"spaCy model {model!r} is not installed. Run: uv run python -m spacy download {model}"
        ) from exc


def load_expressions(path: Path = EXPRESSIONS_PATH) -> list[str]:
    if not path.exists():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


class EnglishAnalyzer(BaseLanguageAnalyzer):
    lang = "en"

    def __init__(
        self,
        config: SelectionConfig | None = None,
        model: str = DEFAULT_MODEL,
        expressions: list[str] | None = None,
    ) -> None:
        super().__init__(config)
        self.nlp = load_spacy(model)
        from spacy.matcher import PhraseMatcher

        # Match on LEMMA so inflected forms hit ("fallen through the cracks").
        self._matcher = PhraseMatcher(self.nlp.vocab, attr="LEMMA")
        exprs = expressions if expressions is not None else load_expressions()
        for expr, pattern in zip(exprs, self.nlp.pipe(exprs)):
            self._matcher.add(expr.lower(), [pattern])

    # ---- contract ---------------------------------------------------------
    def tokenize(self, text: str) -> list[str]:
        return [t.text for t in self.nlp.make_doc(text) if not t.is_space]

    def score_frequency(self, lemma: str) -> float:
        return zipf_frequency(lemma, "en")

    def extract_candidates(self, text: str) -> list[CandidatePhrase]:
        doc = self.nlp(text)
        sents = list(doc.sents)
        sent_index = {}
        for i, sent in enumerate(sents):
            for tok in sent:
                sent_index[tok.i] = i

        raw: list[tuple[str, list, str, float]] = []  # (ctype, tokens, lemma, extra_bonus)
        raw += self._idioms(doc)
        raw += self._phrasal_verbs(doc)
        raw += self._collocations(doc)
        raw += self._single_words(doc)

        lemma_counts: dict[str, int] = {}
        for _, _, lemma, _ in raw:
            lemma_counts[lemma] = lemma_counts.get(lemma, 0) + 1

        seen: set[tuple[str, int]] = set()
        candidates: list[CandidatePhrase] = []
        for ctype, tokens, lemma, bonus in raw:
            zipf = self.score_frequency(lemma)
            if not self.in_band(zipf):
                continue
            s_idx = sent_index[tokens[0].i]
            if (lemma, s_idx) in seen:
                continue
            seen.add((lemma, s_idx))
            sent = sents[s_idx]
            word_count = len(lemma.split())
            priority = round(self.base_priority(zipf, word_count) + bonus, 4)
            features = {
                "feature_version": FEATURE_VERSION,
                "candidate_type": ctype,
                "zipf_score": round(zipf, 3),
                "word_count": word_count,
                "pos_pattern": "+".join(t.pos_ for t in tokens),
                "sentence_length": sum(1 for t in sent if not (t.is_punct or t.is_space)),
                "clause_depth": _clause_depth(tokens[0]),
                "occurrences_in_article": lemma_counts[lemma],
                "is_learning_repeat": False,
                "prior_encounters": 0,
            }
            candidates.append(
                CandidatePhrase(
                    lemma=lemma,
                    surface_form=_surface(tokens),
                    sentence=" ".join(sent.text.split()),
                    sentence_index=s_idx,
                    candidate_type=ctype,
                    features=features,
                    priority_score=priority,
                    token_span=(min(t.i for t in tokens), max(t.i for t in tokens) + 1),
                )
            )
        return candidates

    # ---- extractors -------------------------------------------------------
    def _idioms(self, doc):
        out = []
        for match_id, start, end in self._matcher(doc):
            canonical = self.nlp.vocab.strings[match_id]
            out.append(("idiom", list(doc[start:end]), canonical, IDIOM_BONUS))
        return out

    def _phrasal_verbs(self, doc):
        out = []
        for tok in doc:
            if tok.pos_ != "VERB" or tok.lemma_.lower() == "be":
                continue
            prts = [c for c in tok.children if c.dep_ == "prt"]
            if prts:
                prt = prts[0]
                between = doc[min(tok.i, prt.i) + 1 : max(tok.i, prt.i)]
                if any(t.is_punct for t in between):  # "pent-up" is not a phrasal verb
                    continue
                parts = [tok, prt]
                # "double down on", "come up with": prep directly after particle
                nxt = doc[prt.i + 1] if prt.i + 1 < len(doc) else None
                if (
                    nxt is not None
                    and nxt.dep_ == "prep"
                    and nxt.head in (tok, prt)
                    and nxt.lower_ in PARTICLE_PREPS
                ):
                    parts.append(nxt)
                lemma = " ".join([tok.lemma_.lower()] + [p.lower_ for p in parts[1:]])
                out.append(("phrasal_verb", parts, lemma, PHRASAL_BONUS))
                continue
            # Prepositional verbs: "hinge on", "grapple with"
            if tok.i + 1 < len(doc):
                nxt = doc[tok.i + 1]
                if (
                    nxt.dep_ == "prep"
                    and nxt.head == tok
                    and nxt.lower_ in PREP_VERB_PREPS
                    and zipf_frequency(tok.lemma_.lower(), "en") <= PREP_VERB_MAX_VERB_ZIPF
                ):
                    lemma = f"{tok.lemma_.lower()} {nxt.lower_}"
                    out.append(("phrasal_verb", [tok, nxt], lemma, PHRASAL_BONUS))
        return out

    def _collocations(self, doc):
        out = []
        for tok in doc:
            if not _is_content(tok):
                continue
            head = tok.head
            if head.i == tok.i or not _is_content(head):
                continue
            pair = None
            if tok.dep_ == "amod" and tok.pos_ == "ADJ" and head.pos_ == "NOUN" and head.i == tok.i + 1:
                pair = ([tok, head], f"{tok.lower_} {head.lemma_.lower()}")
            elif tok.dep_ == "advmod" and tok.pos_ == "ADV" and head.pos_ == "ADJ" and head.i == tok.i + 1:
                pair = ([tok, head], f"{tok.lower_} {head.lower_}")
            elif tok.dep_ == "dobj" and tok.pos_ == "NOUN" and head.pos_ == "VERB" and 0 < tok.i - head.i <= 3:
                pair = ([head, tok], f"{head.lemma_.lower()} {tok.lemma_.lower()}")
            if pair is None:
                continue
            tokens, lemma = pair
            penalty = 0.0
            if any(zipf_frequency(t.lower_, "en") > GENERIC_COMPONENT_ZIPF for t in tokens):
                penalty = -GENERIC_PENALTY
            out.append(("collocation", tokens, lemma, penalty))
        return out

    def _single_words(self, doc):
        out = []
        for tok in doc:
            if _is_content(tok) and len(tok.text) > 2:
                out.append(("single_word", [tok], tok.lemma_.lower(), 0.0))
        return out


def _is_content(tok) -> bool:
    return (
        tok.pos_ in CONTENT_POS
        and tok.is_alpha
        and not tok.is_stop
        and not tok.ent_type_
        and tok.lemma_.lower() != "be"
    )


def _clause_depth(tok) -> int:
    depth = 0
    node = tok
    while node.head.i != node.i:
        if node.dep_ in CLAUSAL_DEPS:
            depth += 1
        node = node.head
    return depth


def _surface(tokens) -> str:
    tokens = sorted(tokens, key=lambda t: t.i)
    contiguous = all(b.i == a.i + 1 for a, b in zip(tokens, tokens[1:]))
    if contiguous:
        doc = tokens[0].doc
        return doc[tokens[0].i : tokens[-1].i + 1].text
    return " … ".join(t.text for t in tokens)
