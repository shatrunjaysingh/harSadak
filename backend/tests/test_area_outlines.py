"""Area outlines for "use my location": public (it is a map), loaded only by an
administrator, and only for areas inside their own."""

from __future__ import annotations

import json

from tests.conftest import login


def collection(path: str) -> bytes:
    ring = [[85.30, 23.35], [85.34, 23.35], [85.34, 23.38], [85.30, 23.38], [85.30, 23.35]]  # [lon, lat]
    return json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"area": path}, "geometry": {"type": "Polygon", "coordinates": [ring]}},
        {"type": "Feature", "properties": {"area": "NOWHERE/X"}, "geometry": {"type": "Polygon", "coordinates": [ring]}},
    ]}).encode()


async def test_outlines_load_and_are_served_as_lat_lon(client, world):
    await login(client, world["users"]["admin"])
    r = await client.post("/api/v1/settings/areas/boundaries",
                          files={"file": ("zones.geojson", collection(world["z1"]), "application/geo+json")})
    assert r.json() == {"added": 1, "updated": 0, "skipped": 1}
    rows = (await client.get("/api/v1/settings/areas")).json()
    assert next(a for a in rows if a["path"] == world["z1"])["outline"] == "official"
    client.cookies.clear()
    pub = next(a for a in (await client.get("/api/v1/public/areas")).json() if a["path"] == world["z1"])
    assert pub["geo"]["polygons"][0][0] == [23.35, 85.30]


async def test_only_administrators_inside_their_area(client, world):
    await login(client, world["users"]["z1"])
    r = await client.post("/api/v1/settings/areas/boundaries",
                          files={"file": ("z.geojson", collection(world["z1"]), "application/geo+json")})
    assert r.status_code == 403
    await login(client, world["users"]["admin"])
    bad = await client.post("/api/v1/settings/areas/boundaries", files={"file": ("z.geojson", b"not json", "application/json")})
    assert bad.status_code == 422
