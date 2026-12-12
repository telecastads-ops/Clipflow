# ClipFlow

Mobile-first web app to discover YouTube videos by niche, check reuse rights, submit eligible
videos to a clipping provider, review the clips, and publish them to your own YouTube channel,
with performance snapshots at 07:00 and 17:00 Asia/Kolkata.

**Status:** see `BUILD_STATUS.md` for what is complete and what needs credentials. Nothing is
connected to a live service until you add the keys in `.env`.

## Architecture
- `backend/` FastAPI web API, PostgreSQL via SQLAlchemy + Alembic, and a separate DB-backed worker
  (`python -m app.worker`) for clipping, uploads and the scheduled sync.
- `frontend/` React + TypeScript + Vite, Tailwind, TanStack Query, Chart.js, installable PWA.
- `docs/ARCHITECTURE.md` and `docs/EXTERNAL_SERVICES.md` hold the design and verified API limits.

## Run locally with Docker
```bash
cp .env.example .env          # then edit: all CHANGE_ME values, real keys
docker compose up --build     # db, migrate, web on :8000, worker
```
Frontend (dev): `cd frontend && npm ci && npm run dev` (proxies `/api` to `localhost:8000`).

Production frontend: `npm run build` produces `frontend/dist`, which can be hosted on any static
host (including GitHub Pages). GitHub Pages cannot run the API, worker or database.

## Before you can use each feature
| Feature | You need |
|---|---|
| Discovery | `YOUTUBE_API_KEY` (YouTube Data API v3 enabled in Google Cloud) |
| Connect a channel | `GOOGLE_CLIENT_ID/SECRET`, redirect URI registered in Google Cloud, consent screen set up |
| Automatic clipping | A provider key (`KLAP_API_KEY` is the quickest) and its plan. OpusClip stays disabled until its API is verified |
| Publishing | A connected channel and the clip passing the rights gate |
| Auto Publish | All of the above, plus explicit consent in Settings |

## Rights rules (enforced in code)
- TRUE is the only status that allows automatic clipping or publishing. FALSE and REVIEW are rejected.
- Standard YouTube licence without recorded permission → FALSE.
- Creative Commons → REVIEW until you record confirmation of its conditions.
- Missing licence metadata → REVIEW. Attribution never replaces permission.
- Evidence must have a source. Every evaluation is written to the audit table.

## Testing
```bash
cd backend
pip install -e ".[dev]"
pytest -q
```
The unit tests cover scoring, the rights gate, job state machines, the schedule, providers and the
YouTube upload protocol, using fake HTTP sessions (no network). Database/API smoke tests need
the full install and are skipped otherwise.

## Deployment checklist
1. Host the backend, worker and Postgres on a platform that supports always-on processes.
2. Set `APP_ENV=production`, `COOKIE_SECURE=true`, a real `SECRET_KEY` and `TOKEN_ENCRYPTION_KEY`. The app refuses to start otherwise.
3. Run `alembic upgrade head` once per release.
4. Serve the frontend over HTTPS on the origin in `FRONTEND_ORIGIN`.
5. Confirm the Google redirect URI matches `GOOGLE_REDIRECT_URI` exactly.

## Known limits
- Search is limited by YouTube's documented daily quota (about 100 search calls per day). ClipFlow stops at `daily_search_budget`.
- OpusClip: not auto-clipping until its response schema is verified.
- Uploads from unverified API projects may be locked private (see `docs/EXTERNAL_SERVICES.md`). Test with one upload first.
- Rate limiting is per process. Use Redis or the database if you run several web replicas.
