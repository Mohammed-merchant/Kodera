"""Every /api/v1 route declares who may call it, and every /tenant route is tenant-scoped.
A new route that forgets either fails here."""

from typing import Any

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from app.api.v1.deps import current_principal, tenant_scope
from app.core.permissions import (
    PLATFORM_PERMISSIONS,
    ROLE_PERMISSIONS,
    TENANT_PERMISSIONS,
    allowed,
)
from app.main import api_v1


def _calls(dep: Dependant) -> list[Any]:
    out = [dep.call]
    for sub in dep.dependencies:
        out += _calls(sub)
    return out


def _routes() -> list[APIRoute]:
    def walk(routes: Any) -> list[APIRoute]:
        found = []
        for r in routes:
            if isinstance(r, APIRoute):
                found.append(r)
            elif hasattr(r, "original_router"):  # FastAPI 0.16x wraps included routers
                found += walk(r.original_router.routes)
            elif hasattr(r, "routes"):
                found += walk(r.routes)
        return found

    return [r for r in walk(api_v1.router.routes) if r.include_in_schema]


def test_every_route_declares_one_permission() -> None:
    routes = _routes()
    assert len(routes) >= 40
    for route in routes:
        calls = _calls(route.dependant)
        marks = {getattr(c, "permission", None) for c in calls} - {None}
        signed_in_only = current_principal in calls and not marks
        assert len(marks) == 1 or signed_in_only, f"{route.methods} {route.path}: {marks}"
        for mark in marks:
            assert mark == "public" or mark in PLATFORM_PERMISSIONS | TENANT_PERMISSIONS, mark


def test_every_tenant_route_is_scoped() -> None:
    for route in _routes():
        if route.path.startswith("/tenant"):
            assert tenant_scope in _calls(route.dependant), f"{route.methods} {route.path}"


def test_role_matrix() -> None:
    assert ROLE_PERMISSIONS["super_admin"] == PLATFORM_PERMISSIONS
    assert not ROLE_PERMISSIONS["super_admin"] & TENANT_PERMISSIONS  # only while viewing a client
    assert allowed("tenant_owner", "members:write") and not allowed(
        "tenant_manager", "members:write"
    )
    assert allowed("tenant_manager", "agent:publish") and not allowed(
        "tenant_viewer", "agent:write"
    )
    assert all(p.endswith(":read") for p in ROLE_PERMISSIONS["tenant_viewer"])
    assert not allowed("support", "tenants:write") and allowed("support", "impersonate")
    assert not any(
        allowed(r, "impersonate") for r in ("tenant_owner", "tenant_manager", "tenant_viewer")
    )
