"""Hacker News front page through the public Algolia API. Parsing is pure; fetching is one GET.

A link post carries no text of its own: the linked page is extracted later. An Ask/Show HN post without an
external URL points at its own HN item page, and its `story_text` is the article. Points are not text and are
never placed in `summary` (a points count must not be mistaken for content).
"""

from __future__ import annotations

from typing import Any

import httpx

from morning_brief.config import SourceSpec
from morning_brief.sources.base import Article

API = "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30"
ITEM_URL = "https://news.ycombinator.com/item?id="


def parse_hn(payload: dict[str, Any], source: str = "hn") -> list[Article]:
    articles = []
    for hit in payload.get("hits", []):
        title = hit.get("title")
        if not title:
            continue
        url = hit.get("url") or f"{ITEM_URL}{hit.get('objectID')}"
        articles.append(Article.create(url=url, source=source, title=title, published_at=hit.get("created_at"), summary=hit.get("story_text") or ""))
    return articles


def collect_hn(spec: SourceSpec, http: httpx.Client) -> list[Article]:
    response = http.get(spec.url or API, timeout=15.0, headers={"User-Agent": "morning-brief/0.1"})
    response.raise_for_status()
    return parse_hn(response.json(), spec.name)
