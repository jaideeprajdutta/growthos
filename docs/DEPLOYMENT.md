# GrowthOS free-tier deployment guide

This guide publishes GrowthOS publicly for **₹0/month** using only free tiers:

| Layer | Service | Free-tier facts relevant to this app |
| --- | --- | --- |
| Frontend | [Vercel Hobby](https://vercel.com/docs/plans/hobby) | $0/month; 100 GB Fast Data Transfer, 1M CDN requests/month, 300s function duration, 100 deployments/day. Hobby projects use `*.vercel.app` URLs; no custom domain is needed. |
| Database | [Supabase Free](https://supabase.com/docs/guides/platform/free-plan) | $0/month; two free projects across owned organisations, 500 MB database size per project, 5 GB egress, 50k MAU. Free projects can be paused after inactivity. |
| Backend | [Render Free web service](https://render.com/docs/free) | $0/month; 0.1 CPU / 512 MB, 750 free instance-hours/month per workspace. Spins down after 15 minutes idle and takes about one minute to wake. Filesystem is ephemeral. |

No paid plan, card verification, custom domain, AI credit, or marketplace add-on is required. If usage stays inside the published free allowances, the monthly cost is ₹0. Render suspends free services rather than charging when included bandwidth is exhausted without a payment method, so the app can go offline but no charge is created.

## Architecture

```
Browser
  │  HTTPS
  ▼
Next.js frontend (Vercel Hobby)
  │  requests to NEXT_PUBLIC_API_BASE_URL
  ▼
FastAPI backend (Render Free)
  │  SQLAlchemy over psycopg
  ▼
Supabase Free PostgreSQL (session pooler)
```

The browser only receives the public backend URL and a signed-in user's bearer token. Database credentials and optional AI keys stay in the backend environment. The frontend never reads `DATABASE_URL`.

## Live deployment record

These identifiers are public metadata; no credentials are recorded here.

| Layer | Live value |
| --- | --- |
| Frontend | Vercel Hobby project `jaideeprajduttas-projects/growthos`, production URL <https://growthos-woad.vercel.app> |
| Frontend deployment | `dpl_96HTb1RaSPkY1nsvFmir6mwEP5wR` (`Ready`, production alias, built from local `bfa99f3` via the Vercel CLI) |
| Backend | Render Blueprint `growthos-backend`, service `growthos-api` (`srv-dc6iro5g1s2s73cnk5q0`), URL <https://growthos-api-l2v8.onrender.com> |
| Backend environment deploy | Deployed from commit `ba931603683de603336e7efbe13919337f31c3d1` (auto-deployed from `master`); live health check green |
| Platform administrators | UUID-based `platform_admins` database grants. Bootstrap once with `python scripts/platform_admin.py bootstrap --user-id <UUID>` from a machine with the production `DATABASE_URL`. No email is committed or used. |
| Database | Supabase project `growthos`, ref `uwpdxeirbccffervydhp`, region `us-west-2`, observed pooler port `5432` |

> **Frontend deploys are manual.** The Vercel project is not connected to Git, so pushing to `master` does not deploy the frontend. Deploy from `frontend/` with `npx vercel deploy --prod` after the local checks pass. The backend (Render) does auto-deploy from `master`.

## What is production-ready in this build

- **Authentication:** email/password registration, login, logout, `/auth/me`; PBKDF2-HMAC-SHA256 password hashes; random bearer tokens stored only as SHA-256 digests; seven-day sessions by default.
- **Tenant isolation:** registration creates a private workspace. Every product query is filtered through the authenticated user's `workspace_id`. A user cannot read or mutate another account's company records.
- **Production hardening:** HTTPS-only explicit CORS origins, API docs disabled by default, security headers, HSTS in production, no `create_all()` on production startup, Alembic is the schema source of truth, readiness probe, generic 500 responses with server-side exception logging.
- **Research recovery:** interrupted research runs are marked failed at startup so the UI can offer a retry instead of polling forever.
- **Input and outbound safety:** Pydantic validation, website URL validation, and SSRF protection on research fetches remain in place.
- **AI is optional:** with no `AI_PROVIDER`/API key, AI endpoints return a clear 503. All manual research, diagnosis, opportunity, experiment, execution, measurement, and analytics features continue to work.

## 1. Create the free PostgreSQL database (Supabase)

1. Sign in to [Supabase](https://supabase.com) and create an organisation on the Free plan if needed.
2. Create a **new project** on the Free plan. Do not add billing details.
3. Choose a region close to the Render backend region (`oregon` is the Render default in `render.yaml`).
4. Set a strong database password and store it temporarily in a password manager. It is written only to the Render `DATABASE_URL` secret.
5. In **Project Settings → Database → Connection string**, select the **Session pooler** connection string and copy it. Supabase endpoints vary by project; this deployment observed port `5432` (older guides often show `6543`). Use the exact host and port shown by your dashboard rather than guessing. Convert the scheme to `postgresql+psycopg://` if Supabase returns `postgresql://`.

Example (never commit the real value):

```
postgresql+psycopg://postgres.<project-ref>:<password>@<region>.pooler.supabase.com:<pooler-port>/postgres?sslmode=require
```

The engine uses a small pool (`pool_size=5`, `max_overflow=5`) so the free-plan connection ceiling is respected.

> Supabase free projects may be paused after inactivity. Restore the project from the dashboard before testing; the data remains in PostgreSQL.

## 2. Deploy the FastAPI backend (Render)

### Option A — Blueprint

`render.yaml` at the repository root defines the free web service. In Render, choose **New → Blueprint**, connect the GitHub repository `jaideeprajdutta/growthos`, select the `master` branch, and apply. Render prompts for the two secret environment variables because they use `sync: false`:

- `DATABASE_URL` — the pooled Supabase URL from step 1.
- `CORS_ORIGINS` — temporarily `http://localhost:3000` is fine for the first deploy; update it to the Vercel URL after step 3.

The blueprint runs `alembic upgrade head` on every deploy before starting Uvicorn.

### Option B — dashboard

Create **New → Web Service** with these settings:

| Setting | Value |
| --- | --- |
| Repository | `jaideeprajdutta/growthos` |
| Branch | `master` |
| Root directory | `backend` |
| Runtime | Python |
| Plan | Free |
| Build command | `pip install -r requirements.txt` |
| Start command | `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/api/v1/health` |
| Auto deploy | Yes (commit) |

Set the environment variables:

| Variable | Required | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Yes | Pooled Supabase Postgres URL with `sslmode=require`. |
| `CORS_ORIGINS` | Yes in production | Exact frontend origin(s), comma-separated, `https://` only. No `*`. |
| `ENVIRONMENT` | Yes | `production`. Enables HTTPS CORS checks, hides `/docs`, skips `create_all()`. |
| `LOG_LEVEL` | No | `INFO` (default). |
| `SESSION_TTL_HOURS` | No | `168` (default, 7 days; allowed 1–720). |
| `ALLOW_REGISTRATION` | No | `true` (default). Set `false` to close signups. |
| `ENABLE_API_DOCS` | No | `false` (default in production). Set `true` only if API docs must be public. |
| `AI_PROVIDER`, `AI_API_KEY`, `AI_MODEL` | No | Leave unset. AI features return 503 without credentials. |
| `<PROVIDER>_API_KEY`, `<PROVIDER>_MODEL` | No | Optional multi-provider failover (Gemini, Groq, Cloudflare, SambaNova, NVIDIA NIM, Cohere, OpenAI, Anthropic). See [AI_PROVIDERS.md](AI_PROVIDERS.md) for priority, limits and setup links. |

### Usage limits

Rolling 24-hour limits are database-backed (`backend/app/services/limits.py`);
the defaults are `RESEARCH_RUNS_PER_WORKSPACE_PER_DAY=10`,
`RESEARCH_RUNS_PER_USER_PER_DAY=5` and
`AI_REQUESTS_PER_WORKSPACE_PER_DAY=100`.

During Stage 1 development the workspace research cap is temporarily disabled
in code (`ENFORCE_WORKSPACE_RESEARCH_DAILY_CAP = False`); the per-user cap,
concurrency ceiling and AI-request meter remain enforced. Set it back to `True`
before public release.

Active platform administrators are exempt from the rolling workspace/user
research run caps only (their runs are recorded under the audit-only
`research_run_admin` operation). The concurrency ceiling, advisory locks,
duplicate-run prevention and AI-request meter still apply to admins.

Wait for the deploy to finish, then verify:

```bash
curl https://<backend>.onrender.com/api/v1/health
curl https://<backend>.onrender.com/api/v1/health/ready
```

The first returns `{"status":"ok"}`. The second returns `{"status":"ready"}` only if the database connection and migrated schema are usable. API docs (`/docs`, `/openapi.json`) should return 404.

## 3. Deploy the Next.js frontend (Vercel Hobby)

The Vercel CLI is already authenticated as `jaideeprajdutta`. From the repository root:

```bash
cd frontend
vercel link
vercel env add NEXT_PUBLIC_API_BASE_URL production
# paste: https://<backend>.onrender.com
vercel --prod
```

`vercel link` creates `frontend/.vercel/`, which is ignored by `frontend/.gitignore`. Keep Vercel CLI up to date: version `46.0.2` failed with `This endpoint requires version 47.2.2 or later`; this deployment used `vercel@68.0.0`. Upgrade with `npm install -g vercel@latest` if an older CLI is installed.

Alternatively, import the repository in the Vercel dashboard with framework preset **Next.js**, root directory `frontend`, and add the same environment variable. Vercel detects `next build`; no custom build command is required.

This project is currently deployed manually rather than through a Git integration. After pushing to `master`, run `npx vercel@latest --prod --yes` from `frontend/` to publish. `vercel git connect` can enable automatic deployments if that is preferred.

The production build includes `/login` and `/register`. The frontend calls `${NEXT_PUBLIC_API_BASE_URL}/api/v1/...`, so the value must be the Render origin only — no trailing `/api/v1`.

After Vercel gives the production URL (for example `https://growthos-<hash>.vercel.app`), set the backend `CORS_ORIGINS` to that exact URL and redeploy Render. CORS must match the browser origin exactly, including `https://`.

## 4. First-run verification in the live app

Use a real browser, not only `curl`:

1. Open the Vercel URL. An unauthenticated visit to `/` redirects to `/login`.
2. Choose **Create an account**, register with a unique email and a password of at least eight characters. Overview and the signed-in display name should appear.
3. Open `/companies/onboarding` and create a company. Check that the shell selector lists it.
4. Open `/bi`, run website research if the public website is fetchable, and confirm pages/evidence persist after reload.
5. Open `/diagnosis`, `/opportunities`, `/experiments`, `/execution`, and `/analytics`. Record at least one opportunity and one experiment; reload and confirm persistence.
6. Register a second account in a separate browser profile and confirm the first account's company is not visible.
7. Sign out, sign back in, and confirm the same workspace returns.
8. Resize to a phone viewport and verify the menu, selectors, tables, and dialogs remain usable.
9. Stop the backend (or block its domain) and confirm the frontend shows a clear error instead of fabricated data.
10. Check browser DevTools: no secret is exposed, no request goes to localhost, and no 401/CORS errors occur during a signed-in session.

## 5. Data safety and migrations

- The development database `backend/growthos_dev.db` and its backup are untouched by deployment. Never point `DATABASE_URL` at them.
- E2E tests use only `backend/e2e.db` on ports 8301/3101. Never point E2E at production.
- Alembic history: `20261121_initial_schema` → `20261130_phase2_models` → `20261201_schema_alignment` → `20261122_phase3_growth_loop` → `20261123_authentication` → `20261202_phase5_product_feedback`.
- Migrations are forward-only and idempotent where an existing column/index may already exist. Production startup does **not** call `Base.metadata.create_all()`.
- Existing pre-auth local users have no password hash and cannot sign in. New registrations receive separate private workspaces.
- To roll back an application bug, redeploy the previous Git commit. Do not downgrade the database migration as part of a routine rollback.

## 6. Quotas, sleep, and known limitations

- **Render free backend sleeps** after 15 minutes without inbound traffic. The first request after idle takes about one minute; Vercel requests may time out during that wake-up. Retry once. All data lives in Supabase, so sleep loses no records.
- **Render free filesystem is ephemeral.** Local SQLite, uploads, or any file written by the process disappear on redeploy/restart. PostgreSQL is mandatory in production.
- **Render free services have 750 instance-hours/month** per workspace and limited included bandwidth. Without a payment method, exceeding bandwidth suspends free services instead of charging. Stay within free limits to keep the app online.
- **Supabase free projects can be paused after inactivity** and are limited to 500 MB per project. Restore from the dashboard if paused. The organisation for this project showed a previous-cycle quota warning; the current cycle showed `0 / 5 GB` database, `0 / 500 MB` storage, and `0 / 50,000` MAU. If an organisation remains over quota, Supabase may restrict free projects from a stated date, so monitor the dashboard.
- **Vercel Hobby is for non-commercial use** and has 100 GB transfer, 1M CDN requests, and 100 deployments/day. It does not include custom domains on the free tier.
- **Research jobs run inside the backend process.** They are not a durable queue. A redeploy or sudden process exit interrupts them; startup recovery marks interrupted runs failed so the UI can retry. Long jobs should later move to a dedicated worker.
- **Authentication rate limiting is process-local.** It deters casual brute force but is not shared across multiple backend instances. Keep one free instance.
- **No email verification, password reset, OAuth, or MFA** is included. This is a private pilot, not an enterprise identity system.
- **No AI credits are used.** AI-powered generation remains unavailable and returns 503. Deterministic research, diagnosis, scoring, and manual workflows work without AI.
- **Execution is manual.** No external action integration, outbound posting, or autonomous spend was added.

## 7. Secret handling

- Never commit `.env` files, connection strings, tokens, or API keys.
- `.env.example` files document names only and contain no real values.
- Supabase password and Render `DATABASE_URL`/`CORS_ORIGINS` are entered through provider dashboards.
- Session tokens are random and only their SHA-256 hashes are stored. Revocation on logout is immediate.
- Optional AI credentials, if ever added, belong only in the backend environment.

## 8. Verification evidence collected

### Local checks before deployment

- Backend: `.venv/Scripts/python.exe -m pytest tests/ -q` → `169 passed` (includes the deterministic AI evidence-grounding regression suite: `tests/test_ai_grounding.py` plus the previous intelligence, diagnostics and opportunity suites).
- Alembic: head is `20261204_fix_report_links`; a fresh SQLite migration to head succeeded, and the local development database was migrated with data preserved.
- Frontend: `npm run typecheck` passed; ESLint reported `0 errors` and 9 non-blocking React Compiler/Hook warnings; `npm run build` succeeded with 19 generated routes; `npm run e2e` passed `39` Playwright tests against isolated `backend/e2e.db` on ports 8301/3101.
- Redesign: the temporary capture run produced 45 before/after screenshots across 13 routes at 1440, 768 and 375 px, plus auth and admin views. The layout audit reported no document-level horizontal overflow, uncontained tables or clipped text.
- The mobile E2E check seeds a real experiment and asserts that `/analytics` and `/` have no document-level horizontal overflow at a 375 px viewport; the navigation dialog opens correctly.

### Live production checks

- Frontend production URL returned `200`; latest deployment `dpl_s1eqwB3RWf2tDa7XgfkWFK9ZicCn` reported `READY` and is aliased to <https://growthos-woad.vercel.app>.
- The redesign deploy was verified in production: the served CSS chunk contains the new `.font-display` utility and serif token stack, confirming the new frontend build is live.
- `GET /api/v1/health` → `{"status":"ok"}`; `GET /api/v1/health/ready` → `{"status":"ready"}` after deploy.
- Unauthenticated `GET /api/v1/companies` → `401`; unauthenticated `GET /api/v1/feedback` → `401`; unauthenticated `GET /api/v1/admin/analytics` and `GET /api/v1/admin/feedback` → `401`.
- `/docs` and `/openapi.json` → `404` in production.
- Signed-in product-owner verification: `/admin` rendered real recorded event totals (one registered user in the selected 30-day window; unstarted steps showed `0`) and an empty feedback queue. `GET /api/v1/admin/analytics?days=30` and `GET /api/v1/admin/feedback` returned `200`. Admin authorization is enforced server-side by active `platform_admins` UUID grants; the non-admin `403` path is covered by the committed E2E admin test.
- Network inspection during the signed-in admin session showed only the Vercel and Render origins, no localhost or `127.0.0.1` requests, no failed requests, no 4xx responses, no console errors, and no database/AI secret values in browser-visible data.
- The live admin view had no document-level horizontal overflow at the desktop viewport. Mobile overflow and navigation behavior are covered by the passing 375 px E2E suite.
- The backend now reports the deployed commit (`RENDER_GIT_COMMIT`) and the applied Alembic revision (`GET /api/v1/health`, `GET /api/v1/health/ready`) so deployment and migration state can be verified from the public API without dashboard access.
- No live feedback row was created during deployment verification, to keep production data clean; feedback submission, confirmation, workspace isolation, and admin status updates are covered by the passing E2E suite.
- Final report also records `git rev-parse HEAD`, `git rev-parse origin/master`, and `git status --porcelain` after all commits are pushed.
- Monthly cost calculation: Vercel $0 + Supabase $0 + Render $0 = ₹0, with no payment method added.

## Official references

- <https://vercel.com/docs/plans/hobby>
- <https://supabase.com/docs/guides/platform/free-plan>
- <https://render.com/docs/free>
- <https://render.com/docs/blueprint-spec>
