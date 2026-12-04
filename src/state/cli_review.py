"""Interactive single-key terminal review of extracted candidates."""

from __future__ import annotations

import sys
import textwrap
from dataclasses import dataclass, field
from typing import Callable

from src.models import CandidatePhrase
from src.state.feedback import FeedbackLogger
from src.state.vocab_store import LABEL_IGNORED, LABEL_MASTERED, LABEL_USEFUL, VocabStore

KEY_TO_LABEL = {"y": LABEL_USEFUL, "m": LABEL_MASTERED, "n": LABEL_IGNORED}
PROMPT = "  [y] learn   [m] already know   [n] not interested   [s] skip   [q] quit > "


@dataclass
class ReviewResult:
    useful: list[CandidatePhrase] = field(default_factory=list)
    labels: dict[str, int | None] = field(default_factory=dict)
    quit_early: bool = False


def read_single_key(prompt: str = "") -> str:
    """Read one keypress without Enter on a TTY; fall back to input()."""
    sys.stdout.write(prompt)
    sys.stdout.flush()
    if not sys.stdin.isatty():
        line = sys.stdin.readline()
        return line.strip()[:1].lower() if line else "q"
    try:
        import termios
        import tty
    except ImportError:  # pragma: no cover - Windows
        return input().strip()[:1].lower()
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    if ch in ("\x03", "\x04"):  # Ctrl-C / Ctrl-D
        ch = "q"
    sys.stdout.write(ch + "\n")
    return ch.lower()


def _highlight(sentence: str, surface: str) -> str:
    first = surface.split(" … ")[0]
    idx = sentence.find(first)
    if idx < 0:
        return sentence
    return f"{sentence[:idx]}\033[1;33m{first}\033[0m{sentence[idx + len(first):]}"


def review_candidates(
    candidates: list[CandidatePhrase],
    impressions: list[dict],
    vocab: VocabStore,
    logger: FeedbackLogger,
    key_reader: Callable[[str], str] = read_single_key,
    out=None,
) -> ReviewResult:
    """Ask the user to label each candidate; update state and log labels."""
    out = out or sys.stdout
    result = ReviewResult()
    total = len(candidates)
    for i, (cand, impression) in enumerate(zip(candidates, impressions), start=1):
        status = vocab.get_status(cand.lemma)
        tag = " (LEARNING repeat)" if status == "LEARNING" else ""
        print(f"\n[{i}/{total}] \033[1m{cand.lemma}\033[0m  "
              f"<{cand.candidate_type}, zipf={cand.features.get('zipf_score')}>{tag}", file=out)
        for line in textwrap.wrap(_highlight(cand.sentence, cand.surface_form), width=100):
            print(f"    {line}", file=out)

        while True:
            key = key_reader(PROMPT)
            if key in KEY_TO_LABEL or key in ("s", "q"):
                break
            print("  please press y / m / n / s / q", file=out)

        if key == "q":
            result.quit_early = True
            break
        if key == "s":
            result.labels[cand.lemma] = None
            continue
        label = KEY_TO_LABEL[key]
        vocab.apply_label(cand.lemma, label)
        logger.log_label(cand, label, impression)
        result.labels[cand.lemma] = label
        if label == LABEL_USEFUL:
            result.useful.append(cand)

    vocab.save()
    return result


def accept_all(candidates: list[CandidatePhrase]) -> ReviewResult:
    """--non-interactive: keep every candidate, write no labels (label stays null)."""
    return ReviewResult(useful=list(candidates), labels={c.lemma: None for c in candidates})
