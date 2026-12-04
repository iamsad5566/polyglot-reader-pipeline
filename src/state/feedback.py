"""Append-only frozen-feature log at data/feedback_log.jsonl.

Two event types are written:

* ``impression`` - at extraction time, one per candidate shown, with the frozen
  feature vector and ``label: null``.
* ``label``      - after review, referencing the impression and carrying a copy
  of the *same* frozen features plus the human label (1 / 0 / -1).

A ranker can train directly on ``label`` events (see ``load_labeled_examples``)
without recomputing features, so there is no feature drift.
"""

from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from src.models import CandidatePhrase


class FeedbackLogger:
    def __init__(self, path: Path | str, lang: str = "en") -> None:
        self.path = Path(path)
        self.lang = lang

    @classmethod
    def for_data_dir(cls, data_dir: Path | str, lang: str) -> "FeedbackLogger":
        return cls(Path(data_dir) / "feedback_log.jsonl", lang=lang)

    def _append(self, record: dict[str, Any]) -> dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        return record

    def _base(self, event_type: str, cand: CandidatePhrase, article_id: str | None) -> dict[str, Any]:
        return {
            "event_id": uuid.uuid4().hex,
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "lang": self.lang,
            "article_id": article_id,
            "lemma": cand.lemma,
            "surface_form": cand.surface_form,
            "sentence": cand.sentence,
            "features": copy.deepcopy(cand.features),
        }

    def log_impression(self, cand: CandidatePhrase, article_id: str | None = None) -> dict[str, Any]:
        record = self._base("impression", cand, article_id)
        record["label"] = None
        return self._append(record)

    def log_label(
        self,
        cand: CandidatePhrase,
        label: int,
        impression: dict[str, Any],
    ) -> dict[str, Any]:
        record = self._base("label", cand, impression.get("article_id"))
        # Re-use the impression's frozen snapshot, never the live object.
        record["features"] = copy.deepcopy(impression["features"])
        record["impression_id"] = impression["event_id"]
        record["label"] = label
        return self._append(record)

    def iter_events(self) -> Iterator[dict[str, Any]]:
        if not self.path.exists():
            return
        with self.path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    yield json.loads(line)

    def load_labeled_examples(self) -> list[dict[str, Any]]:
        return [e for e in self.iter_events() if e.get("event_type") == "label"]
