"""Export highlights.json and a copy-paste-ready review_prompt.md per article."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from src.ingestion.text_utils import slugify
from src.models import Article, CandidatePhrase

TYPE_LABELS = {
    "idiom": "慣用語 / 篇章表達",
    "phrasal_verb": "片語動詞",
    "collocation": "搭配詞",
    "single_word": "單字",
}


def output_dir_for(article: Article, output_root: Path | str, today: date | None = None) -> Path:
    today = today or date.today()
    return Path(output_root) / f"{today.isoformat()}_{slugify(article.title)}"


def build_highlights(article: Article, candidates: list[CandidatePhrase], labels: dict | None = None) -> dict:
    labels = labels or {}
    return {
        "article": {
            "article_id": article.article_id,
            "title": article.title,
            "source": article.source,
            "url": article.url,
            "published_at": article.published_at,
            "lang": article.lang,
            "category": article.category,
        },
        "highlights": [
            {
                "lemma": c.lemma,
                "surface_form": c.surface_form,
                "candidate_type": c.candidate_type,
                "sentence": c.sentence,
                "priority_score": c.priority_score,
                "label": labels.get(c.lemma),
                "features": c.features,
            }
            for c in candidates
        ],
    }


def build_review_prompt(article: Article, candidates: list[CandidatePhrase]) -> str:
    attribution = f"{article.title} — {article.source}"
    if article.url:
        attribution += f" ({article.url})"
    if article.published_at:
        attribution += f", {article.published_at}"

    lines = [
        f"# 表達解析與專欄素材：{article.title}",
        "",
        "> 將以下整段複製貼到 ChatGPT / Claude / Gemini 等網頁版 LLM。",
        "",
        "## 角色與任務",
        "",
        "你是一位精通英語語用學、同時熟悉台灣學習者常見錯誤的英文寫作教練。",
        "以下是我從一篇英文文章中挑出的道地表達（含原文例句）。我的程度約 B2–C1，母語為繁體中文。",
        "請逐一針對每個表達提供：",
        "",
        "1. **語感與語域（Nuance & Register）**：精確意思、語氣正式程度、隱含態度，以及作者為何選用這個說法而非更直白的同義詞。",
        "2. **平淡／中式英文 vs. 道地升級（Flat vs. Native Upgrade）**：用一個對照表，左欄是台灣學習者直覺會寫的平淡或中式英文，右欄是使用該表達的道地版本。",
        "3. **主動回想練習（Active Recall）**：給一個**繁體中文**情境題，讓我用這個表達造句；先不要給答案，把參考答案放在全部表達之後的「解答」區。",
        "",
        "最後，請以這些表達為主軸，替我的部落格 tw-yk.com 擬一篇約 800 字的**繁體中文專欄草稿**：",
        "標題吸睛、開頭以文章主題切入、自然串起每個表達的用法與例句、結尾給讀者一個可立即實踐的小練習。",
        "",
        "## 文章出處",
        "",
        f"- {attribution}",
        "",
        "## 目標表達",
        "",
    ]
    for i, c in enumerate(candidates, start=1):
        kind = TYPE_LABELS.get(c.candidate_type, c.candidate_type)
        lines += [
            f"### {i}. {c.lemma}",
            "",
            f"- 類型：{kind}",
            f"- 原文形式：*{c.surface_form}*",
            f"- 原文例句：{c.sentence}",
            "",
        ]
    lines += [
        "## 輸出格式",
        "",
        "- 每個表達用 `###` 小標，依上面順序。",
        "- 說明用繁體中文，英文例句保持英文。",
        "- 不要捏造文章中沒有的引文；若需要額外例句，請標註為「自創例句」。",
        "",
    ]
    return "\n".join(lines)


def export_packet(
    article: Article,
    candidates: list[CandidatePhrase],
    output_root: Path | str,
    labels: dict | None = None,
    today: date | None = None,
) -> Path:
    out_dir = output_dir_for(article, output_root, today)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "highlights.json").write_text(
        json.dumps(build_highlights(article, candidates, labels), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_dir / "review_prompt.md").write_text(build_review_prompt(article, candidates), encoding="utf-8")
    return out_dir
