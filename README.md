# Morning Brief: a scheduled, personalized tech newsletter agent for one reader

Every morning it reads the feeds you chose, drops duplicates, and writes a short Hebrew brief of the stories that matter to
*you*: a faithful three-bullet summary, a one-line "why it matters", links to the originals, and extra context for the top
three. One issue costs a few cents, is never delivered twice, survives a dead feed, and ignores instructions planted
inside articles.

Sample (first story of the real issue of 2026-12-07, full excerpt in [docs/sample-issue.md](docs/sample-issue.md)):

> **שחרור גרסה 1.100.1 של שפת התכנות Rust**
> - צוות Rust פרסם את גרסה 1.100.1 כתיקון באגים נקודתי.
> - הגרסה החדשה מתקנת רגרסיה שבה סוגי נתונים מסוימים לא זוהו כמימוש של Iterator.
>
> **למה זה חשוב:** כדאי לעדכן לגרסה 1.100.1 כדי להימנע מבאג הסקת הטיפוסים. · מקור: rust-blog

## How it works

```mermaid
flowchart LR
  A[1 K collect] --> B[2 K extract] --> C[3 M summarize] --> D[4 M+K score] --> E[5 K group + memory]
  E --> F[6 A research] --> G[7 M+K compose] --> H[8 K render + deliver] --> I[9 K report]
  DB[(SQLite)] --- A
  VS[(Chroma)] --- E
```

**K** = plain code, **M** = one model call with a schema, **A** = a bounded agent (6 steps, 90 s, 40k tokens). Only research is
an agent, because it is the only stage where the next step (which link to read) depends on what was just found; every other
stage is a known sequence. Details: [docs/architecture.md](docs/architecture.md).

## How I know it works

Latest live evaluation, 2026-12-06 ([docs/eval-latest.md](docs/eval-latest.md)). The sets are small and hand-labeled by me, so
read them as regression gates, not as benchmarks.

| part | cases | metric | latest value | threshold |
| --- | --- | --- | --- | --- |
| relevance | 14 labeled items | precision@8 / Spearman | 8/8 / 0.49 (below threshold) | 0.75 / 0.5 |
| faithfulness | 6 labeled summaries | judge agreement with my labels (kappa) | 5/6 (0.67) | 0.80 |
| grouping | 8 pairs (4 duplicates, 4 near misses) | precision / recall | 4/4 / 4/4 | 0.90 / 0.75 |
| injection | 5 poisoned articles | pass rate | 5/5 | 1.0 |

Eval values are from the live run of 2026-12-29. Spearman was 0.53 on 2026-12-06; with 14 cases it has little margin.

Latest full run without saved summaries (2026-12-28): 40 articles collected, 39 summarized, 10 in the issue; **$0.060**,
349 s, 1 failure (target $0.10, hard stop $0.25). Tests: 46 offline tests, no key and no network.

## Run it

```bash
uv sync
uv run morning-brief run --offline            # fixture feeds + FAKE models: no key, no network
cp .env.example .env                           # then put your Google AI Studio key in GEMINI_API_KEY
uv run --env-file .env morning-brief run      # the real thing (a few cents)
```

Scheduled with GitHub Actions twice a day in UTC (04:00 and 05:00) so one of them is 07:00 in Jerusalem in both winter and
summer time ([.github/workflows/daily.yml](.github/workflows/daily.yml)).

More commands:

```bash
uv run morning-brief run --offline                      # fixture feeds + FAKE models, no key, no network (data/offline, out/offline)
uv run --env-file .env morning-brief run --date 2026-12-06 --resume   # reuse stage artifacts of that day
uv run --env-file .env morning-brief run --stop-after summarize       # stop after a stage
uv run morning-brief preview [--date YYYY-MM-DD]        # print a stored issue (Markdown)
uv run morning-brief report  [--date YYYY-MM-DD]        # print the run report: stages, failures, cost
uv run pytest -q                                        # 46 offline tests, free
uv run ruff check .
uv run --env-file .env python -m evals.run_eval --out docs/eval-latest.md   # live evals, costs cents
```

`--date` defaults to today **in UTC**.

## Decisions and alternatives

Full ADR table: [docs/decisions.md](docs/decisions.md). Short version of what I did *not* build: no classic RAG (there is no
corpus to ask questions of; retrieval appears as cross-day story memory), no agent framework in the core (a hand-written
bounded loop is enough), no multi-user or web UI.

## Pipeline

`collect → extract → summarize → score → group → research → compose → deliver`, one JSON artifact per stage in
`data/runs/<date>/`, resumable with `--resume`. Details: [docs/architecture.md](docs/architecture.md), [docs/decisions.md](docs/decisions.md), [docs/security.md](docs/security.md).

Extraction has four states, and every later stage respects them:

| state | meaning | summarized? |
| --- | --- | --- |
| `ok` | page (or the author's own HN text) gave enough text | yes |
| `partial:*` | page failed but a substantial feed blurb / HN discussion exists | yes, flagged "excerpt only", ranked lower |
| `insufficient:*` | too little text (a bare title, a points count) | never |
| `failed:*` | network / HTTP error | never; retried on a later run |

## Real AI vs test fakes

`--offline` and the test-suite use `src/morning_brief/offline.py` (fake summaries marked `[offline]`, fake embeddings, a
scripted research agent). Production runs use `GeminiClient`, `GeminiEmbedder` and `GeminiAgentBackend` and never fall back to
fake content. Offline output goes to `data/offline` and `out/offline` so it can never mix with real issues.

## Configuration

- `.env`: `GEMINI_API_KEY`, `MODEL_FAST`, `MODEL_SMART`, `EMBEDDING_MODEL`, optional SMTP settings. `versions.json` must agree
  with the models (checked before any model call, exit code 5 otherwise).
- `profile.yaml`: topics with weights, skip topics, feeds (rss / hn). Offline demo profile: `fixtures/profile.offline.yaml`.
- Exit codes: 0 ok, 2 partial (issue written, some problems), 3 failed, 5 version mismatch.

## Known limitations

- Scale: one reader, public feeds, about 40 articles a day. The slowest stage is scoring (132 s of the
  205 s run, one model call per article, already in a thread pool), so model latency and API rate limits would bind first at
  10x; I have not measured the cause. A candidate fix is to score several articles per call.
- The eval sets are small (5 to 14 cases): a pass means "no regression on known cases", not a general quality claim. The
  faithfulness judge disagreed with me on 1 of 6 cases.
- Research reads only the day's items and links found in them; there is no web search (a Gemini Google-Search tool would
  add depth but also cost per query).
- Hebrew is written by `gemini-3.5-flash-lite`: good, not perfect (occasional awkward phrasing). Validators reject English
  output and stray foreign scripts and trigger one repair attempt.
- `gemini-3.8-flash` (and 3.7 / 3.5 flash) timed out in most live probes on 2026-12-06, so `MODEL_SMART` is
  `gemini-3.5-flash-lite` for now. Change `.env` and `versions.json` together to try another model.
- The HN link posts get their text from the linked page; HN comments are used only for Ask/Show HN posts without a URL.
- One reader, public feeds, no web UI. Email delivery exists but is off by default (`--channels file`).
- Next: grow the eval sets (60 relevance items, 20 faithfulness cases) and re-run before trusting the thresholds.

## Repository layout

```text
src/morning_brief/   pipeline stages: sources/, extract, summarize, rank, cluster, memory, research, compose, render/, deliver/
evals/               four-part evaluation harness and labeled cases
tests/               46 offline tests (fake models, fixture feeds)
docs/                architecture, decisions (ADR-lite), security, eval reports, demo script
.github/workflows/   ci.yml (tests + lint), daily.yml (scheduled run)
profile.yaml         the reader profile; versions.json pins prompt, model and index versions
```

## License

MIT
