# ClipFlow BUILD_STATUS

Last updated: 2026-12-12. Resume from the first unchecked item.

## Phases (code written; verification level in brackets)
- [x] 1. Inspect, architecture, folder tree, external requirements [docs]
- [x] 2. Skeleton, DB models, Alembic, health checks, security (CSRF, sessions, scrypt passwords, Fernet tokens, log redaction) [unit-tested; migration NOT yet run against Postgres]
- [x] 3. Frontend shell with exactly three nav items + Settings in header [source written; NOT type-checked: npm install blocked here]
- [x] 4. Google OAuth + YouTube search (scopes minimal, token refresh, revocation handling) [unit-tested with fake HTTP; not tested against Google]
- [x] 5. Niche database, explainable scoring, trend snapshots, charts [scoring unit-tested; charts untested in browser]
- [x] 6. Rights checker (TRUE/FALSE/REVIEW), audit table, candidate replacement [unit-tested]
- [x] 7. Provider adapters (Klap, Vizard enabled; OpusClip disabled, unverified) + clipping jobs [adapters unit-tested with fake responses; not tested against live APIs]
- [x] 8. Publish list, preview player, metadata editor [source written; not browser-tested]
- [x] 9. Resumable YouTube upload, manual publish, idempotent jobs [protocol unit-tested; a live test upload is still required]
- [x] 10. Auto Publish: OFF by default, consent + gates, pause/resume, immediate OFF [gate logic unit-tested]
- [x] 11. Snapshots and 07:00/17:00 IST scheduler (UTC storage, restart-safe) [schedule math unit-tested]
- [x] 12. PWA manifest, service worker registration, offline page, Dockerfile, compose, .env.example, README [not built or run here]

## Verified in this environment
- `compileall` on all backend code: OK
- `pytest`: 75 passed, 1 skipped (DB/API smoke test needs `sqlalchemy` and `fastapi` installed)

## NOT verified (needs you)
1. `pip install -e ".[dev]"` then `pytest` on your machine: include the skipped smoke test.
2. `alembic upgrade head` against a real Postgres. Migration 0001 uses create_all; add explicit migrations afterwards.
3. `npm ci && npm run build` for the frontend. Package versions are pinned but were not installed here.
4. Google Cloud: enable YouTube Data API v3, create OAuth client, register the redirect URI. Run one test upload to check the private-lock issue.
5. Provider keys: Klap (easiest), Vizard (paid plan). OpusClip stays disabled until its project-id and status fields are verified.
6. Service worker file: `vite-plugin-pwa` generates `sw.js`. Confirm it appears in `dist/` after build.
7. The worker's publish step re-downloads the clip into `DATA_DIR`. Confirm enough disk space on the host.

## Known limits and decisions
- Rights policy: Standard licence → FALSE; Creative Commons → REVIEW until user confirms; missing → REVIEW.
- Single owner account by default (`OWNER_EMAIL` / `OWNER_PASSWORD`).
- Daily search budget defaults to 80 (YouTube documents 100/day for `search.list`).
- Rate limiter is in memory: use one web replica, or move it to Redis/DB.
- Upload resume after a worker restart works only if the local file still exists; otherwise the job asks you to check the channel first, to avoid duplicates.
- Blocked and failed publish jobs can be retried manually once rights evidence is recorded.
- `/api/oauth/youtube/callback` handles one channel per authorisation; the two-channel cap is enforced.

## Open decisions for the owner
1. Confirm the rights policy above.
2. Hosting target (a platform that runs an always-on worker and Postgres).
3. Whether to enable OpusClip after verifying its API details.
