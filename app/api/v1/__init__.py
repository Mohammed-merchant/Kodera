"""/api/v1: the dashboards' API, mounted on the main app as its own FastAPI application so it has
its own OpenAPI document, error format and docs, apart from the carrier webhooks.

Docs: /api/v1/docs (Swagger) and /api/v1/openapi.json. Open in local/staging; in production
only for a signed-in super admin.
"""

from fastapi import FastAPI, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse

from app import __version__
from app.api.v1 import (
    admin,
    admin_platform,
    admin_tenants,
    auth,
    checkout,
    demo_requests,
    errors,
    tenant,
    tenant_agent,
    tenant_campaigns,
    tenant_integrations,
    tenant_more,
)
from app.api.v1.deps import Principal
from app.core.config import get_settings


def build() -> FastAPI:
    api = FastAPI(
        title="Kodera Platform API",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        description="Multi-tenant AI calling agent platform. Errors: "
        '`{"error": {"code", "message", "details", "request_id"}}`. '
        "Lists: `?page=&page_size=&sort=` returning `{items, total, page, page_size}`.",
    )
    errors.install(api)
    api.include_router(auth.router)
    api.include_router(admin.router)
    api.include_router(admin_platform.router)
    api.include_router(admin_tenants.router)
    api.include_router(tenant.router)
    api.include_router(tenant_agent.router)
    api.include_router(tenant_integrations.router)
    api.include_router(tenant_more.router)
    api.include_router(tenant_campaigns.router)
    api.include_router(tenant_more.media)
    api.include_router(demo_requests.public)
    api.include_router(demo_requests.router)
    api.include_router(checkout.router)

    open_docs = get_settings().app_env != "production"

    async def _guard(request: Request) -> None:
        if open_docs:
            return
        from app.api.v1.deps import current_principal, get_factory

        principal: Principal = await current_principal(
            request,
            request.app.dependency_overrides.get(get_settings, get_settings)(),
            get_factory(request),
        )
        if principal.platform_role != "super_admin" or principal.impersonating:
            raise errors.ApiError(404, "not_found", "Not found")

    @api.get("/openapi.json", include_in_schema=False)
    async def openapi(request: Request) -> JSONResponse:
        await _guard(request)
        return JSONResponse(api.openapi())

    @api.get("/docs", include_in_schema=False)
    async def docs(request: Request) -> HTMLResponse:
        await _guard(request)
        return get_swagger_ui_html(openapi_url="/api/v1/openapi.json", title="Kodera API")

    return api


__all__ = ["build"]
