# ClipFlow — External services, costs, credentials, verified limits

Checked 2026-12-06 against official pages via search/fetch. Fetched copies of some pages were
cached (dates noted). Anything marked UNVERIFIED must be confirmed before the phase that uses it.

## 1. YouTube Data API v3 (Google Cloud) — free
Credentials you create (never paste into chat):
- Google Cloud project with YouTube Data API v3 enabled
- API key (server-side, for public search/stats)
- OAuth 2.0 Web client ID + secret, with the redirect URI of your deployed backend
- OAuth consent screen configured

Verified (developers.google.com/youtube/data/determine_quota_cost, page dated 2026-12-03; guide on quota and compliance audits):
- Default project quota: 10,000 units/day, resets midnight Pacific Time.
- `search.list` and `videos.insert` now each have their own separate pool of 100 calls/day (1 unit per call). Other methods like `videos.list`, `channels.list`, `playlistItems.list` cost 1 unit from the 10,000 pool.
- `videos.insert` accepts files up to 256 GiB; scopes include `youtube.upload`.
- More quota requires passing a compliance audit via the YouTube API Services Audit and Quota Extension Form.
- Note: this differs from older documentation (search 100 units, upload 1,600 units). The summaries I read were machine-extracted, so confirm the numbers on the Quota page in your own Cloud Console before Phase 4.

Design consequence: only about 100 searches/day. ClipFlow will cache results, deduplicate keyword queries, show a live quota counter and stop at the limit.

CONFLICT, UNRESOLVED: Google's support page "Videos locked as private" says videos uploaded through an unverified API service can be locked private (not appealable; fix is an audit or re-uploading via a verified service). The quota/audit guide summary I fetched said uploads are not forced private. Treat the support page as the conservative reading: a test upload from a fresh project is required in Phase 9, and the audit may be needed for public publishing. Auto Publish must surface this state, not hide it.

UNVERIFIED (confirm in Phase 4): OAuth apps in "Testing" status may issue short-lived refresh tokens; `youtube.upload` is a sensitive scope requiring consent-screen verification for general use; `search.list` supports a `videoLicense` filter and video `status.license` returns `youtube` or `creativeCommon`; YouTube Analytics API needs the separate `yt-analytics.readonly` scope and channel owner consent.

## 2. Clipping providers
| Provider | Official API? | Access / cost | Verified facts | Planned status |
|---|---|---|---|---|
| OpusClip | Yes, gated | API on Pro (Beta), Max, Business plans; access must be granted; API key | `POST https://api.opus.pro/api/clip-projects` with `videoUrl` (public YouTube URLs listed as supported), Bearer auth, signed webhooks (`X-Opus-Signature`), 30 req/min, 15 API hours/month on Pro Beta/Max, 4 concurrent projects. A "Query Clips" endpoint exists but its path was not on the pages I read. Cached page from 2026-10-28. | Not connected until you hold an API key; adapter after path verification |
| Vizard AI | Yes, paid plans only | Paid plan; key in Workspace Settings → API | Base `https://elb-api.vizard.ai/hvizard-server-front/open-api/v1/`; header `VIZARDAI_API_KEY`; `POST /project/create` (`videoUrl`, `videoType` 2 = YouTube, `lang`, `preferLength`); `GET /project/query/{projectId}` (poll about every 30 s); webhook supported. Rate limits page not read. | Not connected until you hold a key |
| Klap | Yes, self-serve | Pay per use, no subscription; key at klap.app/rest-api; $5 free credit after adding a card | Base `https://api.klap.app/v2`, Bearer auth; `POST /tasks/video-to-shorts` (`source_video_url`, `max_clip_count` default 10); poll `GET /tasks/{task_id}`; list `GET /projects/{folder_id}`; export via `POST /projects/{folder_id}/{project_id}/exports`, result at `src_url`. Pricing: $0.44 per input video, $0.32 per short, $0.48 per export. Source is Klap's marketing page, not a reference doc. | Not connected until you hold a key |

Cost warning for Klap: default 10 shorts all generated and exported ≈ $8.44 for one source video. ClipFlow will default `max_clip_count` low and show an estimate before submitting.

Provider docs I read do not state whether clip generation from a YouTube link is cleared for videos you do not own. That is why the rights gate runs before any submission.

## 3. Hosting (you choose; none is free-forever guaranteed)
Needs: always-on web + worker process, managed Postgres, HTTPS, env-var secrets. Examples: Render, Railway, Fly.io, or a small VPS with docker-compose. GitHub Pages: frontend only.

## 4. Optional
Gmail API for notifications — separate OAuth consent, never required for YouTube.

## 5. What you must create before each phase
- Phase 4: Google Cloud project, API key, OAuth client (secrets into `.env` or host secret store).
- Phase 7: at least one provider API key (Klap is the quickest to obtain).
- Phase 9: a YouTube channel you own; test upload to settle the private-lock question.
- Phase 12: hosting account and domain/HTTPS.

## Sources
- https://developers.google.com/youtube/data/determine_quota_cost
- https://developers.google.com/youtube/data/guides/quota_and_compliance_audits
- https://developers.google.cn/youtube/v3/docs/videos/insert
- https://support.google.com/youtube/answer/7300965
- https://help.opus.pro/api-reference/overview and /endpoints/create-project
- https://docs.vizard.ai/docs/quickstart
- https://klap.app/api
