"""Staff dashboard: bookings, calls and database performance.

GET  /dashboard               the page (HTML only; it contains no data)
POST /dashboard/api/login     {"password": "..."} -> sets the session cookie
POST /dashboard/api/logout
GET  /dashboard/api/overview  all numbers as JSON (needs the cookie)
GET  /dashboard/api/settings  Google Sheet / Calendar settings (secrets only as hints)
PUT  /dashboard/api/settings/sheet|calendar, POST .../test, GET /dashboard/api/google/connect
"""

import base64
import json
import secrets
import time
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from app.business import integrations
from app.business.dashboard_stats import build_overview, calendar_overview, call_detail
from app.core.config import Settings, get_settings
from app.core.dashboard_auth import (
    COOKIE_NAME,
    client_ip,
    limiter,
    make_token,
    password_is_correct,
    require_dashboard_login,
)
from app.core.logging import get_logger

log = get_logger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"], include_in_schema=False)

PAGE = Path(__file__).resolve().parent.parent / "static" / "dashboard.html"
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
    # Everything is in the one file; only the font comes from Google Fonts.
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; script-src 'unsafe-inline'; "
        "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
        # No other site may frame the dashboard (clickjacking).
        "frame-ancestors 'none'"
    ),
}


class LoginBody(BaseModel):
    password: str


@router.get("")
async def page(settings: Annotated[Settings, Depends(get_settings)]) -> HTMLResponse:
    if not settings.dashboard_password.get_secret_value():
        raise HTTPException(status_code=404)
    return HTMLResponse(PAGE.read_text(encoding="utf-8"), headers=PAGE_HEADERS)


@router.post("/api/login")
async def login(
    body: LoginBody,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, bool]:
    if not settings.dashboard_password.get_secret_value():
        raise HTTPException(status_code=404)
    ip = client_ip(request)
    if limiter.blocked(ip):
        log.warning("dashboard_login_blocked", ip=ip)
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")
    if not password_is_correct(settings, body.password):
        limiter.record_failure(ip)
        log.warning("dashboard_login_failed", ip=ip)
        raise HTTPException(status_code=401, detail="Wrong password")
    limiter.clear(ip)
    response.set_cookie(
        COOKIE_NAME,
        make_token(settings),
        max_age=settings.dashboard_session_hours * 3600,
        httponly=True,
        samesite="strict",
        # HTTPS (as the proxy reports it) or production: the cookie never travels over plain HTTP.
        secure=request.url.scheme == "https" or settings.app_env == "production",
        path="/dashboard",
    )
    response.headers["Cache-Control"] = "no-store"
    log.info("dashboard_login", ip=ip)
    return {"ok": True}


@router.post("/api/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/dashboard")
    return {"ok": True}


@router.get("/api/overview", dependencies=[Depends(require_dashboard_login)])
async def overview(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    state = request.app.state
    return await build_overview(state.session_factory, state.redis, settings)


@router.get("/api/calls/{call_id}", dependencies=[Depends(require_dashboard_login)])
async def call(
    call_id: int,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    detail = await call_detail(request.app.state.session_factory, settings, call_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Call not found")
    return detail


@router.get("/api/calendar", dependencies=[Depends(require_dashboard_login)])
async def calendar(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    return await calendar_overview(request.app.state.session_factory, settings)


# ---------- Settings: Google Sheet and Google Calendar ----------

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
# Calendar events only (create / delete), plus the account's e-mail to show who is connected.
GOOGLE_SCOPES = "https://www.googleapis.com/auth/calendar.events openid email"
STATE_SECONDS = 600
_oauth_states: dict[str, float] = {}  # state -> expiry; one app process, so memory is enough


class SheetBody(BaseModel):
    enabled: bool
    url: str = ""
    secret: str | None = None  # None = keep the saved one


class CalendarBody(BaseModel):
    enabled: bool
    calendar_id: str = "primary"
    client_id: str | None = None
    client_secret: str | None = None


def _clean_url(url: str) -> str:
    url = url.strip()
    if url and not url.startswith("https://script.google.com/"):
        raise HTTPException(
            status_code=422,
            detail="Paste the Apps Script web app URL "
            "(it starts with https://script.google.com/ and ends with /exec).",
        )
    return url


@router.get("/api/settings", dependencies=[Depends(require_dashboard_login)])
async def get_integrations(
    request: Request, response: Response, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    return await integrations.public_status(settings, request.app.state.session_factory)


@router.put("/api/settings/sheet", dependencies=[Depends(require_dashboard_login)])
async def save_sheet(
    body: SheetBody, request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, object]:
    changes: dict[str, str | None] = {
        "sheet_enabled": "true" if body.enabled else "false",
        "google_sheet_url": _clean_url(body.url),
    }
    if body.secret is not None:
        changes["google_sheet_secret"] = body.secret.strip()
    factory = request.app.state.session_factory
    await integrations.save(factory, changes)
    return await integrations.public_status(settings, factory)


@router.post("/api/settings/sheet/test", dependencies=[Depends(require_dashboard_login)])
async def test_sheet(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, object]:
    eff = await integrations.effective_settings(settings, request.app.state.session_factory)
    ok, message = await integrations.test_sheet(eff)
    integrations.record("sheet", ok, message)
    return {"ok": ok, "message": message}


@router.put("/api/settings/calendar", dependencies=[Depends(require_dashboard_login)])
async def save_calendar(
    body: CalendarBody, request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, object]:
    changes: dict[str, str | None] = {
        "calendar_enabled": "true" if body.enabled else "false",
        "google_calendar_id": body.calendar_id.strip() or "primary",
    }
    if body.client_id is not None:
        changes["google_client_id"] = body.client_id.strip()
    if body.client_secret is not None:
        changes["google_client_secret"] = body.client_secret.strip()
    factory = request.app.state.session_factory
    await integrations.save(factory, changes)
    return await integrations.public_status(settings, factory)


@router.post("/api/settings/calendar/test", dependencies=[Depends(require_dashboard_login)])
async def test_calendar(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, object]:
    from app.integrations.google_calendar import API_URL, CalendarConfig, access_token

    eff = await integrations.effective_settings(settings, request.app.state.session_factory)
    cfg = CalendarConfig.from_settings(eff)
    if not cfg.refresh_token:
        return {"ok": False, "message": "Not connected. Click Connect Google Calendar first."}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            token = await access_token(client, cfg)
            resp = await client.get(
                f"{API_URL}/calendars/{quote(cfg.calendar_id, safe='')}",
                headers={"Authorization": f"Bearer {token}"},
            )
        ok = resp.status_code == 200
        name = resp.json().get("summary", cfg.calendar_id) if ok else ""
        message = (
            f'Connected to the calendar "{name}".'
            if ok
            else (f'Google answered {resp.status_code} for calendar "{cfg.calendar_id}".')
        )
    except Exception as exc:  # refused token, network...
        ok, message = False, f"Google refused the connection ({type(exc).__name__}). Connect again."
    integrations.record("calendar", ok, message)
    return {"ok": ok, "message": message}


@router.get("/api/google/connect", dependencies=[Depends(require_dashboard_login)])
async def google_connect(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> RedirectResponse:
    """Sends the browser to Google's "Allow" page for the clinic's calendar."""
    eff = await integrations.effective_settings(settings, request.app.state.session_factory)
    if not (eff.google_client_id and eff.google_client_secret.get_secret_value()):
        raise HTTPException(
            status_code=400, detail="Save the Google OAuth client ID and secret first."
        )
    now = time.time()
    for old in [s for s, exp in _oauth_states.items() if exp < now]:
        _oauth_states.pop(old, None)
    state = secrets.token_urlsafe(24)
    _oauth_states[state] = now + STATE_SECONDS
    query = urlencode({
        "client_id": eff.google_client_id, "redirect_uri": integrations.redirect_uri(settings),
        "response_type": "code", "scope": GOOGLE_SCOPES, "access_type": "offline",
        "prompt": "consent", "state": state, "include_granted_scopes": "true",
    })  # fmt: skip
    return RedirectResponse(f"{GOOGLE_AUTH_URL}?{query}", status_code=302)


@router.get("/api/google/callback")
async def google_callback(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    state: str = "",
    code: str = "",
    error: str = "",
) -> RedirectResponse:
    """Google sends the browser back here. No session cookie arrives (it is SameSite=Strict and
    this is a redirect from google.com), so the one-time `state` made by /google/connect for a
    signed-in user is what proves the request."""
    back = "/dashboard#settings"
    if _oauth_states.pop(state, 0) < time.time():
        return RedirectResponse(f"{back}?google=expired", status_code=302)
    if error or not code:
        return RedirectResponse(f"{back}?google=denied", status_code=302)
    factory = request.app.state.session_factory
    eff = await integrations.effective_settings(settings, factory)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(GOOGLE_TOKEN_URL, data={
                "code": code, "client_id": eff.google_client_id,
                "client_secret": eff.google_client_secret.get_secret_value(),
                "redirect_uri": integrations.redirect_uri(settings),
                "grant_type": "authorization_code",
            })  # fmt: skip
        tokens = resp.json()
    except (httpx.HTTPError, ValueError):
        tokens = {}
    refresh = tokens.get("refresh_token") if isinstance(tokens, dict) else None
    if not refresh:
        log.warning("google_connect_failed", status=getattr(resp, "status_code", None))
        return RedirectResponse(f"{back}?google=failed", status_code=302)
    account = _email_from_id_token(str(tokens.get("id_token", "")))
    await integrations.save(factory, {
        "google_refresh_token": refresh, "google_account": account, "calendar_enabled": "true",
    })  # fmt: skip
    integrations.record("calendar", True, f"Connected as {account or 'the Google account'}.")
    log.info("google_calendar_connected")
    return RedirectResponse(f"{back}?google=connected", status_code=302)


@router.post("/api/settings/calendar/disconnect", dependencies=[Depends(require_dashboard_login)])
async def google_disconnect(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, object]:
    factory = request.app.state.session_factory
    eff = await integrations.effective_settings(settings, factory)
    token = eff.google_refresh_token.get_secret_value()
    if token:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(GOOGLE_REVOKE_URL, data={"token": token})
        except httpx.HTTPError:
            pass  # revoking is a courtesy; forgetting the token below is what matters
    await integrations.save(factory, {"google_refresh_token": "", "google_account": ""})
    integrations.record("calendar", False, "Disconnected.")
    return await integrations.public_status(settings, factory)


def _email_from_id_token(id_token: str) -> str:
    """The e-mail inside Google's id_token (it came straight from Google over HTTPS)."""
    try:
        payload = id_token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return str(data.get("email", ""))[:200]
    except (IndexError, ValueError):
        return ""
