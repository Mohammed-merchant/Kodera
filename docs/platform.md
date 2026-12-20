# Multi-tenant platform: backend

One server answers calls for many businesses (clients, "tenants"). Each client has its own agent,
phone numbers, team, calls, transcripts, appointments and contacts, and can never see another
client's data. The plan and the phases are in [PLAN.md](../PLAN.md).

**State (Phase 2 done):** database, sign-in, roles, tenant isolation and the `/api/v1`
foundation. The dashboards themselves (Next.js, `/admin` and `/app`) come in Phase 3. The old
single-password `/dashboard` still works until Phase 7.

## API

`/api/v1`, documented at **`/api/v1/docs`** (open locally; in production only for a signed-in
super admin).

| Area | Prefix | Who |
|---|---|---|
| Sign-in, tokens, invitations, password reset | `/api/v1/auth` | everyone |
| Clients, numbers, plans, team, audit, view-as-client | `/api/v1/admin` | super admin, support (read-only) |
| A client's overview, calls, appointments, contacts, members | `/api/v1/tenant` | the client's users, or a super admin viewing that client |

- **Errors** always look like:
  `{"error": {"code": "not_found", "message": "...", "details": {}, "request_id": "..."}}`
- **Lists** take `?page=&page_size=&sort=` (prefix `-` for descending) and return
  `{items, total, page, page_size}`.

## Roles

| Role | Can |
|---|---|
| `super_admin` | everything on the platform; while viewing a client, acts as its owner |
| `support` | read the platform; view clients read-only |
| `tenant_owner` | everything in their client, including members and integrations |
| `tenant_manager` | calls, appointments, contacts, the agent; not members, deletion or integrations |
| `tenant_viewer` | read only |

The full matrix is in `app/core/permissions.py`. Every route declares its permission, and
`tests/test_api_permissions.py` fails if a new route does not.

## Sign-in and sessions

- **Access token**: JWT, 15 minutes, in the HttpOnly cookie `kd_access`.
- **Refresh token**: random, 14 days, HttpOnly cookie `kd_refresh`, sent only to
  `/api/v1/auth`. It is replaced on every refresh. If an old token is used again, every session
  from that sign-in is ended, because someone has a copy. Two tabs refreshing in the same moment
  are allowed (30-second grace).
- **CSRF**: every request that changes something must repeat the `kd_csrf` cookie in the
  `X-CSRF-Token` header.
- **Passwords**: argon2id. Older scrypt hashes are upgraded at the next sign-in.
- **Brute force**: 10 failed sign-ins per IP per 15 minutes; 5 wrong passwords lock the account
  for 15 minutes, doubling up to 24 hours.
- **Ending sessions**: signing out, disabling a user or changing a password ends their sessions;
  disabling also locks out their access token on its next request.

## Isolation: two walls

1. **The API.** The tenant comes from the session, never from the request. Every `/tenant`
   route takes a `Scope`, and every query filters on it.
2. **Postgres row-level security** on every tenant-owned table (`app/db/rls.py`). A `/tenant`
   request and a live call set `app.tenant_id` for their transactions, so even a query that
   forgot its filter returns only that tenant's rows and cannot write another's. System work
   (saving calls, the worker, super admin lists) runs without the setting and sees all rows.

**Production must run the app as a non-superuser role.** Postgres superusers skip row-level
security, and the official Postgres image makes `POSTGRES_USER` a superuser. Once, after the
migrations:

```bash
uv run python -m app.cli create-app-role app_rw          # asks for its password
```

Then in `.env`:

```
MIGRATIONS_DATABASE_URL=postgresql+asyncpg://app:OWNER_PASSWORD@postgres:5432/app
DATABASE_URL=postgresql+asyncpg://app_rw:APP_RW_PASSWORD@postgres:5432/app
```

If the app runs as a role that skips row-level security, it logs `rls_not_enforced` at startup.

## How calls reach a client

At call start the dialled number is looked up in the number inventory
(`/api/v1/admin/numbers`, matched on its last 10 digits); `?tenant=<slug>` on the Exotel
Voicebot URL also works. Unknown numbers go to tenant 1, the original install. The carrier
webhook and the live call both record the client, and the whole call runs inside that client's
row-level-security scope.

## Upgrading an existing server

1. **Back up the database.** Migration 0008 moves data between tables and cannot be reversed.
2. Run the migrations: `uv run alembic -c app/db/alembic.ini upgrade head`. This converts:
   - roles: `owner` and `developer` become `super_admin`; `admin`, `manager` and `viewer` become
     `tenant_owner`, `tenant_manager` and `tenant_viewer`
   - leads become contacts
   - each client's agent settings become its agent version 1
3. Everyone signs in again (sessions are now tokens).
4. Set `AUTH_SECRET` and create the `app_rw` role (above).

## Local development

```bash
uv run alembic -c app/db/alembic.ini upgrade head
uv run python -m app.seed                # 1 super admin + 3 demo clients, password Kodera-demo-2026
uv run uvicorn app.main:app --reload
# API docs: http://127.0.0.1:8000/api/v1/docs
```

The seed creates:
- `admin@kodera.dev` (super admin)
- Sunrise Family Clinic (clinic), Skyline Realty (real estate) and Spice Route Kitchen (restaurant),
  each with `owner@`, `manager@` and `viewer@<slug>.example` and about 60 days of calls

Tests: `uv run pytest`. The Postgres row-level-security tests run when `TEST_POSTGRES_URL`
points at an empty database (see `tests/test_rls_postgres.py`).

## The agent of a client

Calls get a prompt built in layers (`app/services/prompt_builder.py`):

1. the platform base prompt (super admin, Prompts & templates)
2. the industry template (clinic, real estate, restaurant, other)
3. the rules of the actions the client switched on (book, take messages, capture leads,
   ask for a person)
4. the client's own layer, fenced in `<business_instructions>`: instructions, tone, FAQs,
   facts, knowledge files, hand-over rules
5. the calendar and the time, last, so the start of the prompt stays the same between calls
   (prompt cache)

Client text is checked on save: instructions that try to override the rules, reveal the prompt
or ask callers for OTPs, card numbers or PINs are refused. The client edits and tests all this
in Agent settings (`/app/agent`):
- **Preview** shows what the agent is told, without the platform layer.
- **Playground** chats with the draft. Tools run dry, so nothing is booked; it needs the GPU
  server.

Publishing makes a version live from the next call; any version can be rolled back.

The clinic template is special: until the super admin publishes a clinic version, clinic calls
use the original, tested receptionist prompt unchanged.

Modes at call start:
- **Paused** (client switch), or **over the plan's minutes with hard block**: the agent only
  takes messages.
- **More calls at once than the plan allows** (needs Redis): a short busy message, then the call
  ends.

## After each call

When a call is saved, the worker (`app/workers/tasks.py`) runs `app/services/after_call.py`:
1. **Cost estimate**: `RATE_*_PER_MIN`.
2. **AI summary**: one LLM request for the summary, sentiment, caller name, intent and tags.
3. **Usage**: the call's day is recomputed into `usage_daily`. When the soft-warning share of
   the plan is passed (80% by default), the owners get one e-mail that month.
4. **Notifications**: e-mail notifications and webhooks for `call.completed`, `call.missed`,
   `appointment.booked`, `lead.captured` and `message.taken`.

If the GPU server is off, the summary and the events wait. A job every 5 minutes retries calls
of the last day; after a day the events go out without a summary.

**E-mail**: set `SMTP_*` in `.env`. Without `SMTP_HOST`, e-mails are only logged.

## Webhooks (for client developers)

The client adds an https URL in Notifications & integrations and copies the signing secret,
which is shown once. Each event is a POST of JSON:

```json
{"id": 123, "event": "lead.captured", "created_at": "...", "data": {"call_id": 9, "from": "+91...",
 "outcome": "lead", "summary": "...", "sentiment": "positive", "details": {...}}}
```

Headers: `X-Kodera-Event`, `X-Kodera-Delivery`, and
`X-Kodera-Signature: t=<unix seconds>,v1=<hex>`, where `v1` is HMAC-SHA256 of `"<t>." + body`
with the secret. Check the signature and reject old timestamps.

Delivery rules:
- **Retries**: an answer other than 2xx is retried after 1 min, 5 min, 30 min, 2 h and 6 h.
- **Given up at once**: 400 and 410.
- **No redirects** are followed.
- **Private, loopback and link-local addresses are refused** (checked again at each delivery).

Webhook secrets are derived from `AUTH_SECRET`, so changing it changes them.

## Recordings and files

Stored under `STORAGE_DIR` (the `app_storage` volume in Docker). They are served only through
`/api/v1/media/...` links:
- signed, and valid for 15 minutes
- support seeking (Range)
- issued only to the call's own client

Recordings are stereo: the caller on the left, the agent on the right.

## Dashboards and end-to-end tests

```bash
cd web && npm install && npm run dev          # http://localhost:3000 (API on :8000)
npm run e2e                                   # needs the API with the seed data and the dev server
```

The end-to-end tests (`web/e2e`, Playwright) sign in as the seeded accounts and walk through
both dashboards. They change demo data (drafts, versions, notes): run them on a local database.
