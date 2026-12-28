"""Stage 3: structured summaries. One repair attempt, per-article isolation, stored once, traced and budgeted."""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from morning_brief.budget import BudgetExceeded, BudgetGuard
from morning_brief.extract import is_summarizable, status_kind
from morning_brief.llm import prompts
from morning_brief.llm.client import LLMClient, LLMError, resilient_complete
from morning_brief.llm.schemas import ArticleSummary, response_format_for
from morning_brief.security import neutralize_delimiters, redact
from morning_brief.sources.base import Article
from morning_brief.store import Store
from morning_brief.tracing import Tracer, estimate_cost

LANGUAGE_NAMES = {"he": "Hebrew", "en": "English"}
SUMMARY_FORMAT = response_format_for(ArticleSummary)


@dataclass
class SummaryResult:
    summaries: dict[str, ArticleSummary] = field(default_factory=dict)
    reused: int = 0
    failures: list[str] = field(default_factory=list)
    budget_stopped: bool = False
    skipped: list[str] = field(default_factory=list)  # not summarizable (insufficient / failed extraction): a note, not an error


def build_prompt(article: Article) -> str:
    excerpt = "\n<note>Only an excerpt or a discussion thread is available, not the full article. Use only what is stated; do not guess the rest.</note>" if status_kind(article.extract_status) == "partial" else ""
    return f"<article>\n<title>{neutralize_delimiters(article.title)}</title>{excerpt}\n{neutralize_delimiters(article.text.strip())}\n</article>"


def input_fingerprint(article: Article, prompt_id: str) -> str:
    """Cache key for a summary: same text, same prompt version, same extraction quality. Anything else is a new summary."""
    return hashlib.sha256(f"{prompt_id}\x00{status_kind(article.extract_status)}\x00{article.title}\x00{article.text}".encode()).hexdigest()[:16]


HEBREW = re.compile(r"[\u0590-\u05FF]")
LATIN = re.compile(r"[A-Za-z]")
FOREIGN_SCRIPT = re.compile(r"[\u0400-\u04FF\u0600-\u06FF\u0750-\u077F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF\u0E00-\u0E7F]")  # Cyrillic, Arabic, Japanese, Chinese, Korean, Thai


def check_language(summary: ArticleSummary, language: str, source_text: str = "") -> None:
    """The model sometimes answers in the article's language. For a Hebrew reader that is a validation error, so the repair attempt fires."""
    if not summary.is_article:
        return
    text = " ".join([summary.headline, *summary.bullets, summary.why_it_matters])
    if FOREIGN_SCRIPT.search(text) and not FOREIGN_SCRIPT.search(source_text):
        found = ", ".join(f"{c} (U+{ord(c):04X})" for c in list(dict.fromkeys(FOREIGN_SCRIPT.findall(text)))[:10])
        raise ValueError(f"the entry contains characters from a foreign script: {found}; write only in the reader's language")
    if language != "he":
        return
    hebrew, latin = len(HEBREW.findall(text)), len(LATIN.findall(text))
    if hebrew + latin and hebrew / (hebrew + latin) < 0.35:
        raise ValueError("the entry must be written in Hebrew (product names and identifiers may stay in Latin script)")


def summarize_one(article: Article, client: LLMClient, system: str, *, fallback: LLMClient | None = None, tracer: Tracer | None = None, guard: BudgetGuard | None = None, language: str = "en") -> tuple[ArticleSummary, dict[str, Any]]:
    """Ask, validate, repair once. Returns the summary and what it cost (all attempts, whichever model answered).

    Raises LLMError when primary and fallback both failed, ValidationError when two outputs were invalid.
    """
    prompt = build_prompt(article)
    usage: dict[str, Any] = {"model": client.model, "tokens_in": 0, "tokens_out": 0, "cost": 0.0}
    last_error: Exception | None = None
    for attempt in range(2):
        outcome = resilient_complete(client, prompt, fallback=fallback, system=system, max_output_tokens=500, temperature=0.1, response_format=SUMMARY_FORMAT)
        if outcome.completion is None:
            raise LLMError("; ".join(outcome.errors))
        completion = outcome.completion
        model = client.model if outcome.source == "primary" or fallback is None else fallback.model
        cost = estimate_cost(model, completion.input_tokens - completion.cached_tokens, completion.output_tokens, cached_tokens=completion.cached_tokens)
        usage.update(model=model, tokens_in=usage["tokens_in"] + completion.input_tokens, tokens_out=usage["tokens_out"] + completion.output_tokens, cost=usage["cost"] + cost)
        if tracer:
            tracer.event("summarize.call", article.id, model=model, source=outcome.source, attempt=attempt + 1, input_tokens=completion.input_tokens, output_tokens=completion.output_tokens, cached_tokens=completion.cached_tokens, cost_usd=round(cost, 6), latency_s=round(completion.latency_s, 2), attempts=completion.attempts)
        if guard:
            guard.charge(model, input_tokens=completion.input_tokens, output_tokens=completion.output_tokens, cached_tokens=completion.cached_tokens, stage="summarize")
        try:
            summary = ArticleSummary.model_validate_json(completion.text)
            try:
                check_language(summary, language, article.text)
            except ValueError as exc:
                raise ValidationError.from_exception_data("ArticleSummary", [{"type": "value_error", "loc": (), "input": None, "ctx": {"error": exc}}]) from exc
            return summary, usage
        except ValidationError as exc:
            last_error = exc
            if tracer:
                tracer.event("summarize.rejected", article.id, attempt=attempt + 1, reason=redact(str(exc))[:500], output=redact(completion.text)[:2000])
            prompt = f"{build_prompt(article)}\n\n<previous_output>\n{neutralize_delimiters(completion.text[:2000])}\n</previous_output>\n\nYour previous output, shown above, was rejected by the validator:\n{exc}\n\nReturn a corrected JSON object only."
    raise last_error  # type: ignore[misc]


def summarize_articles(articles: list[Article], client: LLMClient, store: Store, *, fallback: LLMClient | None = None, tracer: Tracer | None = None, guard: BudgetGuard | None = None, prompt_version: int = 2, concurrency: int = 3, language: str = "en") -> SummaryResult:
    result = SummaryResult()
    template = prompts.load("summarize", prompt_version)
    system = prompts.render(template, language=LANGUAGE_NAMES.get(language, language)) if template.variables else template.body
    todo: list[Article] = []
    for article in articles:
        if not is_summarizable(article):  # failed / insufficient / pending: a title or a points count never becomes a summary
            result.skipped.append(f"{article.id}: not summarized ({article.extract_status})")
            continue
        cached = store.get_summary(article.id, input_fingerprint(article, f"{template.id}:{language}"))
        if cached:
            result.summaries[article.id] = ArticleSummary.model_validate_json(cached)
            result.reused += 1
        else:
            todo.append(article)

    def work(article: Article) -> tuple[str, ArticleSummary | None, dict[str, Any] | None, str | None]:
        try:
            summary, usage = summarize_one(article, client, system, fallback=fallback, tracer=tracer, guard=guard, language=language)
            return article.id, summary, usage, None
        except BudgetExceeded as exc:
            return article.id, None, None, f"budget: {exc}"
        except (LLMError, ValidationError) as exc:
            return article.id, None, None, f"{type(exc).__name__}: {str(exc)[:120]}"

    by_id = {a.id: a for a in todo}
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        for article_id, summary, usage, error in pool.map(work, todo):
            if summary is not None and usage is not None:
                result.summaries[article_id] = summary
                store.save_summary(article_id, summary.model_dump_json(), model=usage["model"], tokens_in=usage["tokens_in"], tokens_out=usage["tokens_out"], cost=round(usage["cost"], 6), input_sha=input_fingerprint(by_id[article_id], f"{template.id}:{language}"))
            else:
                result.failures.append(f"{article_id}: {error}")
                if error and error.startswith("budget"):
                    result.budget_stopped = True
    return result
