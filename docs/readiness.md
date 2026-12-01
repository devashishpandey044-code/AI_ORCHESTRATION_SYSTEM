# Readiness

What this demo has been hardened against, how each item is checked, and what is deliberately left
out. It is built to show production habits, not to serve real users yet; the last section says
what that would take.

## Hardened, with evidence

| Area | What is in place | Checked by |
|---|---|---|
| Model output | Every model step is checked by deterministic code before anything changes, and nothing is saved until the user confirms | 12 evals in CI; `docs/eval-report.md` must be fresh |
| Safety | Free text passes a crisis check before any model or database; out-of-scope topics never get a practice | `safety` and `scope` evals |
| Isolation | Every query is scoped to the signed-in user; another user's data looks like data that does not exist | API tests for each route |
| Account data | Export returns everything stored; delete removes all of it | a guard test fails if a table is missing from either |
| Sign-in abuse | Rate limits per address on sign-up and sign-in; an email locks for 15 minutes after 5 failures, known or not | `test_ratelimit.py`, `test_auth_limits_api.py`; checked live (401 x5, then 429) |
| Model spend | Per-user daily limits on model steps; the demo runs a scripted model | usage tests |
| Dependencies | `pip-audit` on every push | CI |
| Deploys | CI builds the Docker image Render deploys, and builds, rolls back and rebuilds every migration on an empty Postgres, failing on model drift | CI `docker` job and migration step |
| Front end | One page under a strict content-security policy: no `innerHTML`, inline scripts or external URLs; every API call it makes must exist | `test_ui.py`, `test_ui_routes.py` |
| Backups | Neon point-in-time restore, practised to a branch and checked | `docs/restore-drill.md`, last run 2026-11-29 |
| Tracing | Every request gets an id, returned in `x-request-id` and written to every log line | request middleware |

## Deliberately not done, and why

- **Shared rate-limit store.** Counts live in memory, which is correct for one process. More
  instances would need Redis (decision 057).
- **Error monitoring (e.g. Sentry).** Logs with request ids cover a demo; a real service would
  add alerting on errors and latency.
- **Real model in the demo.** The hosted demo uses a scripted model so it costs nothing and
  behaves the same for every visitor. The Anthropic provider is wired and tested.
- **Clinical review.** The crisis check is a baseline. Its wording and numbers need review by a
  qualified person before real users.
- **Semantic retrieval.** Method retrieval uses a local lexical embedder behind an interface.

## Before real users

1. Clinical review of the crisis check and the out-of-scope rules.
2. Move rate limits to Redis and run at least two instances.
3. Error and latency alerting, plus uptime checks on `/health/ready`.
4. Paid database plan with a longer restore window, and a monthly restore drill.
5. Privacy policy, terms, and a data-retention period agreed and enforced.
6. Email verification and password reset.
