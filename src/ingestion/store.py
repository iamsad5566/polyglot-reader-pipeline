"""Persist raw articles under data/raw_articles/<article_id>.json (dedup by hash)."""

from __future__ import annotations

import json
from pathlib import Path

from src.models import Article, compute_article_id


class ArticleStore:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    @classmethod
    def for_data_dir(cls, data_dir: Path | str) -> "ArticleStore":
        return cls(Path(data_dir) / "raw_articles")

    def path_for(self, article_id: str) -> Path:
        return self.root / f"{article_id}.json"

    def exists(self, article_id: str) -> bool:
        return self.path_for(article_id).exists()

    def has_url(self, url: str) -> bool:
        return self.exists(compute_article_id(url, ""))

    def save(self, article: Article) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.path_for(article.article_id)
        path.write_text(json.dumps(article.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def mark_skipped(self, article: Article, reason: str) -> Path:
        """Remember a filtered-out article so it is never fetched again."""
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.path_for(article.article_id)
        data = {**article.to_dict(), "skipped_reason": reason}
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def load(self, article_id: str) -> Article:
        return Article.from_dict(json.loads(self.path_for(article_id).read_text(encoding="utf-8")))
