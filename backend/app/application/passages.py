"""Pick the relevant passages of a page before it goes into a prompt.

The agents used to send the first N characters of every page. On a real site
those characters are the header, the menu and the cookie banner, so the LLM
saw everything except the paragraph that mentions the call center. This helper
splits the text into sentence-sized chunks, scores each one by how many of the
topic's keywords it contains, and keeps the best chunks (in reading order) up
to the character budget. With no keyword hit it falls back to the head of the
page, which is what the old behaviour did anyway.

Pure text processing — no I/O, deterministic, safe to call on any input.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

_SENTENCE_RE = re.compile(r"(?<=[.!?;|])\s+|\s[•·»|]\s")
_SEPARATOR = " … "


def normalize(text: str) -> str:
    """Lowercase and strip accents so "Atención" matches "atencion"."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _keyword_patterns(keywords: Iterable[str]) -> list[re.Pattern[str]]:
    out: list[re.Pattern[str]] = []
    seen: set[str] = set()
    for kw in keywords:
        norm = normalize(kw).strip()
        if not norm or norm in seen:
            continue
        seen.add(norm)
        # Word boundaries so short terms ("ti", "app") do not fire inside
        # unrelated words; a trailing letter run lets "queja" match "quejas".
        out.append(re.compile(rf"(?<![a-z0-9]){re.escape(norm)}[a-z]{{0,3}}(?![a-z0-9])"))
    return out


def _chunks(text: str, window: int) -> list[str]:
    """Sentence-sized chunks no longer than ``window`` characters. Sentences
    are NOT merged: gluing a relevant sentence to the menu around it would
    spend the budget on the menu."""
    out: list[str] = []
    for piece in _SENTENCE_RE.split(text):
        piece = piece.strip()
        while len(piece) > window:  # a wall of text with no punctuation
            cut = piece.rfind(" ", 0, window)
            cut = cut if cut > window // 2 else window
            out.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            out.append(piece)
    return out


def keyword_hits(text: str, keywords: Iterable[str]) -> int:
    """How many distinct keywords occur in ``text``."""
    norm = normalize(text)
    return sum(1 for pat in _keyword_patterns(keywords) if pat.search(norm))


def select_passages(
    text: str | None,
    keywords: Iterable[str] | None,
    max_chars: int = 1100,
    *,
    window: int = 320,
) -> str:
    """The parts of ``text`` most relevant to ``keywords``, at most
    ``max_chars`` long (plus separators). Short texts come back whole.

    Each matching sentence is scored by the number of distinct keywords it
    contains; the best ones are kept (ties: reading order) and returned in
    reading order."""
    clean = " ".join((text or "").split())
    if len(clean) <= max_chars:
        return clean
    patterns = _keyword_patterns(keywords or [])
    if not patterns:
        return clean[:max_chars]
    chunks = _chunks(clean, window)
    scored: list[tuple[int, int]] = []  # (score, index)
    for i, chunk in enumerate(chunks):
        norm = normalize(chunk)
        score = sum(1 for pat in patterns if pat.search(norm))
        if score:
            scored.append((score, i))
    if not scored:
        return clean[:max_chars]
    # Best chunks first; ties keep reading order.
    scored.sort(key=lambda t: (-t[0], t[1]))
    picked: list[int] = []
    used = 0
    for _score, i in scored:
        size = len(chunks[i])
        if used + size > max_chars:
            if not picked:  # always return something: trim the best chunk
                return chunks[i][:max_chars]
            continue
        picked.append(i)
        used += size
    picked.sort()
    parts: list[str] = []
    for n, i in enumerate(picked):
        if n:  # adjacent sentences read as one passage; gaps are marked
            parts.append(" " if i == picked[n - 1] + 1 else _SEPARATOR)
        parts.append(chunks[i])
    return "".join(parts)
