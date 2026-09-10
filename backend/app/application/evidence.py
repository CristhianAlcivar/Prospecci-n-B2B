"""Consolidate scraping-evidence rows gathered across several agent passes.

Each row is ``{url, title, source: "site"|"web", snippet}``. The research and
buy-signal agents each read pages; this merges their findings into one list
the UI can render — deduped by URL, company-site pages first.
"""
from __future__ import annotations


def merge_evidence(*groups: list[dict] | None, limit: int = 24) -> list[dict]:
    by_url: dict[str, dict] = {}
    order: list[str] = []
    for group in groups:
        for row in group or []:
            url = (row.get("url") or "").strip()
            if not url:
                continue
            if url not in by_url:
                by_url[url] = dict(row)
                order.append(url)
            else:  # keep the first non-empty title/snippet seen for this URL
                cur = by_url[url]
                if not cur.get("title") and row.get("title"):
                    cur["title"] = row["title"]
                if not cur.get("snippet") and row.get("snippet"):
                    cur["snippet"] = row["snippet"]
    rows = [by_url[u] for u in order]
    # Company-site pages first (more authoritative), then web mentions.
    rows.sort(key=lambda r: 0 if r.get("source") == "site" else 1)
    return rows[:limit]
