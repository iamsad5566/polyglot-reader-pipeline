"""Language analyzers. Use `get_analyzer(lang)` to obtain one."""

from __future__ import annotations

from src.analyzers.base import BaseLanguageAnalyzer, SelectionConfig


def get_analyzer(lang: str, **kwargs) -> BaseLanguageAnalyzer:
    if lang == "en":
        from src.analyzers.english import EnglishAnalyzer

        return EnglishAnalyzer(**kwargs)
    raise ValueError(f"Unsupported language: {lang!r} (available: 'en')")


__all__ = ["BaseLanguageAnalyzer", "SelectionConfig", "get_analyzer"]
