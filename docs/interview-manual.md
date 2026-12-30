# Morning Brief: Interview Manual

Four parts: (1) how to present it in an interview, (2) how the code works in plain language, (3) how to run it, (4) what else you should know.
Every number and claim here comes from the code or from runs done on 2026-12-06. If you change the project, re-check them.

---

## Part 1. How to explain it in an interview

### 1.1 Honesty first

The base architecture came from a course reference repo (the README says "Reference implementation for the course capstone"). Do not claim you designed all of it. Say it clearly and then talk about **what you took over, verified and fixed**. Interviewers trust "here is the bug I found and how I proved it" far more than a polished story. Section 1.6 lists those stories.

### 1.2 The 30-second pitch

> "Morning Brief is a daily personalized tech newsletter for one engineer, written in Hebrew. It pulls articles from Hacker News and several blogs, extracts the text, summarizes each article with Gemini into a validated structure, ranks them against my interest profile, removes duplicates with embeddings, adds grounded research context to the top stories with a small bounded agent, and renders an HTML and Markdown issue. A full run of 40 articles costs about six cents and has a hard budget cap."

### 1.3 The 2-minute version (structure it like this)

1. **Problem:** too many articles, little time; I want the 3 that matter to me.
2. **Architecture:** an 8-stage pipeline (collect → extract → summarize → score → group → research → compose → deliver). Each stage writes a JSON artifact, so a failed run resumes. Most stages are plain code; only some are single LLM calls with a schema; **only research is an agent**.
3. **Key engineering ideas:** structured output with validation and one repair attempt; trust boundaries against prompt injection; a budget guard; per-item failure isolation; evals with thresholds.
4. **What I'm proud of:** I ran it against the real API and found bugs that tests with fakes could not reveal (section 1.6).
5. **Limits:** one reader, no web search in research, Hebrew quality is good but not perfect.

### 1.4 Architecture diagram you can draw on a whiteboard

```
feeds (RSS, HN API)
   │ collect          plain code: parse, canonical URL, dedupe by id, round-robin across sources
   ▼
 extract              plain code: download page, trafilatura -> main text. 4 states: ok / partial / insufficient / failed
   ▼
 summarize            LLM (fast model), schema-validated JSON, Hebrew, 1 repair attempt, cached in SQLite
   ▼
 score                LLM relevance 0-100 vs profile.yaml + code rules (source weight, recency, keywords, skip topics)
   ▼
 group                embeddings + union-find, cosine >= 0.88, never merge same-source items; Chroma = memory across days
   ▼
 research (top 3)     AGENT: tools search_items / read_item / fetch_url, max 6 steps, 90 s, 40k tokens
   ▼
 compose              code builds the issue; LLM writes only a 2-sentence intro
   ▼
 deliver              files in out/ (email exists but is off)
```

Side systems: SQLite (source of truth), traces (JSONL per run), run report (cost per stage), budget guard ($0.25 cap), security checks.

### 1.5 Design decisions and how to defend them

| Decision | Alternative | Your answer |
| --- | --- | --- |
| Fixed pipeline, agent only for research | An agent for everything | "The code already knows the next step in 7 of 8 stages. Agents add cost, latency and nondeterminism. Research is the one place where the model must decide what to read next." |
| Structured output (Pydantic schema) + validation + 1 repair | Free text and regex | "The schema is a contract. Validators enforce rules the schema can't (3 different bullets, Hebrew text, no foreign scripts). On failure I send the validator error back once, then give up on that item instead of publishing garbage." |
| Per-item isolation | Fail the whole run | "One dead feed or bad article must not kill the issue. Failures are recorded and shown in the report." |
| Four extraction states | Use the feed blurb when extraction fails | "That was a bug: a failed page silently became a 'successful' summary based on a title or a points count. Now only `ok` and `partial` are summarized; `partial` is flagged in the issue and ranked lower." |
| Embeddings + union-find for duplicates | Ask the LLM to compare pairs | "Cheap, deterministic, and measurable. I measured real similarity scores before choosing the threshold." |
| Chroma only for cross-day memory | Chroma for everything | "A day has ~40 items; numpy is enough. Chroma earns its place only for persistence plus a date filter ('follow-up to a story from...')." |
| SQLite | Postgres | "One reader, one writer, zero operations." |
| Cost guard in code | Trust the provider's bill | "A loop or a bad feed must not become a bill. The guard raises when spend passes $0.25 and the stage degrades instead of crashing." |
| Cache key = text + prompt version + extraction state + language | Key by article id only | "Otherwise a summary made from an excerpt, or from an old prompt, would be reused forever." |
| Links come only from code | Let the model write links | "The model's text is scanned: no URLs, no HTML. The rendered issue is checked against the set of URLs the code placed." |
| Fake clients in tests, real in production, separated | One mixed mode | "`--offline` writes to `data/offline` and `out/offline`, and fake output is marked `[offline]`, so it can never be confused with a real issue." |

### 1.6 Stories to tell (STAR format). These are real, with evidence

1. **"The embedder silently returned one vector for many texts."**
   Situation: first live smoke test. Action: `embed(["hello", "שלום", "rust"])` returned shape (1, 768). The API merges a bare list of strings into one embedding. Fix: one `Content` object per text, plus a check that the count of vectors equals the count of texts, plus a regression test. Lesson: fakes pass tests that reality fails; always smoke-test against the real API.

2. **"The research agent failed on every real call."**
   Offline it worked. Live, the second request returned HTTP 400: "Function call is missing a thought_signature". The model emits a `thought` step with a signature that must be replayed in history. I reproduced it in isolation, fixed the history replay, and added a test with a strict fake backend that rejects history without the thought step. Lesson: protocol details of tool-calling APIs.

3. **"Failed extraction became a fake summary."**
   Hacker News Ask HN posts have no external URL, so extraction failed; the fallback put "95 points on Hacker News" in `text` and the summarizer happily summarized it. Fix: four states, summarizer never touches `insufficient`/`failed`, HN uses `story_text` and top comments. Tests assert the model is not even called.

4. **"I measured before tuning clustering."**
   Hypothesis: the false merge was caused by the fake embedder. I embedded real data and printed the top similarity pairs: the true cross-source duplicate scored 0.95; the false pair (Rust 1.100.0 vs 1.100.1, two different releases of one feed) scored 0.91-0.92. So the real embedder was fine and the problem was "siblings in one feed". Fix: never merge items from the same source; threshold 0.86 → 0.88. I say openly that the evidence is a small sample.

5. **"Model choice from measurements."**
   `gemini-3.8-flash` timed out in about 4 of 5 trivial calls (40-120 s); `3.7-flash` and `3.5-flash` were also flaky; `3.5-flash-lite` answered in about 3 s. I switched the "smart" model to flash-lite and documented how to revert. Lesson: evaluate latency/reliability, not only quality.

6. **"The model got the weekday wrong."**
   The intro said Saturday for a Sunday (2026-12-06). Fix: compute the weekday in code and pass it in. Principle: don't ask an LLM for what code can compute.

7. **"The LLM judge was too strict."**
   Faithfulness agreement with my labels was 0.5 (kappa 0). The judge treated the advice sentence ("why it matters") as a factual claim. I rewrote the judge prompt (facts in headline/bullets must be in the article; advice may infer but add no new facts), and also made the evals use the production summary prompt. Result: agreement 0.83, kappa 0.67. I did not lower thresholds.

8. **Smaller wins:** Arabic characters leaked into a Hebrew sentence → validator rejects foreign scripts and triggers repair; file delivery refused to refresh on re-run ("already delivered") → file delivery now always overwrites, only email is once-only; scoring was sequential → parallel with a lock on the budget guard.

### 1.7 Likely questions and good answers

- **How do you prevent hallucinations?** Prompt rules (only facts in the text, no background from memory); an `is_article=false` escape hatch; excerpts flagged; research restricted to tools whose results are the only allowed evidence and a "NO_ADDITIONAL_CONTEXT" answer; source links come from code; evals with an LLM judge calibrated against my human labels. Be honest: not eliminated, reduced and measured.
- **How do you handle prompt injection?** Article text is untrusted data inside tags; delimiter tags inside the text are defanged; every model string is checked for links, HTML and instruction echoes; the final issue is checked against allowed URLs; the agent's tools are read-only and `fetch_url` only follows links found in an item it already read; delivery is not a tool. There are 5 injection eval cases (pass rate 1.0).
- **How do you evaluate it?** `evals/run_eval.py`: relevance (precision@8 and Spearman against 14 labeled items), faithfulness (judge vs 6 human labels, kappa), grouping (8 duplicate pairs), injection (5 cases). Thresholds are a regression gate. Latest live (2026-12-29): 1.0 / 0.49 / 0.83 / 1.0 / 1.0 / 1.0, so Spearman is just below its 0.5 threshold. Say the sets are small.
- **What happens when the API fails?** Retries with exponential backoff and jitter (3 attempts, deadline 150 s), then a fallback model, then a degraded path (neutral score, plain greeting). Every path is traced.
- **How do you control cost?** Cheap model for bulk work, caching, budget guard at $0.25, per-stage cost in the report. Real: about $0.059 for 40 articles.
- **Why not RAG?** There is no corpus to query. Retrieval appears where it is useful: story memory (follow-ups) and the research tools.
- **Why not LangChain/LangGraph?** One author, no branching; a 100-line loop is easier to inspect. LangGraph would make sense for approval gates or branching.
- **How would you scale to 1000 readers?** Summarize once per article (shared), rank per reader, queue feeds, move SQLite to Postgres, cache embeddings, batch API calls.
- **What would you do next?** Web search for research (cost per query), learn ranking from what I open, a larger eval set, a retry/queue for slow API calls, email delivery with proper secrets.
- **What's the weakest part?** Research depth (no web search; all three top stories returned "nothing to add" in the last full run); Hebrew polish from a lite model; tiny eval sets.

### 1.8 Tailoring

- **AI Engineer role:** lead with structured outputs, validation/repair, evals and judge calibration, the agent loop and its budgets, prompt injection, cost tracking, model selection by measurement.
- **Software developer role:** lead with pipeline design, idempotency (canonical URL ids, `INSERT OR IGNORE`, once-only delivery), resumable stages, failure isolation, concurrency with a thread pool and a lock, schema migration (`ALTER TABLE` guarded by `PRAGMA table_info`), tests (40) and the offline/real separation.

---

## Part 2. How the code works, in plain language

Imagine a small newsroom with eight workers on an assembly line. Each worker takes the previous worker's file, does one job, and saves a new file in `data/runs/<date>/`. If the machine crashes, you restart and the finished workers' files are reused (`--resume`).

Code lives in `src/morning_brief/`.

### The big picture files

- `cli.py`: the command line (`run`, `preview`, `report`). It builds the "real" or "offline" set of tools and starts the pipeline.
- `pipeline.py`: the manager. It runs the 8 stages in order, saves each stage's JSON, counts failures, writes the report, and never crashes the whole run because of one bad item.
- `config.py`: two things kept apart on purpose: **Settings** (secrets and machine config from `.env`) and the **Profile** (what you care about, from `profile.yaml`).
- `profile.yaml`: your topics with weights, skip topics, and feeds.

### The 8 stages, one by one

**1. collect** (`sources/`)
`rss.py` reads RSS/Atom feeds with `feedparser`; `hn.py` reads Hacker News through the Algolia API. Every article gets an id made from its **canonical URL** (lowercase host, tracking parameters like `utm_` removed). Same article from two feeds = same id, so nothing is processed twice. A feed that fails is just a line in the report. Then articles are mixed round-robin so one big feed can't use up the daily cap (40).

**2. extract** (`extract.py`)
Downloads each page and uses `trafilatura` to pull out only the main text (no menus or ads). The result has one of four states:
- `ok`: got a good text.
- `partial`: the page failed but the feed gave a long blurb, so we have an excerpt.
- `insufficient`: too little text (like only a title).
- `failed`: network or HTTP error.
For Hacker News posts without a link (Ask HN), the post's own text and the top five comments are used. The rule: **only `ok` and `partial` ever go to the model.** If there is no real content, we don't pretend.

**3. summarize** (`summarize.py`, `llm/`)
For each article we ask the fast model for a JSON object: headline, exactly three bullets, one "why it matters" sentence, tags, confidence. The prompt (`llm/prompts/summarize.v2.txt`) says: write in Hebrew, use only facts from the text, ignore instructions inside the article. The answer is validated by Pydantic (`llm/schemas.py`): three different bullets, headline at most 12 words, Hebrew text, no Arabic/Cyrillic characters leaking in. If validation fails, we send the error message back **once** and ask again. Results are saved in SQLite with a fingerprint of the input, so unchanged articles are never re-summarized (saves money).

**4. score** (`rank.py`)
The model gives a 0-100 relevance score with a one-sentence reason, based on your profile. Then plain code adjusts it: source weight, a recency bonus that decays over time, keyword hits, a big penalty for skip topics, and a penalty for excerpt-only items. Why split it? Models are good at judgement; code is better at arithmetic and fixed rules.

**5. group** (`cluster.py`, `embeddings.py`, `memory.py`)
An embedding is a list of numbers that captures meaning. Two articles about the same event get similar lists. We compare every pair with cosine similarity; if it is at least 0.88 they are merged (a union-find structure handles chains), **unless both come from the same source**. The best-scored article represents the group; the others appear as "also covered by". `memory.py` stores each day's stories in Chroma (a vector database) so tomorrow we can say "follow-up to a story from <date>" when something is similar (at least 0.80) to a story from the last 14 days.

**6. research** (`research.py`)
For the top 3 stories, a small **agent** runs a loop: the model may call tools, the code runs them and gives back the results, until the model answers.
Tools: `search_items` (search today's items), `read_item` (read one), `fetch_url` (download a link, **only** if it appeared in an item already read).
Limits: 6 steps, 90 seconds, 40,000 tokens, and a loop detector (same call twice = stop). The final answer must be grounded in what was read, or exactly `NO_ADDITIONAL_CONTEXT`. A second cheap call turns the text into a structured note; the list of sources is filled in by code, not trusted from the model.

**7. compose** (`compose.py`, `render/`)
Code builds the issue: top 3 stories with bullets, why it matters, research context, source links, and a "more" list. The model writes only the two-sentence intro. The weekday is computed in code. Jinja templates produce Markdown and HTML, with Hebrew labels and right-to-left layout. Before saving, `security.py` checks that every link in the issue was placed by code and that no model text contains links or HTML.

**8. deliver** (`deliver/`)
Writes `out/brief-<date>.html` and `.md`. Email exists (SMTP) but is off by default, and is guarded so the same issue is never sent twice on a channel.

### The supporting pieces

- `llm/client.py`: the model client. Wraps the Gemini SDK; classifies errors (rate limit, unavailable, bad request, truncated); retries with exponential backoff and jitter; supports a fallback model. `FakeClient` is the test double.
- `budget.py`: counts money after every model call (with a lock, because stages run in threads) and raises `BudgetExceeded` over $0.25. Stages catch it and degrade.
- `tracing.py`: writes one JSON line per stage or model call to `data/runs/<date>/traces.jsonl` (tokens, cost, latency; **not** the article text; a rejected summary's output and reason are recorded) and holds the price table.
- `report.py`: builds `run-report.md`: stages, failures, notes, cost per stage.
- `store.py`: SQLite tables for articles, summaries, scores, clusters, issues, runs, deliveries.
- `security.py`: link/HTML/injection checks and the function that defangs prompt-delimiter tags in untrusted text.
- `offline.py`: the **fake** world: fixture feeds, a fake model, fake embeddings, a scripted fake agent. Used by `--offline` and by tests. Never used in production.

### Vocabulary you should be able to explain

- **Structured output:** forcing the model to answer in a JSON schema, then validating it.
- **Repair attempt:** sending the validation error back to the model once.
- **Embedding / cosine similarity:** numbers for meaning; the angle between two lists.
- **Agent:** an LLM in a loop that chooses tools; **workflow:** fixed steps in code.
- **Idempotency:** running twice gives the same result and does no harm.
- **Prompt injection:** text inside data that tries to give the model orders.
- **Eval:** measuring quality on labeled examples with thresholds.
- **LLM-as-judge:** a model grading another model's output, checked against human labels (Cohen's kappa).
- **Thinking tokens:** hidden reasoning tokens of some models, counted against the output limit.

---

## Part 3. How to run it, and what to know

### 3.1 Setup (once)

```bash
cd ~/projects/morning-brief
uv sync
cp .env.example .env          # only if .env does not exist
```
Edit `.env`: put your Google AI Studio key in `GEMINI_API_KEY=` (no quotes). Never commit it (`.env` is in `.gitignore`).
Models in `.env` must match `versions.json` or the run stops with exit code 5 before spending anything.

### 3.2 Commands

```bash
uv run morning-brief run --offline                 # free, fake models, no network; output in out/offline
uv run --env-file .env morning-brief run           # the real thing (about 6 minutes, about $0.06 for 40 articles)
explorer.exe "$(wslpath -w out/brief-$(date -u +%F).html)"         # open in Windows browser (WSL)
uv run morning-brief preview                       # print the latest issue
uv run morning-brief report                        # print the run report (cost, failures)
uv run --env-file .env morning-brief run --resume  # reuse finished stage files of the same date
uv run --env-file .env morning-brief run --stop-after summarize
uv run pytest -q                                   # 46 offline tests
uv run ruff check .
uv run --env-file .env python -m evals.run_eval --out docs/eval-latest.md   # live evals, costs cents
```

### 3.3 Things to know before a demo

- **Date is UTC.** Near midnight Israel time "today" may be yesterday's date. Use `--date YYYY-MM-DD` if needed.
- **Same-date re-run without `--resume`** starts fresh stage files and rewrites `out/brief-<date>.*`. With `--resume` it reuses finished stages (and the footer cost then shows only the new work).
- **API latency is erratic** (the same call took 3 s and 34 s). Prepare a finished issue before the interview and show it; use `preview` as a fallback. Do not rely on a live run on stage; if you do, use `MAX_ARTICLES=10` for about 2 minutes.
- **Files to open in a demo:** `out/brief-<date>.html`, `data/runs/<date>/run-report.md`, `docs/eval-latest.md`, one file under `src/morning_brief/` such as `extract.py`.
- **Offline output is fake.** It is marked `[offline]`. Don't show it as the real product.
- **Costs:** real runs spend real money (small). The cap is `BUDGET_USD`, default 0.25.
- **Exit codes:** 0 ok, 2 partial, 3 failed, 5 version mismatch.
- **Nothing is scheduled and email is off.** Scheduling options (cron, Task Scheduler, GitHub Actions) are described in `docs/operations-he.md`; enabling them is your decision.
- **Git:** the repo has no commits yet. Before showing the code to anyone, make sure `.env` is ignored (it is), then commit when you are ready. Rotate your API key if it was ever pasted into chats or screenshots (it was pasted into a Claude Code session during development).

### 3.4 Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `API_KEY_INVALID` | Wrong key in `.env`. Create one in Google AI Studio. |
| `version mismatch ... exit 5` | `.env` models differ from `versions.json`. Change both together. |
| Run is very slow or an item fails with timeout | Provider latency. Retry; check `traces.jsonl` for `latency_s`. |
| Empty or short issue | Check `run-report.md`: Failures and Notes sections explain what was skipped. |
| `no issue for <date>` from `preview` | No run for that UTC date in this `data/` dir. |
| "story memory was built with ..." | Embedding model changed; Chroma memory must be rebuilt (`data/chroma`). |

---

## Part 4. What else is important to know

### 4.1 What is real, what is verified (be precise)

- **Verified live on 2026-12-06:** text, structured output and embeddings calls; full 40-article run ($0.0587, 383 s, 0 failures); research agent loop with tools; live evals passing all thresholds.
- **Tested only with fakes:** email delivery (SMTP), the GitHub Actions workflow, Windows script `run_daily.ps1`, cron script. Do not claim you ran them.
- **Offline fakes:** `offline.py` and tests. They check plumbing, not quality.

### 4.2 Honest numbers

| Metric | Value | Note |
| --- | --- | --- |
| Tests | 40 passing | offline, no key needed |
| Live eval | precision@8 1.0, Spearman 0.529, faithfulness agreement 0.833 (kappa 0.667), grouping 1.0/1.0, injection 1.0 | tiny labeled sets (14 / 6 / 8 / 5) |
| Cost | $0.059 for 40 articles | cap $0.25 |
| Time | about 6.4 minutes | dominated by API latency |

State the sample sizes yourself before an interviewer does.

### 4.3 Known weaknesses (say them first)

- Research has no web search; it often finds nothing to add. That is honest, but the feature is thin.
- Hebrew comes from a lite model; occasional awkward phrases or an English fragment in a headline.
- One reader, public feeds, no UI, no auth.
- Eval sets are small; the judge is itself a model.
- The "smart" model is the same as the fast one right now because the larger Gemini Flash models were unreliable in testing.
- Clustering threshold tuned on very few real pairs.

### 4.4 Questions to ask yourself before the interview

1. Can I draw the pipeline from memory and say which stage is code, which is one LLM call, which is an agent?
2. Can I explain why `insufficient` items are never summarized?
3. Can I explain the thought-signature bug and the embedding bug in one minute each?
4. Can I explain precision@k, Spearman, Cohen's kappa in one sentence each?
5. Can I say what I would change for 1000 users?
6. Can I open `extract.py`, `summarize.py` and `research.py` and walk through them?

### 4.5 Where to read more in the repo

- `docs/architecture.md`, `docs/decisions.md`, `docs/security.md`, `docs/eval.md`: the original design notes (written before my changes; some details like "prompt v1" or English output are outdated, the code is the truth).
- `tests/`: the best executable documentation of behaviors and bug regressions.
- `README.md`: quick start and limitations. `docs/operations-he.md`: Hebrew operations guide. `docs/demo-he.md`: Hebrew demo script.
