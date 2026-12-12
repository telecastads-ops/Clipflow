# ClipFlow — Architecture (Phase 1)

Status: design only. No application code exists yet. See `BUILD_STATUS.md`.

## Repository state at start
Empty workspace (`/home/claude`), not a git repo, only the spec file. Nothing to preserve.
Toolchain present: Python 3.13, Node 22, psql, docker. Package installs from this sandbox are blocked
(no network for pip/npm), so Phase 2 code can be written here but dependencies must be installed
and tests run on the user's machine or CI unless network access is enabled.

## Stack
| Layer | Choice | Why |
|---|---|---|
| API | Python 3.12+ / FastAPI | per spec |
| DB | PostgreSQL + SQLAlchemy 2 + Alembic | per spec; persistent job state |
| Jobs | DB-backed queue (rows with status, lock, attempts, next_run_at) run by a separate worker process | Redis not needed; survives restarts |
| Scheduler | APScheduler with SQLAlchemy job store, in the worker | persistent; cron 07:00 and 17:00 Asia/Kolkata |
| Frontend | React + TypeScript + Vite, Tailwind, TanStack Query, React Router, Chart.js | per spec |
| PWA | manifest + service worker (vite-plugin-pwa), offline fallback page only | per spec |
| Hosting | Static frontend anywhere (incl. GitHub Pages); API + worker + Postgres on a real host | Pages cannot run backend |

IST has no daylight saving, so 07:00/17:00 IST = 01:30/11:30 UTC. Store UTC, display Asia/Kolkata.

## Processes
1. `web` — FastAPI (REST, OAuth callback, webhooks from clip providers).
2. `worker` — claims jobs with `SELECT ... FOR UPDATE SKIP LOCKED`, runs clipping polls, uploads, snapshots. Lock expiry lets another worker recover jobs after a crash.
3. `db` — Postgres.

## Deterministic core (no opaque AI)
- `scoring/` — pure functions: relevance, views/hour (age-adjusted), recency, engagement, snapshot delta. Weights configurable in settings. Output is a comparative score, never a virality forecast.
- `rights/` — three-state checker TRUE / FALSE / REVIEW with an append-only `rights_checks` audit table (evidence, source, rule that fired, actor). Automatic clipping and Auto Publish accept TRUE only. REVIEW becomes TRUE only through an explicit, logged user action.
- `jobs/` — state machine: Selected → Checking Rights → Rejected | Ready → Submitted → Processing → Completed | Failed | Retry Scheduled. Bounded retries, exponential backoff, timeouts.
- An LLM may only draft title/description text. It never touches rights, scoring or publish gates.

## Provider adapter interface
`ClippingProvider`: `capabilities()`, `submit(video_url, options) -> provider_job_id`, `poll(job_id) -> status`, `fetch_clips(job_id) -> [ClipRef]`, `parse_webhook(request)`. Registry rows carry `integration_status` ∈ {Not connected, API connected, Website shortcut only}. A provider with no verified API ships as shortcut-only.

## Rights policy proposed for implementation (needs your confirmation)
- Standard YouTube license, no recorded permission → FALSE.
- Standard license + user-entered permission evidence → TRUE.
- Creative Commons flag from the API → REVIEW until the user confirms conditions (attribution, no third-party content in the video) → then TRUE, logged.
- License metadata missing → REVIEW.

## Data model (Phase 2 migrations)
users, user_settings, niches, niche_keywords, connected_channels, oauth_tokens (encrypted at rest), clipping_providers, discovered_videos, rights_checks, clipping_jobs, generated_clips, publishing_jobs (unique idempotency_key), published_videos, performance_snapshots, trend_snapshots, automation_logs, notification_settings, api_quota_usage. All timestamps UTC, FKs and indexes on lookup columns.

## API quota budgeting
Because search is scarce (see `EXTERNAL_SERVICES.md`), discovery must cache results, batch `videos.list` (up to 50 ids per call), and track daily usage in `api_quota_usage` with a visible counter and a hard stop.

## Folder tree
```
clipflow/
├── README.md
├── BUILD_STATUS.md
├── .env.example                # placeholders only
├── Dockerfile
├── docker-compose.yml          # web, worker, postgres
├── docs/
│   ├── ARCHITECTURE.md
│   └── EXTERNAL_SERVICES.md
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/versions/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py           # env-only settings, secrets never logged
│   │   ├── db.py
│   │   ├── models/             # SQLAlchemy models
│   │   ├── schemas/            # Pydantic
│   │   ├── api/                # routers: health, auth, niches, discovery, clips, publish, settings, analytics, webhooks
│   │   ├── services/
│   │   │   ├── youtube/        # search, videos, upload, analytics, quota
│   │   │   ├── scoring/
│   │   │   ├── rights/
│   │   │   ├── providers/      # base.py, opusclip.py, vizard.py, klap.py, registry.py
│   │   │   ├── metadata/
│   │   │   └── notifications/
│   │   ├── jobs/               # queue, locks, retry, handlers
│   │   ├── scheduler.py
│   │   └── security/           # auth, csrf, rate limit, token encryption, log redaction
│   └── tests/{unit,integration}/
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── public/{manifest.webmanifest,icons/,offline.html}
    └── src/
        ├── main.tsx, App.tsx, sw.ts
        ├── components/         # NavBar (fixed, 3 items), skeletons, charts, cards
        ├── pages/              # Dashboard, AiClipping, Publish, Settings
        ├── api/                # typed client + React Query hooks
        └── lib/
```
Navigation has exactly three primary items (Dashboard, AI Clipping, Publish). Settings is reached from a header icon, not a fourth nav item.
