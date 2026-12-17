"""Pages of the two dashboards and the shared sign-in.

GET  /login                 sign-in page (both dashboards)
GET  /console               super admin console (developers)
GET  /app                   client dashboard
GET  /ui/{file}             their CSS and JavaScript
POST /auth/api/login        {"email", "password"} -> session cookie, and where to go
POST /auth/api/logout
GET  /auth/api/me
POST /auth/api/password     {"current", "new"}

The pages hold no data: everything comes from /platform/api and /app/api with the cookie.
"""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.auth import (
    COOKIE_NAME,
    CurrentUser,
    audit,
    authenticate,
    cookie_secure,
    end_all_sessions,
    end_session,
    hash_password,
    password_problem,
    start_session,
    verify_password,
)
from app.core.config import Settings, get_settings
from app.core.dashboard_auth import client_ip, limiter
from app.core.logging import get_logger
from app.db.models import Tenant, User

log = get_logger(__name__)
router = APIRouter(include_in_schema=False)

UI = Path(__file__).resolve().parent.parent / "static" / "ui"
ASSETS = {  # the only files served, so no path tricks are possible
    "ui.css": "text/css",
    "ui.js": "text/javascript",
    "login.js": "text/javascript",
    "console.js": "text/javascript",
    "app.js": "text/javascript",
    "agent_form.js": "text/javascript",
    "favicon.svg": "image/svg+xml",
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; connect-src 'self'; img-src 'self' data:; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": CSP,
}


def _page(name: str) -> HTMLResponse:
    return HTMLResponse((UI / name).read_text(encoding="utf-8"), headers=PAGE_HEADERS)


@router.get("/login")
async def login_page() -> HTMLResponse:
    return _page("login.html")


@router.get("/console")
async def console_page() -> HTMLResponse:
    return _page("console.html")


@router.get("/app")
async def app_page() -> HTMLResponse:
    return _page("app.html")


@router.get("/ui/{name}")
async def asset(name: str) -> FileResponse:
    if name not in ASSETS:
        raise HTTPException(status_code=404)
    return FileResponse(
        UI / name,
        media_type=ASSETS[name],
        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/admin")
async def admin_redirect() -> RedirectResponse:
    return RedirectResponse("/login", status_code=302)


class LoginBody(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


def _home(user: User) -> str:
    return "/console" if user.scope == "platform" else "/app"


@router.post("/auth/api/login")
async def login(
    body: LoginBody,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    ip = client_ip(request)
    if limiter.blocked(ip):
        log.warning("login_blocked", ip=ip)
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")
    factory = request.app.state.session_factory
    user = await authenticate(factory, body.email, body.password)
    if user is None:
        limiter.record_failure(ip)
        log.warning("login_failed", ip=ip)
        raise HTTPException(status_code=401, detail="Wrong e-mail or password")
    if user.scope == "tenant":
        async with factory() as session:
            tenant = await session.get(Tenant, user.tenant_id)
        if tenant is None or tenant.status == "suspended":
            raise HTTPException(
                status_code=403, detail="This account is suspended. Contact your provider."
            )
    limiter.clear(ip)
    token = await start_session(
        factory, user, settings, ip=ip, user_agent=request.headers.get("user-agent", "")
    )
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.dashboard_session_hours * 3600,
        httponly=True,
        samesite="strict",
        secure=cookie_secure(request, settings),
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    log.info("login", user_id=user.id, scope=user.scope)
    return {"ok": True, "home": _home(user)}


@router.post("/auth/api/logout")
async def logout(request: Request, response: Response) -> dict[str, bool]:
    await end_session(request.app.state.session_factory, request.cookies.get(COOKIE_NAME))
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/auth/api/me")
async def me(user: CurrentUser, request: Request, response: Response) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    tenant = None
    if user.tenant_id is not None:
        async with request.app.state.session_factory() as session:
            t = await session.get(Tenant, user.tenant_id)
            if t is not None:
                tenant = {"id": t.id, "name": t.name, "slug": t.slug, "status": t.status}
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "scope": user.scope,
        "role": user.role,
        "tenant": tenant,
        "home": "/console" if user.is_platform else "/app",
    }


class PasswordBody(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


@router.post("/auth/api/password")
async def change_password(
    body: PasswordBody,
    user: CurrentUser,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, bool]:
    if problem := password_problem(body.new):
        raise HTTPException(status_code=422, detail=problem)
    factory = request.app.state.session_factory
    async with factory() as session, session.begin():
        row = await session.scalar(select(User).where(User.id == user.id))
        if row is None or not verify_password(body.current, row.password_hash):
            raise HTTPException(status_code=401, detail="The current password is wrong")
        row.password_hash = hash_password(body.new)
    # Every other browser of this user is signed out; this one gets a fresh session.
    await end_all_sessions(factory, user.id)
    async with factory() as session:
        fresh = await session.get(User, user.id)
    assert fresh is not None
    token = await start_session(
        factory, fresh, settings, ip=client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
    )  # fmt: skip
    response.set_cookie(
        COOKIE_NAME, token, max_age=settings.dashboard_session_hours * 3600, httponly=True,
        samesite="strict", secure=cookie_secure(request, settings), path="/",
    )  # fmt: skip
    await audit(factory, user, "password.changed", tenant_id=user.tenant_id, target=user.email)
    return {"ok": True}
