# Morning Brief

A personalized daily tech newsletter for one software engineer, written in Hebrew. It collects articles from the feeds you
chose, extracts and summarizes them with Gemini, ranks them against `profile.yaml`, groups duplicates, adds grounded
research context to the top stories, and writes an HTML + Markdown issue to `out/`.

Hebrew operations guide: [docs/operations-he.md](docs/operations-he.md) · demo script: [docs/demo-he.md](docs/demo-he.md)

## Quick start

```bash
uv sync
cp .env.example .env                   # then put your Google AI Studio key in GEMINI_API_KEY
uv run --env-file .env morning-brief run
explorer.exe "$(wslpath -w out/brief-$(date -u +%F).html)"     # WSL: opens the issue in the Windows browser
```

Other commands (all verified):

```bash
uv run morning-brief run --offline                      # fixture feeds + FAKE models, no key, no network (data/offline, out/offline)
uv run --env-file .env morning-brief run --date 2026-12-06 --resume   # reuse stage artifacts of that day
uv run --env-file .env morning-brief run --stop-after summarize       # stop after a stage
uv run morning-brief preview [--date YYYY-MM-DD]        # print a stored issue (Markdown)
uv run morning-brief report  [--date YYYY-MM-DD]        # print the run report: stages, failures, cost
uv run pytest -q                                        # 42 offline tests, free
uv run ruff check .
uv run --env-file .env python -m evals.run_eval --out docs/eval-latest.md   # live evals, costs cents
```

`--date` defaults to today **in UTC**. A run costs about $0.03 for 16 articles with the current models (budget guard: $0.25).

## Pipeline

`collect → extract → summarize → score → group → research → compose → deliver`, one JSON artifact per stage in
`data/runs/<date>/`, resumable with `--resume`. Only research is an agent (bounded: 6 steps, 90 s, 40k tokens); the rest are
plain code or single schema-validated model calls. Details: [docs/architecture.md](docs/architecture.md),
[docs/decisions.md](docs/decisions.md), [docs/security.md](docs/security.md).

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

- Research reads only the day's items and links found in them; there is no web search (a Gemini Google-Search tool would
  add depth but also cost per query).
- Hebrew is written by `gemini-3.5-flash-lite`: good, not perfect (occasional awkward phrasing). Validators reject English
  output and stray foreign scripts and trigger one repair attempt.
- `gemini-3.8-flash` (and 3.7 / 3.5 flash) timed out in most live probes on 2026-12-06, so `MODEL_SMART` is
  `gemini-3.5-flash-lite` for now. Change `.env` and `versions.json` together to try another model.
- The HN link posts get their text from the linked page; HN comments are used only for Ask/Show HN posts without a URL.
- One reader, public feeds, no web UI. Email delivery exists but is off by default (`--channels file`).
