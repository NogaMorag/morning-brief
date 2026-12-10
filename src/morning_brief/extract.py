"""Main-text extraction: polite, bounded, and tolerant. A failed article is a status, not an exception.

Four outcomes, encoded as the prefix of `Article.extract_status` (the suffix says why):

- ``ok``            the page itself (or the author's own HN text) gave enough text. Summarize normally.
- ``partial:<why>`` the page failed, but the feed blurb or HN discussion is substantial. Summarize, flagged as an excerpt.
- ``insufficient:<why>``  something was reachable but too little to summarize (a bare title, "N points"). Never summarized.
- ``failed:<why>``  nothing usable (network error, HTTP error). Never summarized; retried on a later run.

Downstream stages must go through `is_summarizable`, never through `bool(article.text)`.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx
import trafilatura

from morning_brief.sources.base import Article, strip_html

MAX_CHARS = 6000
MIN_CHARS = 200
HN_ITEM_API = "https://hn.algolia.com/api/v1/items/"
HN_COMMENTS = 5
HN_COMMENT_CHARS = 700

OK, PARTIAL, INSUFFICIENT, FAILED = "ok", "partial", "insufficient", "failed"


def status_kind(status: str) -> str:
    """'partial:feed-blurb' -> 'partial'. Legacy 'skipped:*' (old runs) counts as failed."""
    kind = status.split(":", 1)[0]
    return kind if kind in (OK, PARTIAL, INSUFFICIENT, FAILED, "pending") else FAILED


def is_summarizable(article: Article) -> bool:
    return status_kind(article.extract_status) in (OK, PARTIAL) and len(article.text.strip()) >= MIN_CHARS


def needs_extraction(status: str) -> bool:
    """Pending, or a transient failure worth another try. Insufficient and partial are settled verdicts."""
    return status_kind(status) in ("pending", FAILED)


def extract_text(html: str) -> str:
    return (trafilatura.extract(html, include_comments=False, include_tables=False) or "").strip()


def is_hn_item_page(url: str) -> bool:
    parts = urlsplit(url)
    return parts.netloc.lower() == "news.ycombinator.com" and parts.path == "/item"


def _hn_item_id(url: str) -> str | None:
    for pair in urlsplit(url).query.split("&"):
        key, _, value = pair.partition("=")
        if key == "id" and value.isdigit():
            return value
    return None


def extract_hn_item(article: Article, http: httpx.Client) -> Article:
    """An HN post with no external URL: its own text is the article; the top comments are discussion context."""
    own = strip_html(article.summary)
    comments: list[str] = []
    item_id = _hn_item_id(article.url)
    if item_id:
        try:
            response = http.get(f"{HN_ITEM_API}{item_id}", timeout=10.0, headers={"User-Agent": "morning-brief/0.1"})
            response.raise_for_status()
            data = response.json()
            own = strip_html(data.get("text") or "") or own
            for child in (data.get("children") or [])[: HN_COMMENTS * 2]:
                text = strip_html(child.get("text") or "")
                if text:
                    comments.append(text[:HN_COMMENT_CHARS])
                if len(comments) >= HN_COMMENTS:
                    break
        except Exception as exc:  # noqa: BLE001 - the post's own text may still be enough
            if len(own) < MIN_CHARS:
                article.extract_status = f"failed:{type(exc).__name__}"
                article.text = ""
                return article
    discussion = ("Top comments:\n" + "\n".join(f"- {c}" for c in comments)) if comments else ""
    article.text = "\n\n".join(part for part in (own, discussion) if part)[:MAX_CHARS]
    if len(own) >= MIN_CHARS:
        article.extract_status = OK
    elif len(article.text) >= MIN_CHARS:
        article.extract_status = f"{PARTIAL}:discussion-only"
    else:
        article.text, article.extract_status = "", f"{INSUFFICIENT}:hn-post-too-short"
    return article


def fetch_and_extract(article: Article, http: httpx.Client, *, max_chars: int = MAX_CHARS) -> Article:
    if is_hn_item_page(article.url):
        return extract_hn_item(article, http)
    try:
        response = http.get(article.url, timeout=10.0, follow_redirects=True, headers={"User-Agent": "morning-brief/0.1"})
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if "html" not in content_type and "text" not in content_type:
            return _fallback(article, INSUFFICIENT, f"content-type:{content_type.split(';')[0] or 'unknown'}")
        text = extract_text(response.text)
        if len(text) < MIN_CHARS:
            return _fallback(article, INSUFFICIENT, "too-short")
        article.text = text[:max_chars]
        article.extract_status = OK
        return article
    except Exception as exc:  # noqa: BLE001 - per-article isolation: the run continues
        return _fallback(article, FAILED, type(exc).__name__)


def _fallback(article: Article, kind: str, why: str) -> Article:
    """The page did not give text. A substantial feed blurb upgrades the verdict to partial; nothing else does."""
    blurb = strip_html(article.summary)
    if len(blurb) >= MIN_CHARS:
        article.text = blurb[:MAX_CHARS]
        article.extract_status = f"{PARTIAL}:feed-blurb ({kind}:{why})"
    else:
        article.text = ""  # a title or a few words is not content
        article.extract_status = f"{kind}:{why}"
    return article


def extract_all(articles: list[Article], http: httpx.Client, *, concurrency: int = 4) -> list[Article]:
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        return list(pool.map(lambda a: fetch_and_extract(a, http), articles))
