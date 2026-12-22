from app.db import SessionLocal
from app.models import PatrolSite
from tests.conftest import login


async def test_patrol_plan_is_for_supervisors_stable_and_in_area(client, world):
    async with SessionLocal() as db:
        for i in range(4):
            db.add(PatrolSite(name=f"z1 site {i}", jurisdiction_path=world["z1"], weight=1 + i))
            db.add(PatrolSite(name=f"z2 site {i}", jurisdiction_path=world["z2"], weight=1))
        await db.commit()

    await login(client, world["users"]["z1"])
    assert (await client.get("/api/v1/patrol/plan")).status_code == 403

    await login(client, world["users"]["sup"])
    a = (await client.get("/api/v1/patrol/plan", params={"area": world["z1"], "teams": 3})).json()
    b = (await client.get("/api/v1/patrol/plan", params={"area": world["z1"], "teams": 3})).json()
    assert a["plan"] == b["plan"] and len(a["plan"]) == 3
    assert all(r["area"] == world["z1"] for r in a["plan"])
    assert len({r["site_id"] for r in a["plan"]}) == 3
    far = await client.get("/api/v1/patrol/plan", params={"day": "2020-01-01"})
    assert far.status_code == 400
