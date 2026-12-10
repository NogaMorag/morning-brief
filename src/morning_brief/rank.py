"""Stage 4: relevance for one specific reader. The model scores with a reason; code applies the rules it is better at."""

from __future__ import annotations

import datetime as dt
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from pydantic import ValidationError

from morning_brief.budget import BudgetExceeded, BudgetGuard
from morning_brief.config import Profile
from morning_brief.extract import status_kind
from morning_brief.llm import prompts
from morning_brief.llm.client import LLMClient, resilient_complete
from morning_brief.llm.schemas import ArticleSummary, Relevance, response_format_for
from morning_brief.sources.base import Article

RELEVANCE_FORMAT = response_format_for(Relevance)


@dataclass
class Scored:
    article_id: str
    llm_score: int
    reason: str
    boosts: dict[str, float] = field(default_factory=dict)

    @property
    def final(self) -> float:
        return max(0.0, self.llm_score + sum(self.boosts.values()))


def rule_boosts(article: Article, summary: ArticleSummary, profile: Profile, *, now: dt.datetime) -> dict[str, float]:
    """What code decides better than a model: source weight, recency decay, skip topics, keyword hits."""
    boosts: dict[str, float] = {}
    source = next((s for s in profile.sources if s.name == article.source), None)
    if source:
        boosts["source_weight"] = round((source.weight - 1.0) * 20, 1)  # weight 0.8 -> -4, weight 1.2 -> +4
    if article.published_at:
        age_hours = max(0.0, (now - dt.datetime.fromisoformat(article.published_at)).total_seconds() / 3600)
        boosts["recency"] = round(10 * math.exp(-age_hours / 36), 1)  # +10 fresh, ~+5 after a day and a half
    haystack = f"{article.title} {summary.headline} {' '.join(summary.tags)}".lower()
    if any(skip.lower() in haystack for skip in profile.skip_topics):
        boosts["skip_topic"] = -100.0
    hits = sum(1 for topic in profile.topics for keyword in topic.keywords if keyword.lower() in haystack)
    if status_kind(article.extract_status) == "partial":
        boosts["excerpt_only"] = -10.0  # built from a blurb or discussion thread: less reliable, never a top story by default
    if hits:
        boosts["keyword_hits"] = min(15.0, 5.0 * hits)
    return boosts


def build_prompt(summary: ArticleSummary, article: Article) -> str:
    bullets = "\n".join(f"- {b}" for b in summary.bullets)
    return f"<item>\ntitle: {article.title}\nheadline: {summary.headline}\n{bullets}\n{summary.why_it_matters}\ntags: {', '.join(summary.tags)}\n</item>"


def score_articles(items: list[tuple[Article, ArticleSummary]], profile: Profile, client: LLMClient, *, fallback: LLMClient | None = None, guard: BudgetGuard | None = None, now: dt.datetime | None = None, prompt_version: int = 1, concurrency: int = 4) -> tuple[list[Scored], list[str]]:
    now = now or dt.datetime.now(tz=dt.UTC)
    system = prompts.render(prompts.load("score", prompt_version), profile=profile.as_prompt_block())
    def work(pair: tuple[Article, ArticleSummary]) -> tuple[Scored, str | None]:
        article, summary = pair
        boosts = rule_boosts(article, summary, profile, now=now)
        if boosts.get("skip_topic"):
            return Scored(article.id, 0, "skip topic", boosts), None
        outcome = resilient_complete(client, build_prompt(summary, article), fallback=fallback, system=system, max_output_tokens=200, temperature=0.0, response_format=RELEVANCE_FORMAT)
        if outcome.completion is None:  # primary and fallback both failed: degrade, do not drop
            return Scored(article.id, 50, "scoring failed: neutral score", boosts), f"{article.id}: {'; '.join(outcome.errors)}"
        model = client.model if outcome.source == "primary" or fallback is None else fallback.model
        try:
            if guard:
                guard.charge(model, input_tokens=outcome.completion.input_tokens, output_tokens=outcome.completion.output_tokens, cached_tokens=outcome.completion.cached_tokens, stage="score")
            relevance = Relevance.model_validate_json(outcome.completion.text)
            return Scored(article.id, relevance.score, relevance.reason, boosts), None
        except BudgetExceeded as exc:
            return Scored(article.id, 50, "budget exhausted: neutral score", boosts), f"{article.id}: budget: {exc}"
        except ValidationError as exc:
            return Scored(article.id, 50, "scoring failed: neutral score", boosts), f"{article.id}: {type(exc).__name__}"

    todo = [(a, s) for a, s in items if s.is_article]
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        results = list(pool.map(work, todo))  # map keeps input order, so the result is deterministic
    scored = [sc for sc, _ in results]
    failures = [err for _, err in results if err]
    scored.sort(key=lambda s: -s.final)
    return scored, failures
