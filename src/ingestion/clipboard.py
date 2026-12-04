"""Read article text (or a single article URL) from the system clipboard."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from typing import Callable

from src.ingestion.text_utils import normalize_text
from src.models import Article

_URL_RE = re.compile(r"^https?://\S+$")
MAX_TITLE_CHARS = 120


class ClipboardError(RuntimeError):
    pass


def clipboard_commands(platform: str = sys.platform) -> list[list[str]]:
    if platform == "darwin":
        return [["pbpaste"]]
    if platform.startswith("win"):
        return [["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"]]
    return [
        ["wl-paste", "--no-newline"],
        ["xclip", "-selection", "clipboard", "-o"],
        ["xsel", "--clipboard", "--output"],
    ]


def read_clipboard(
    platform: str = sys.platform,
    runner: Callable = subprocess.run,
    which: Callable[[str], str | None] = shutil.which,
) -> str:
    # pbpaste only emits UTF-8 when the locale says so.
    env = {**os.environ, "LANG": os.environ.get("LANG") or "en_US.UTF-8"}
    tried = []
    for cmd in clipboard_commands(platform):
        if which(cmd[0]) is None:
            tried.append(cmd[0])
            continue
        result = runner(cmd, capture_output=True, text=True, encoding="utf-8", timeout=5, check=False, env=env)
        if result.returncode == 0:
            return result.stdout
        tried.append(f"{cmd[0]} (exit {result.returncode})")
    raise ClipboardError(
        "Could not read the clipboard (tried: " + ", ".join(tried) + "). "
        "On Linux install wl-clipboard, xclip, or xsel."
    )


def clipboard_url(text: str) -> str | None:
    """Return the URL when the clipboard holds exactly one http(s) link."""
    stripped = text.strip()
    return stripped if _URL_RE.match(stripped) else None


def article_from_clipboard_text(text: str, lang: str = "en") -> Article:
    body = normalize_text(text)
    if not body:
        raise ClipboardError("Clipboard is empty.")
    paragraphs = body.split("\n\n")
    first = paragraphs[0]
    now = datetime.now(timezone.utc)
    if first.startswith("#"):
        title, body = first.lstrip("# ").strip(), "\n\n".join(paragraphs[1:])
    elif len(paragraphs) > 1 and len(first) <= MAX_TITLE_CHARS and not first.endswith((".", "!", "?")):
        # A short first paragraph without sentence-final punctuation is a headline.
        title, body = first, "\n\n".join(paragraphs[1:])
    else:
        title = f"Clipboard {now:%Y-%m-%d %H%M}"
    if not body.strip():
        raise ClipboardError("Clipboard only contains a title, no article body.")
    return Article(
        title=title,
        text=body,
        source="clipboard",
        url=None,
        fetched_at=now.isoformat(timespec="seconds"),
        lang=lang,
    )
