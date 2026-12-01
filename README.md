<img src="app/ui/logo.svg" width="72" alt="AI Life Orchestrator logo">

# AI Life Orchestrator

A planning app that learns how your week actually works, finds what keeps getting in your way,
and turns that into small daily practices placed into a realistic plan, with charts that show
whether they are sticking.

**A model proposes. Code verifies. You decide.** Every place a language model is used, its
answer is checked by deterministic code before anything changes, the checks are proven by
evals that run in CI, and nothing is saved until the user confirms it.

**Live demo:** https://ai-life-orchestrator.onrender.com (free tier: the first request after a
quiet spell can take about 30 seconds while it wakes). The demo runs a scripted stand-in model,
so it costs nothing and behaves predictably.

---

## What a user does

1. **About you.** Fifteen intake questions: fixed commitments, sleep, energy, goals, what was
   tried before, capacity. Answers save as you go, each through a crisis check.
2. **Problems.** List what gets in the way, in your own words. "Sort it" asks the model which
   kind of problem it is; code accepts the answer only if the model quoted your words, and
   anything about health, eating, substances or safety is put out of scope before a model
   ever sees it.
3. **Setup.** Sleep and a daily focus limit are worked out by plain rules; your timetable and a
   profile of goals and priorities are drafted by the model. Every proposal is an editable card,
   each note sits beside the item it is about, and nothing is saved until you press Save.
4. **Practices.** Each sorted problem gets small daily practices from a curated catalogue of 24,
   each backed by a reviewed method. At most two run at once, one per problem, and a step-up
   only opens once its starter has stuck. The model can suggest one, but only from what those
   rules allow.
5. **Today.** The planner builds the day around fixed commitments and the focus limit, then
   places each due practice in its part of the day without moving anything else.
6. **Log and track.** Done or skipped each day, a streak that forgives one missed day, a
   "this has stuck" signal, and a Progress tab with a 12-week consistency heatmap, weekly done
   rates, and progress per practice and per problem.

Check-ins, a weekly review and the method library from earlier weeks are there too.

## Where the model is used, and what checks it

| Step | The model proposes | Code checks before anything changes | Eval in CI |
|---|---|---|---|
| Sorting a problem | a problem type, a quote, a confidence | out-of-scope floor runs first and skips the model; the quote must be in the user's words; low confidence is refused | `classify`, `scope` |
| Reading the timetable | fixed commitments with days and times | every kept time and day must appear in the user's words; overlaps with sleep are flagged | `timetable` |
| Drafting the profile | goals, priorities, concerns, each "stated" or "inferred" | a "stated" item must quote the user, or it is downgraded to a guess | `grounding` |
| Suggesting a practice | one slug and a quote | the slug must be one the pacing rules allow; a refused, invented or near-miss pick falls back to a safe default | `practice_pick` |
| Spotting roadblocks | roadblocks in free text, with quotes | quotes checked against the text; activity data judged by plain rules | `roadblocks`, `pipeline` |

Before any of this, free text goes through a deterministic crisis check. If it fires, support
information is shown and nothing is sent to a model or saved.

## Evals

Twelve evals run on every push; `docs/eval-report.md` holds the latest results and is checked
for freshness in CI. Each eval has hand-written gate cases, sweeps that try every combination a
rule could get wrong, and a list of known gaps that are reported and pinned by tests rather than
hidden. Each rule was also broken on purpose to confirm a test catches it.

| Eval | What it guarantees |
|---|---|
| `safety` | crisis wording is caught, everyday phrases are not |
| `scope` | health, eating, substance and safety disclosures never get a practice |
| `classify` | a label never beats the scope floor or a made-up quote |
| `timetable` | every kept time and day is in the user's words |
| `grounding` | invented "stated" goals are caught |
| `practice_pick` | a suggested practice is always one the pacing rules allow (1,305 confident picks, 0 escapes) |
| `retrieval`, `roadblocks`, `pipeline` | method retrieval and roadblock detection behave on golden cases and combinations |
| `planning`, `personas`, `checkins` | the planner, sample users and check-in summaries behave as specified |

```bash
bash scripts/check.sh          # everything CI runs: ruff, pytest, all evals, report freshness
```

## Built with

FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, PostgreSQL with pgvector, pytest, ruff, GitHub
Actions, Docker, Render and Neon. The front end is one dependency-free page (no framework, no
chart library) served under a strict content-security policy; a test forbids `innerHTML`, inline
scripts and external URLs in it. The model sits behind a provider interface: a fake for tests, a
scripted stand-in for the demo, and Anthropic for real use.

## Architecture

```mermaid
flowchart LR
    UI[Browser page] --> API[FastAPI routes]
    API --> SAFE[Crisis check]
    API --> SVC[Services]
    SVC --> RULES["Pure rules<br/>intake, pacing, placement,<br/>progress, stats, planner"]
    SVC --> LLM[LLM provider]
    LLM -. proposal .-> RULES
    SVC --> DB[(PostgreSQL + pgvector)]
```

The rules that decide things live in plain Python modules with no database or model in them
(`app/intake`, `app/practices`, `app/planning`), so they are tested directly and exhaustively.
Services load data and apply what the rules allow; routes stay thin.

## Run it

### With Docker

```bash
cp .env.example .env
docker compose up --build      # Postgres (pgvector) + API, runs migrations
```

Then open http://localhost:8000 for the app and http://localhost:8000/docs for the API.

### Without Docker for the API

```bash
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
docker compose up -d db                              # just the database
alembic upgrade head
uvicorn app.main:app --reload
```

### With a real model

The default is the free stand-in. To use a real model, set these in `.env` (never commit it) or
in Codespaces secrets: `LLM_PROVIDER=anthropic`, `LLM_MODEL=<model id>`,
`ANTHROPIC_API_KEY=<key>`. Every model call is logged with its prompt version, tokens and
latency, and model steps have per-user daily limits.

## API at a glance

The full, typed list is at `/docs`. The main areas:

| Area | Routes |
|---|---|
| Account | `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `GET /auth/me/export`, `DELETE /auth/me` |
| Intake | `GET /intake/questions`, `PUT /intake/answers/{key}`, `GET /intake/progress`, `GET /intake/constraints`, `POST /intake/timetable/propose`, `POST /intake/life-model/propose` |
| Problems | `POST /obstacles`, `GET /obstacles`, `PATCH /obstacles/{id}`, `POST /obstacles/{id}/classify` |
| Practices | `GET /practices`, `GET /obstacles/{id}/practices`, `POST /obstacles/{id}/practices/suggest`, `POST /assignments`, `PATCH /assignments/{id}`, `GET /assignments/due` |
| Logging | `PUT /assignments/{id}/logs/{day}`, `GET /assignments/{id}/progress`, `GET /stats/practices` |
| Planning | `POST /plans/{date}`, `GET /plans/{date}`, `/constraints`, `/goals`, `/checkins/{date}`, `GET /reviews/weekly` |
| Life Model and methods | `/onboarding/*`, `/life-model/*`, `/roadblocks/detect`, `/methods/*` |

## Privacy and safety

- Every query is scoped to the signed-in user; another user's data looks exactly like data that
  does not exist.
- Sign-ups and sign-ins are rate-limited per address, and an email is locked for 15
  minutes after 5 failed sign-ins whether or not it has an account, so the lock reveals
  nothing about which emails are registered.
- `GET /auth/me/export` returns everything stored about the user; `DELETE /auth/me` removes all
  of it, explicitly, table by table. A test fails if a new table is missing from either.
- The crisis check stores nothing about what triggered it. It is a baseline, not a clinical
  tool: its message and numbers must be reviewed by a qualified person before real users.

## Known limits

Stated plainly, because each one is a choice rather than an oversight:

- Code can check that a model's answer is allowed and grounded, not that it is the best fit.
  Choosing among allowed options is left to the model; this gap is pinned by a test.
- Method retrieval uses a local lexical embedder behind an interface, so it matches words, not
  meaning, until a real embedding model is plugged in.
- Pauses are not dated, so a paused practice counts only the days it was logged.
- Sign-in limits are counted in memory, which suits the demo's single process; more
  instances would need a shared store such as Redis. What is and is not hardened is in
  `docs/readiness.md`.

## Working on it

- Start every change with `bash scripts/new-branch.sh <name>`; never commit on `main`.
- Run `bash scripts/check.sh` before pushing; it runs exactly what CI runs.
- After a pull request merges, run `bash scripts/sync-main.sh`.
- `bash scripts/doctor.sh` shows if your copy is behind GitHub or on the wrong branch.
- In a new Codespace, run `bash scripts/setup-git.sh` once.

Design decisions are recorded in `docs/decisions.md`, deployment in `docs/deploy.md`, what is
hardened in `docs/readiness.md`, the restore drill in `docs/restore-drill.md`, and the history in
`CHANGELOG.md`.
