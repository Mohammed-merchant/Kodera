# Multi-client platform: developer console and client dashboards

One server answers calls for many businesses (clients, "tenants"). Each client has its own AI
agent settings, phone numbers, team, calls, transcripts, appointments and leads.

| Page | Who | What |
|---|---|---|
| `/login` | everyone | one sign-in page; each person lands on their own dashboard |
| `/console` | our developers | every client: create, configure the agent, numbers, users, live calls, audit log, system health |
| `/app` | a client's staff | their own overview, calls with transcripts, appointments, leads, AI agent facts, team, activity |

Developers open any client's dashboard from the console (`/app?tenant=<id>`). They see exactly
what the client sees, a yellow bar says so, and every change is logged under the developer's name.

## Turn it on

1. `uv run alembic -c app/db/alembic.ini upgrade head` (migration 0007). The existing install
   becomes client 1 ("default"); all old calls and appointments belong to it, and calls to numbers
   no client owns are answered as client 1. Nothing changes for callers.
2. Create the first owner, either way:
   - `uv run python -m app.cli create-owner you@company.com "Your Name"` (asks for the password), or
   - put `PLATFORM_OWNER_EMAIL` / `PLATFORM_OWNER_PASSWORD` in `.env`, restart once, then remove
     the password from `.env`.
3. Sign in at `/login`. Add developers under **Developers**, then add clients under **Clients**
   (optionally with their first admin, who then adds their own team).

The old single-password `/dashboard` still works unchanged.

## Roles

| Console (developers) | Can |
|---|---|
| owner | everything, including adding and removing developers |
| developer | create and configure every client (agent, numbers, users) |
| support | read-only; can open client dashboards read-only |

| Client dashboard | Can |
|---|---|
| admin | everything in their client, including team members |
| manager | appointments, leads and the AI agent business facts |
| viewer | read-only |

## Routing a call to a client

A call belongs to a client when the number dialled is one of its **phone numbers** (console →
client → Phone numbers; matched on the last 10 digits), or when the Exotel Voicebot URL names it:
`wss://DOMAIN/ws/exotel?tenant=<short id>`. Otherwise it is client 1.

## Agent configuration

Saved per client as JSON (`tenants.agent_config`) and laid over `.env` at the start of every call,
so a change works from the next call without a restart. An empty field means "use `.env`".

- Client admins and managers edit the business facts: agent name, business name, contact person,
  greeting, address, prices, knowledge base, open days, hours, appointment length, time zone.
- Developers also edit tone, extra instructions, the full system prompt (with placeholders
  `{agent} {business} {calendar} {today} {now} {address} {pricing} {hours}`), longest reply,
  turn wait, idle hang-up and noise suppression. The **Preview** panel shows the exact greeting
  and prompt before saving.

Shared by all clients (set in `.env`): carrier, booking backend (local / Cal.diy / Smart
Hospital), Google Sheet / Calendar copies, the GPU model servers.

## Leads

After every call the caller becomes (or updates) a lead of that client: call count, last contact,
and the name from a booking. A booking moves a *new* lead to *converted*; a status staff set is
never overwritten. Staff can add leads by hand, change status and notes, and export CSV.

## Security

- One account per person; passwords hashed with scrypt; at least 10 characters mixing two kinds.
- Sessions are random cookies (HttpOnly, SameSite=Strict, Secure on HTTPS); only their SHA-256 is
  stored, so signing out, disabling a user or changing a password ends sessions at once.
- Five wrong passwords from one IP block it for 15 minutes.
- A suspended client's users cannot sign in.
- Every query of the client API is limited to the user's own client; client users never reach
  `/platform/api`.
- Pages allow scripts only from this server (no inline script or style); text from callers is
  always shown as plain text. CSV exports neutralise cells that a spreadsheet would run as formulas.

## Design

Built with the ui-ux-pro-max skill (`--design-system "B2B SaaS admin dashboard AI voice agent call
analytics" --density 8 --variance 3 --motion 3`): app shell with sidebar, filterable tables and a
detail panel; minimal Swiss style; slate surfaces with a status-green accent; Fira Sans and Fira
Code; light and dark themes; 4.5:1 contrast, visible focus, keyboard-operable tables, tabs and
chart, reduced motion respected. Files: `app/api/static/ui/`.
