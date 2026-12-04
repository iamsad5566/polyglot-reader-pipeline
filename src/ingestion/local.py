"""Load local .txt / .md files as articles (offline testing)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from src.ingestion.text_utils import normalize_text
from src.models import Article

SUPPORTED_SUFFIXES = {".txt", ".md", ".markdown"}


def load_local_article(path: Path | str, lang: str = "en") -> Article:
    path = Path(path)
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError(f"Unsupported file type {path.suffix!r}; use .txt or .md")
    raw = path.read_text(encoding="utf-8")
    title, body = _split_title(raw, fallback=path.stem)
    return Article(
        title=title,
        text=normalize_text(body),
        source=f"local:{path.name}",
        url=None,
        published_at=None,
        fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        lang=lang,
    )


def _split_title(raw: str, fallback: str) -> tuple[str, str]:
    lines = raw.strip().splitlines()
    if lines and lines[0].lstrip().startswith("#"):
        return lines[0].lstrip("# ").strip() or fallback, "\n".join(lines[1:])
    return fallback.replace("_", " ").replace("-", " ").strip(), raw
