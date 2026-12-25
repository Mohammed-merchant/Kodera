"""Demo requests from the marketing site: anyone can send one; bots filling the hidden field
are not saved; 5 an hour per IP; only platform staff see them; only admins change them."""

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import ratelimit
from app.db.models import DemoRequest
from tests.api_fixtures import login, send

FORM = {
    "name": "Asha Rao",
    "email": "Asha@Salon.example",
    "phone": "+91 98765 43210",
    "company": "Glow Salon",
    "industry": "salon",
    "calls_per_month": "500-2000",
    "message": "We miss calls on weekends.",
    "source": "/industries/salons?utm_source=google",
}


async def test_anyone_can_ask_for_a_demo(
    web: httpx.AsyncClient, data: async_sessionmaker[AsyncSession]
) -> None:
    web.cookies.clear()
    r = await web.post("/api/v1/public/demo-requests", json=FORM)
    assert r.status_code == 201 and r.json() == {"ok": True}
    bot = await web.post("/api/v1/public/demo-requests", json={**FORM, "website": "x.com"})
    assert bot.status_code == 201  # looks accepted, is not saved
    bad = await web.post("/api/v1/public/demo-requests", json={**FORM, "email": "nope"})
    assert bad.status_code == 422
    async with data() as s:
        rows = (await s.scalars(select(DemoRequest))).all()
    assert len(rows) == 1 and rows[0].email == "asha@salon.example" and rows[0].status == "new"


async def test_rate_limited_per_ip(web: httpx.AsyncClient) -> None:
    ratelimit._memory.clear()
    codes = [
        (await web.post("/api/v1/public/demo-requests", json=FORM)).status_code for _ in range(6)
    ]
    assert codes == [201] * 5 + [429]


async def test_only_platform_staff_see_and_update(web: httpx.AsyncClient) -> None:
    await web.post("/api/v1/public/demo-requests", json=FORM)
    await login(web, "owner@a.dev")  # a client's owner
    assert (await web.get("/api/v1/admin/demo-requests")).status_code == 403
    await login(web, "help@k.dev")  # support: may read, not change
    items = (await web.get("/api/v1/admin/demo-requests")).json()["items"]
    assert items[0]["company"] == "Glow Salon"
    url = f"/api/v1/admin/demo-requests/{items[0]['id']}"
    assert (await send(web, "PATCH", url, json={"status": "won"})).status_code == 403
    await login(web, "root@k.dev")
    r = await send(web, "PATCH", url, json={"status": "contacted"})
    assert r.status_code == 200 and r.json()["status"] == "contacted"
    assert (await send(web, "PATCH", url, json={"status": "maybe"})).status_code == 422
    listed = await web.get("/api/v1/admin/demo-requests?status=contacted")
    assert listed.json()["total"] == 1
