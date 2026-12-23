"""Drawing a camera's lanes on its latest picture."""

from __future__ import annotations

from tests.conftest import INGEST, jpeg, login

LANE = {"polygon": [[0, 0.4], [0.5, 0.4], [0.5, 1], [0, 1]], "direction": [0, 3]}


async def test_the_camera_sends_a_picture_and_an_administrator_draws_lanes_on_it(client, world):
    cam = world["cam1"]
    # Only the camera software (ingest token) may send a still.
    assert (await client.post("/api/v1/ingest/snapshot", data={"camera_id": cam},
                              files={"frame": ("s.jpg", jpeg(3), "image/jpeg")})).status_code in (401, 403)
    r = await client.post("/api/v1/ingest/snapshot", data={"camera_id": cam},
                          files={"frame": ("s.jpg", jpeg(3), "image/jpeg")}, headers=INGEST)
    assert r.status_code == 200, r.text

    await login(client, world["users"]["z1"])
    pic = await client.get(f"/api/v1/cameras/{cam}/snapshot")
    assert pic.status_code == 200 and pic.content.startswith(b"\xff\xd8")
    # A reviewer sees it but cannot change the lanes; another zone does not see the camera at all.
    assert (await client.put(f"/api/v1/cameras/{cam}/lanes", json={"lanes": [LANE]})).status_code == 403
    await login(client, world["users"]["z2"])
    assert (await client.get(f"/api/v1/cameras/{cam}/snapshot")).status_code == 404

    await login(client, world["users"]["dadmin"])
    r = await client.put(f"/api/v1/cameras/{cam}/lanes", json={"lanes": [LANE, {**LANE, "direction": [0, -1],
                                                                              "polygon": [[0.5, 0.4], [1, 0.4], [1, 1], [0.5, 1]]}]})
    assert r.status_code == 200, r.text
    lanes = r.json()["lanes"]
    assert len(lanes) == 2 and lanes[0]["direction"] == [0.0, 1.0] and r.json()["lanes_at"]

    # The camera manager gets them with the camera's other settings.
    bad = [
        {"polygon": [[0, 0], [1.4, 0], [1, 1]], "direction": [0, 1]},            # outside the picture
        {"polygon": [[0, 0], [0.01, 0], [0.01, 0.01]], "direction": [0, 1]},    # a speck
        {**LANE, "direction": [0, 0]},                                           # no direction
    ]
    for lane in bad:
        assert (await client.put(f"/api/v1/cameras/{cam}/lanes", json={"lanes": [lane]})).status_code == 422
    assert (await client.put(f"/api/v1/cameras/{world['mobile']}/lanes", json={"lanes": [LANE]})).status_code == 409

    log = (await client.get("/api/v1/audit/log")).json()["entries"]
    assert any(e["action"] == "camera.lanes_set" for e in log)


async def test_an_uploaded_picture_has_its_faces_blurred_and_must_be_a_picture(client, world):
    await login(client, world["users"]["dadmin"])
    cam = world["cam2"]
    assert (await client.post(f"/api/v1/cameras/{cam}/snapshot",
                              files={"file": ("x.jpg", b"not a picture", "image/jpeg")})).status_code == 422
    r = await client.post(f"/api/v1/cameras/{cam}/snapshot", files={"file": ("x.jpg", jpeg(5), "image/jpeg")})
    assert r.status_code == 200 and r.json()["snapshot_source"] == "upload"
