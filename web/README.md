# Kodera dashboards (Next.js)

The super admin dashboard (`/admin`) and the client dashboard (`/app`) in one Next.js app, with
the sign-in pages (`/login`, `/forgot-password`, `/reset-password`, `/invite`). Data comes from
the FastAPI backend's `/api/v1` (see [../docs/platform.md](../docs/platform.md)).

## Develop

```bash
# Backend (repo root), with a database that has the demo data (uv run python -m app.seed):
uv run uvicorn app.main:app --reload --port 8000

# Dashboards (this folder):
npm install
npm run dev            # http://localhost:3000, /api/v1 is forwarded to 127.0.0.1:8000
```

Point the forwarding elsewhere with `API_ORIGIN=http://host:port npm run dev`.

The browser only ever talks to one origin, so the session cookies stay first-party. In
production Caddy sends `/api/*` to FastAPI and the dashboard paths here (`docker/Caddyfile`).

## Scripts

| Script | What it does |
|---|---|
| `npm run dev` / `build` / `start` | Next.js |
| `npm run gen:api` | Regenerate `src/lib/api/schema.d.ts` from the running API's OpenAPI. Run it after changing an API schema; commit the result. |
| `npm run typecheck` | TypeScript |
| `npm run lint` | ESLint |
| `npm run check:contrast` | Every text colour pair of the design tokens reaches WCAG 4.5:1, light and dark |

## Layout

```
src/app/(auth)/            sign-in pages (split layout)
src/app/admin/             super admin dashboard (layout.tsx + frame.tsx: session gate and shell)
src/app/app/               client dashboard
src/app/admin/design-system  component gallery: review every component in both themes
src/components/ui/         the component library (Radix primitives, styled from the tokens)
src/components/shell/      sidebar, top bar, command palette, account menu, navigation
src/lib/api/               typed API client (openapi-fetch) with CSRF and token refresh
src/lib/                   auth hooks, theme, formatting (in the client's time zone), motion tokens
src/app/globals.css        the design tokens (PLAN.md section 9)
src/proxy.ts               sends signed-out browsers to /login (routing only; the API authorises)
```

## Design rules

- Colours, type, radius and motion come only from the tokens in `globals.css`. The default
  Tailwind palette is switched off, so a raw colour class does not exist.
- One accent: signal vermilion, for the primary action, the live pulse and the active nav.
  Status colours are separate, and every status has a label, not colour alone.
- 1px borders, not shadows. The single shadow token is for floating layers only.
- Motion uses transform and opacity only, with durations from `src/lib/motion.ts`. Everything
  respects the OS "reduce motion" setting.
- No made-up numbers in the dashboards. Pages that later phases build say so plainly.

## Next.js 16 notes

- `src/proxy.ts` is Next 16's name for middleware.
- `cacheComponents` is on. The dashboards render on the client behind a session gate, so
  instant-navigation checks are limited to segments that opt in
  (`experimental.instantInsights.validationLevel: "manual-warning"` in `next.config.ts`).
- Read `node_modules/next/dist/docs/` before using an API you have not used in this version.
