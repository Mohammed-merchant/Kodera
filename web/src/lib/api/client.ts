"use client";

// Typed client for /api/v1 (types generated from FastAPI's OpenAPI: npm run gen:api).
//
//   const { data } = useQuery({ queryKey: ["calls"], queryFn: () => unwrap(api.GET("/tenant/calls")) });
//
// - Requests go to the same origin (/api/v1), so the session cookies travel with them.
// - Changing requests carry the X-CSRF-Token header (copied from the kd_csrf cookie).
// - On 401 the access token is refreshed once, shared by every request waiting at that moment,
//   and the request is retried. If refreshing fails the user is sent to the sign-in page.
import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
    public requestId?: string,
  ) {
    super(message);
  }

  /** Field-level messages from a 422 ({ fieldName: message }). */
  get fields(): Record<string, string> {
    const list = (this.details.fields ?? []) as { field: string; message: string }[];
    return Object.fromEntries(list.map((f) => [f.field, f.message]));
  }
}

const SAFE = new Set(["GET", "HEAD", "OPTIONS"]);
const AUTH_FREE = ["/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/password-reset",
  "/api/v1/auth/invitations/"];

export function readCookie(name: string): string {
  if (typeof document === "undefined") return "";
  const hit = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : "";
}

function withCsrf(request: Request): Request {
  if (SAFE.has(request.method)) return request;
  const headers = new Headers(request.headers);
  headers.set("X-CSRF-Token", readCookie("kd_csrf"));
  return new Request(request, { headers });
}

let refreshing: Promise<boolean> | null = null;

export function refreshSession(): Promise<boolean> {
  refreshing ??= fetch("/api/v1/auth/refresh", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": readCookie("kd_csrf") },
  })
    .then(async (res) => {
      if (res.status === 409) {
        // Another tab refreshed a moment ago; its new cookie is already ours.
        await new Promise((r) => setTimeout(r, 250));
        return true;
      }
      return res.ok;
    })
    .catch(() => false)
    .finally(() => {
      setTimeout(() => (refreshing = null), 0);
    });
  return refreshing;
}

/** A full page load, used when the session changes (sign in/out, view as client): every
 * cached query of the old identity must go, which client-side routing would keep. */
export function hardNavigate(path: string) {
  window.location.assign(path);
}

export function goToSignIn() {
  if (typeof window === "undefined") return;
  const here = window.location.pathname + window.location.search;
  if (window.location.pathname.startsWith("/login")) return;
  hardNavigate(`/login?next=${encodeURIComponent(here)}`);
}

async function sessionFetch(input: Request): Promise<Response> {
  const spare = input.clone();
  const response = await fetch(withCsrf(input));
  const path = new URL(input.url).pathname;
  if (response.status !== 401 || AUTH_FREE.some((p) => path.startsWith(p))) return response;
  if (await refreshSession()) return fetch(withCsrf(spare));
  goToSignIn();
  return response;
}

export const api = createClient<paths>({
  baseUrl: "/api/v1",
  credentials: "same-origin",
  fetch: sessionFetch,
});

type ErrorBody = { error?: { code?: string; message?: string; details?: Record<string, unknown>; request_id?: string } };

/** The data of an openapi-fetch result, or a thrown ApiError with the server's message. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result: { data?: T; error?: unknown; response: Response };
  try {
    result = await call;
  } catch {
    throw new ApiError(0, "network", "No connection. Check your network and try again.");
  }
  if (result.response.ok) return result.data as T;
  const body = (result.error ?? {}) as ErrorBody;
  const err = body.error ?? {};
  throw new ApiError(
    result.response.status,
    err.code ?? "error",
    err.message ?? `Request failed (${result.response.status})`,
    err.details ?? {},
    err.request_id,
  );
}
