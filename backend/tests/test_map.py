"""The map on the challan: drawn here from the state's own tiles, never a public service."""

from __future__ import annotations

import io
import sqlite3

import pytest
from PIL import Image

from app.services import challan_map
from tests.conftest import ingest, login
from tests.test_location import pdf_text, try_approve

HERE = {"lat": 23.36412, "lon": 85.32601, "accuracy_m": 5, "heading_deg": 180}


def mbtiles(path, colour=(40, 90, 200)):
    """A tiny state map file: blue squares around HERE at zoom 17."""
    px, py = challan_map._pixel(HERE["lat"], HERE["lon"])
    b = io.BytesIO()
    Image.new("RGB", (256, 256), colour).save(b, "PNG")
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE tiles (zoom_level int, tile_column int, tile_row int, tile_data blob)")
        for x in range(int(px // 256) - 3, int(px // 256) + 4):
            for y in range(int(py // 256) - 3, int(py // 256) + 4):
                db.execute("INSERT INTO tiles VALUES (17, ?, ?, ?)", (x, 2 ** 17 - 1 - y, b.getvalue()))
    challan_map._mbtile.cache_clear()
    return str(path)


@pytest.mark.parametrize("url", ["https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                                 "https://mt1.google.com/vt?x={x}&y={y}&z={z}",
                                 "http://maps.example.gov.in/{z}/{x}/{y}.png", "https://maps.example.gov.in/tiles"])
def test_public_or_unsafe_map_sources_are_refused(url):
    with pytest.raises(challan_map.MapSourceError):
        challan_map.check_source(url)


async def test_state_map_file_is_drawn_under_the_point(tmp_path):
    png, note = await challan_map.picture(HERE, mbtiles(tmp_path / "jh.mbtiles"), attribution="Test map")
    img = Image.open(io.BytesIO(png)).convert("RGB")
    assert img.size == challan_map.SIZE and note == "Map: Test map."
    assert img.getpixel((300, 120)) == (40, 90, 200)       # the state's map, not the grid
    r, g, b = img.getpixel((img.width // 2, img.height // 2))
    assert r > 150 and g < 60                              # the red dot at the centre


async def test_without_a_map_server_the_challan_still_has_a_grid_map(client, world):
    d, r = await try_approve(client, world, world["cam1"], "map1", 80)
    assert r.status_code == 200, r.text
    text = pdf_text((await client.get(f"/api/v1/challans/{r.json()['challan']['id']}/pdf")).content)
    assert "No map server connected" in text and "coordinates above are the record" in text
    assert "Arrow: the way the camera faces" not in text   # no facing was surveyed in the test camera


async def test_case_map_follows_the_area_and_uses_the_state_file(client, world, tmp_path):
    c = await ingest(client, world["cam1"], track="map2", seed=81)
    await login(client, world["users"]["z2"])
    assert (await client.get(f"/api/v1/cases/{c['case_id']}/map.png")).status_code == 404
    await login(client, world["users"]["admin"])
    path = mbtiles(tmp_path / "state.mbtiles")
    try:
        r = await client.put("/api/v1/settings/integrations/maps",
                             json={"mode": "live", "config": {"tile_url": path, "attribution": "State map"}})
        assert r.status_code == 200, r.text
        t = (await client.post("/api/v1/settings/integrations/maps/test")).json()
        assert t["last_test_ok"], t
        bad = await client.put("/api/v1/settings/integrations/maps", json={
            "mode": "live", "config": {"tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png"}})
        assert bad.status_code == 422 and "leave the state" in bad.text
        await login(client, world["users"]["z1"])
        m = await client.get(f"/api/v1/cases/{c['case_id']}/map.png")
        assert m.status_code == 200 and m.headers["content-type"] == "image/png"
        assert m.headers["x-map-note"].startswith("Map:") and "no-store" in m.headers["cache-control"]
    finally:
        await login(client, world["users"]["admin"])
        await client.put("/api/v1/settings/integrations/maps", json={"mode": "off", "config": {}})
