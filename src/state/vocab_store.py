"""Learner vocabulary state machine persisted at data/user_state/<lang>_vocab.json.

Transitions (driven by review labels):

    any --y--> LEARNING (positive_reviews += 1; >= 3 promotes to MASTERED)
    any --m--> MASTERED
    any --n--> IGNORED
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATUSES = ("NEW", "LEARNING", "MASTERED", "IGNORED")
AUTO_MASTER_THRESHOLD = 3
MAX_CONTEXTS = 5

LABEL_USEFUL = 1
LABEL_MASTERED = 0
LABEL_IGNORED = -1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_lemma(lemma: str) -> str:
    return " ".join(lemma.lower().split())


class VocabStore:
    def __init__(self, path: Path | str, lang: str = "en") -> None:
        self.path = Path(path)
        self.lang = lang
        self.entries: dict[str, dict[str, Any]] = {}
        self.load()

    @classmethod
    def for_lang(cls, data_dir: Path | str, lang: str) -> "VocabStore":
        return cls(Path(data_dir) / "user_state" / f"{lang}_vocab.json", lang=lang)

    # ---- persistence --------------------------------------------------------
    def load(self) -> None:
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
            for lemma, entry in raw.items():
                if entry.get("status") not in STATUSES:
                    raise ValueError(f"Invalid status for {lemma!r}: {entry.get('status')!r}")
            self.entries = raw
        else:
            self.entries = {}

    def save(self) -> None:
        """Atomic write so an interrupted review never corrupts state."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".vocab-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self.entries, fh, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, self.path)

    # ---- queries ------------------------------------------------------------
    def get(self, lemma: str) -> dict[str, Any] | None:
        return self.entries.get(normalize_lemma(lemma))

    def get_status(self, lemma: str) -> str:
        entry = self.get(lemma)
        return entry["status"] if entry else "NEW"

    def get_encounters(self, lemma: str) -> int:
        entry = self.get(lemma)
        return entry["encounters"] if entry else 0

    def is_excluded(self, lemma: str) -> bool:
        return self.get_status(lemma) in ("MASTERED", "IGNORED")

    # ---- mutations ----------------------------------------------------------
    def _ensure(self, lemma: str) -> dict[str, Any]:
        key = normalize_lemma(lemma)
        if key not in self.entries:
            self.entries[key] = {
                "status": "NEW",
                "encounters": 0,
                "positive_reviews": 0,
                "last_seen": None,
                "contexts": [],
            }
        return self.entries[key]

    def record_encounter(self, lemma: str, sentence: str | None = None) -> dict[str, Any]:
        entry = self._ensure(lemma)
        entry["encounters"] += 1
        entry["last_seen"] = _now()
        if sentence and sentence not in entry["contexts"]:
            entry["contexts"].append(sentence)
            entry["contexts"] = entry["contexts"][-MAX_CONTEXTS:]
        return entry

    def set_status(self, lemma: str, status: str) -> dict[str, Any]:
        if status not in STATUSES:
            raise ValueError(f"Invalid status: {status!r}")
        entry = self._ensure(lemma)
        entry["status"] = status
        return entry

    def apply_label(self, lemma: str, label: int) -> dict[str, Any]:
        entry = self._ensure(lemma)
        if label == LABEL_USEFUL:
            entry["positive_reviews"] += 1
            entry["status"] = (
                "MASTERED" if entry["positive_reviews"] >= AUTO_MASTER_THRESHOLD else "LEARNING"
            )
        elif label == LABEL_MASTERED:
            entry["status"] = "MASTERED"
        elif label == LABEL_IGNORED:
            entry["status"] = "IGNORED"
        else:
            raise ValueError(f"Invalid label: {label!r}")
        entry["last_seen"] = _now()
        return entry
