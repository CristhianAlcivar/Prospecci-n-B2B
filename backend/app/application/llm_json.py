"""Robust extraction of JSON payloads from LLM text responses.

LLMs often wrap JSON in prose or ```json fences. These helpers find and
parse the payload without raising; callers treat ``None`` as "the model
did not answer in the expected format" and fall back gracefully (which is
also what happens offline with the FakeLLM).
"""
from __future__ import annotations

import json
import re

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _candidates(text: str, open_ch: str, close_ch: str) -> list[str]:
    """Fenced blocks first, then the widest open..close span in the raw text."""
    out = [m.strip() for m in _FENCE_RE.findall(text)]
    start, end = text.find(open_ch), text.rfind(close_ch)
    if start != -1 and end > start:
        out.append(text[start : end + 1])
    return out


def extract_json_object(text: str | None) -> dict | None:
    """Best-effort parse of a JSON object embedded in an LLM reply."""
    if not text:
        return None
    for cand in _candidates(text, "{", "}"):
        try:
            data = json.loads(cand)
        except (ValueError, TypeError):
            continue
        if isinstance(data, dict):
            return data
    return None


def extract_json_array(text: str | None) -> list | None:
    """Best-effort parse of a JSON array embedded in an LLM reply."""
    if not text:
        return None
    for cand in _candidates(text, "[", "]"):
        try:
            data = json.loads(cand)
        except (ValueError, TypeError):
            continue
        if isinstance(data, list):
            return data
    return None


def str_list(value: object, *, limit: int = 12, max_len: int = 120) -> list[str]:
    """Coerce an LLM-provided value into a clean list of short strings."""
    if isinstance(value, str):
        value = [p for p in re.split(r"[,;\n]", value)]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        if not isinstance(item, (str, int, float)):
            continue
        s = str(item).strip()
        if s and s[:max_len] not in out:
            out.append(s[:max_len])
        if len(out) >= limit:
            break
    return out


def clamp_int(value: object, *, lo: int = 0, hi: int = 100) -> int | None:
    """Coerce an LLM-provided score into an int within [lo, hi]."""
    try:
        n = int(round(float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return max(lo, min(hi, n))
