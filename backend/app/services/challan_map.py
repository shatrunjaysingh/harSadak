"""A small map of where the violation happened, for the challan and the case page.

Drawn here, on the server, from the state's own map tiles (a tile server, or an .mbtiles
file on this machine). The case's location is never sent to Google or another outside
map service: the only request is for map squares around the place, to the state's server.
Without a map server the picture is a plain grid with a scale, so every challan still
shows the accuracy circle and the direction.

The map is for orientation. The coordinates printed beside it are the record.
"""

from __future__ import annotations

import asyncio
import io
import math
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageDraw, ImageFont

ZOOM = 17                 # about 1 m per pixel in Jharkhand
SIZE = (960, 440)         # pixels; printed about 170 mm wide
TILE = 256
#: Public services whose terms forbid this use, or that are outside the state.
REFUSED_HOSTS = ("openstreetmap.org", "google.com", "googleapis.com", "arcgisonline.com", "bing.com")


class MapSourceError(ValueError):
    pass


def check_source(tile_url: str) -> None:
    """Raises if the address is not one the state can use for case locations."""
    if tile_url.endswith(".mbtiles"):
        if not Path(tile_url).is_file():
            raise MapSourceError("No .mbtiles file at that path on this server.")
        return
    u = urlparse(tile_url)
    if not all(k in tile_url for k in ("{z}", "{x}", "{y}")):
        raise MapSourceError("The address needs {z}, {x} and {y}, e.g. https://maps.example.gov.in/{z}/{x}/{y}.png")
    if u.scheme != "https" and u.hostname not in ("localhost", "127.0.0.1"):
        raise MapSourceError("Use an https address.")
    host = (u.hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in REFUSED_HOSTS):
        raise MapSourceError("Public map services are not used: case locations would leave the state. "
                             "Use the state's own tile server or an .mbtiles file.")


def _pixel(lat: float, lon: float, z: int = ZOOM) -> tuple[float, float]:
    n = 2 ** z * TILE
    s = math.sin(math.radians(lat))
    return (lon + 180) / 360 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n


def metres_per_pixel(lat: float, z: int = ZOOM) -> float:
    return 156543.03392 * math.cos(math.radians(lat)) / 2 ** z


@lru_cache(maxsize=512)
def _mbtile(path: str, z: int, x: int, y: int) -> bytes | None:
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        row = db.execute("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                         (z, x, 2 ** z - 1 - y)).fetchone()   # MBTiles rows count from the south
    return row[0] if row else None


_tile_cache: dict[tuple[str, int, int, int], bytes] = {}


async def _tiles(source: str, key: str, need: list[tuple[int, int]]) -> dict[tuple[int, int], Image.Image]:
    got: dict[tuple[int, int], Image.Image] = {}
    if source.endswith(".mbtiles"):
        for x, y in need:
            data = _mbtile(source, ZOOM, x, y)
            if data:
                got[(x, y)] = Image.open(io.BytesIO(data)).convert("RGB")
        return got
    headers = {"User-Agent": "traffic-case-system/1"} | ({"Authorization": f"Bearer {key}"} if key else {})
    async with httpx.AsyncClient(timeout=6, headers=headers, follow_redirects=False) as http:
        async def one(x: int, y: int) -> None:
            k = (source, ZOOM, x, y)
            if k not in _tile_cache:
                r = await http.get(source.format(z=ZOOM, x=x, y=y))
                if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
                    return
                if len(_tile_cache) > 2000:
                    _tile_cache.clear()
                _tile_cache[k] = r.content
            got[(x, y)] = Image.open(io.BytesIO(_tile_cache[k])).convert("RGB")
        results = await asyncio.gather(*(one(x, y) for x, y in need), return_exceptions=True)
    if all(isinstance(r, Exception) for r in results) and results:
        raise MapSourceError(f"The map server did not answer ({type(results[0]).__name__}).")
    return got


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSans.ttf", "Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


async def picture(where: dict[str, Any], source: str | None, key: str = "", attribution: str = "") -> tuple[bytes, str]:
    """PNG of the place, and a one-line note on what the background is."""
    lat, lon = where["lat"], where["lon"]
    w, h = SIZE
    cx, cy = _pixel(lat, lon)
    left, top = cx - w / 2, cy - h / 2
    img = Image.new("RGB", SIZE, (238, 236, 230))
    note = ""
    if source:
        need = [(x, y) for x in range(int(left // TILE), int((left + w) // TILE) + 1)
                for y in range(int(top // TILE), int((top + h) // TILE) + 1)]
        try:
            tiles = await _tiles(source, key, need)
        except (MapSourceError, OSError, sqlite3.Error) as e:
            tiles, note = {}, f"Map server unavailable ({e}); position shown on a plain grid."
        for (x, y), t in tiles.items():
            img.paste(t, (round(x * TILE - left), round(y * TILE - top)))
        if tiles:
            note = f"Map: {attribution or 'state map server'}."
            if len(tiles) < len(need):
                note += " Some map squares were missing."
        elif not note:
            note = "The map server has no map for this place; position shown on a plain grid."
    else:
        note = "No map server connected: plain grid of 100 m squares."
    mpp = metres_per_pixel(lat)
    d = ImageDraw.Draw(img, "RGBA")
    if not note.startswith("Map:"):  # plain grid, 100 m squares, aligned to the point
        step = 100 / mpp
        for i in range(-10, 11):
            d.line([(w / 2 + i * step, 0), (w / 2 + i * step, h)], fill=(200, 196, 186), width=1)
            d.line([(0, h / 2 + i * step), (w, h / 2 + i * step)], fill=(200, 196, 186), width=1)

    px, py = w / 2, h / 2
    acc = where.get("accuracy_m") or 0
    r = max(acc / mpp, 6)
    d.ellipse([px - r, py - r, px + r, py + r], fill=(200, 30, 30, 50), outline=(180, 20, 20, 230), width=2)
    heading = where.get("heading_deg")
    if heading is not None:
        a = math.radians(heading)
        L = max(r + 40, 70)
        ex, ey = px + L * math.sin(a), py - L * math.cos(a)
        d.line([(px, py), (ex, ey)], fill=(20, 40, 140, 255), width=6)
        for side in (-1, 1):
            b = a + math.pi + side * 0.45
            d.line([(ex, ey), (ex + 20 * math.sin(b), ey - 20 * math.cos(b))], fill=(20, 40, 140, 255), width=6)
    d.ellipse([px - 11, py - 11, px + 11, py + 11], fill=(180, 20, 20), outline="white", width=3)

    f, fs = _font(26), _font(20)
    # north arrow
    nx, ny = w - 44, 20
    d.polygon([(nx, ny), (nx - 14, ny + 38), (nx, ny + 29), (nx + 14, ny + 38)], fill=(30, 30, 30))
    d.text((nx - 9, ny + 40), "N", fill=(30, 30, 30), font=f)
    # scale bar
    metres = 200 if 200 / mpp < w / 3 else 100
    bar = metres / mpp
    d.rectangle([14, h - 50, 30 + bar, h - 10], fill=(255, 255, 255, 210))
    d.line([(20, h - 18), (20 + bar, h - 18)], fill=(30, 30, 30), width=5)
    for x in (20, 20 + bar):
        d.line([(x, h - 26), (x, h - 14)], fill=(30, 30, 30), width=2)
    d.text((22, h - 48), f"{metres} m", fill=(30, 30, 30), font=fs)
    # coordinates
    label = f"{abs(lat):.6f} {'N' if lat >= 0 else 'S'}, {abs(lon):.6f} {'E' if lon >= 0 else 'W'}"
    if acc:
        label += f"  (±{acc:.0f} m circle)"
    tw = d.textlength(label, font=f)
    d.rectangle([10, 10, 24 + tw, 48], fill=(255, 255, 255, 220))
    d.text((16, 13), label, fill=(30, 30, 30), font=f)
    if attribution and note.startswith("Map:"):
        aw = d.textlength(attribution, font=fs)
        d.rectangle([w - aw - 16, h - 30, w, h], fill=(255, 255, 255, 200))
        d.text((w - aw - 8, h - 27), attribution, fill=(60, 60, 60), font=fs)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue(), note


async def for_case(db, where: dict[str, Any]) -> tuple[bytes, str]:
    from app.services import integrations

    row = await integrations.get(db, "maps")
    if row.mode != "live" or not row.config.get("tile_url"):
        return await picture(where, None)
    try:
        check_source(row.config["tile_url"])
    except MapSourceError as e:
        b, _ = await picture(where, None)
        return b, f"Map server not usable ({e}); position shown on a plain grid."
    return await picture(where, row.config["tile_url"], integrations.secret(row), row.config.get("attribution", ""))
