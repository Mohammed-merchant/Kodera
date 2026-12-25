// Route guard for the dashboards. It only decides where to send the browser; it is not security:
// every API call is authorised by FastAPI. A browser with no session cookie at all is sent to
// sign in before any dashboard code loads.
//
// kd_access (JWT, 15 min) or kd_csrf (lives as long as the session) means "has a session": the
// refresh cookie itself is only sent to /api/v1/auth, so pages cannot see it. An expired access
// token is renewed by the API client on the first call.
import { NextResponse, type NextRequest } from "next/server";

export function proxy(request: NextRequest) {
  const hasSession = request.cookies.has("kd_access") || request.cookies.has("kd_csrf");
  if (hasSession) return NextResponse.next();
  const url = request.nextUrl.clone();
  const next = request.nextUrl.pathname + request.nextUrl.search;
  url.pathname = "/login";
  url.search = next && next !== "/" ? `?next=${encodeURIComponent(next)}` : "";
  return NextResponse.redirect(url);
}

export const config = {
  // "/" and the other marketing pages are the public website: no session needed.
  matcher: ["/admin/:path*", "/app/:path*"],
};
