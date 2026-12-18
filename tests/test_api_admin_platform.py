"""Admin platform pages: live calls, prompts, plans, usage, health, flags and settings."""

import httpx

from tests.api_fixtures import login, send


async def test_platform_pages(web: httpx.AsyncClient) -> None:
    await login(web, "root@k.dev")
    live = (await web.get("/api/v1/admin/live/calls")).json()
    assert live == {"items": [], "redis_ok": False}  # no Redis in tests
    r = await send(
        web, "POST", "/api/v1/admin/prompts/base", json={"body": "Never invent facts. " * 3}
    )
    assert r.status_code == 201 and r.json()["version"] == 1
    assert (await send(web, "POST", "/api/v1/admin/prompts/base/1/publish")).status_code == 200
    prompts = (await web.get("/api/v1/admin/prompts")).json()
    assert prompts["base"][0]["status"] == "published"
    r = await send(
        web,
        "PUT",
        "/api/v1/admin/plans/starter",
        json={
            "name": "Starter",
            "price_month": 599900,
            "included_minutes": 1000,
            "max_concurrent_calls": 2,
            "overage_rate": 500,
        },
    )
    assert r.status_code == 200
    usage = (await web.get("/api/v1/admin/usage")).json()
    alpha = next(i for i in usage["items"] if i["tenant"] == "Alpha Clinic")
    assert alpha["revenue"] == 599900 and alpha["calls"] == 1
    csv = await web.get("/api/v1/admin/usage/statement.csv")
    assert csv.status_code == 200 and "Alpha Clinic" in csv.text
    health = (await web.get("/api/v1/admin/health")).json()
    assert health["postgres"]["ok"] and health["redis"]["ok"] is False
    assert (
        await send(web, "PUT", "/api/v1/admin/flags", json={"key": "playground", "enabled": True})
    ).status_code == 200
    assert (
        await send(
            web,
            "PUT",
            "/api/v1/admin/settings",
            json={"key": "support_email", "value": "help@k.dev"},
        )
    ).status_code == 200
    fs = (await web.get("/api/v1/admin/flags")).json()
    assert fs["flags"][0]["key"] == "playground" and fs["settings"][0]["value"] == "help@k.dev"


async def test_support_cannot_change_platform(web: httpx.AsyncClient) -> None:
    await login(web, "help@k.dev")
    assert (await web.get("/api/v1/admin/usage")).status_code == 200
    r = await send(web, "PUT", "/api/v1/admin/flags", json={"key": "x1", "enabled": True})
    assert r.status_code == 403
