"""Sources: each one turns a feed into Article rows and never raises past `collect`."""

from __future__ import annotations

from collections.abc import Callable

import httpx

from morning_brief.config import Profile, SourceSpec
from morning_brief.sources.base import Article
from morning_brief.sources.hn import collect_hn
from morning_brief.sources.rss import collect_rss

Collector = Callable[[SourceSpec, httpx.Client], list[Article]]
COLLECTORS: dict[str, Collector] = {"rss": collect_rss, "hn": collect_hn}


def collect(profile: Profile, http: httpx.Client, *, collectors: dict[str, Collector] | None = None) -> tuple[list[Article], list[str]]:
    """Run every source; a failing source is a line in `failures`, never an exception (N3)."""
    collectors = collectors or COLLECTORS
    articles: list[Article] = []
    failures: list[str] = []
    seen: set[str] = set()
    for spec in profile.sources:
        try:
            for article in collectors[spec.kind](spec, http):
                if article.id not in seen:
                    seen.add(article.id)
                    articles.append(article)
        except Exception as exc:  # noqa: BLE001 - one dead feed must not kill the run
            failures.append(f"{spec.name}: {type(exc).__name__}: {exc}")
    return articles, failures


def interleave(articles: list[Article]) -> list[Article]:
    """Round-robin across sources, so a cap on the day's articles cannot be eaten by whichever feed came first."""
    queues: dict[str, list[Article]] = {}
    for article in articles:
        queues.setdefault(article.source, []).append(article)
    ordered: list[Article] = []
    while any(queues.values()):
        for queue in queues.values():
            if queue:
                ordered.append(queue.pop(0))
    return ordered
