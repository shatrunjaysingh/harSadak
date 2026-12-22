"""Loading data from files a department already has: an IRAD crash export, turned
into weighted patrol sites. Columns are matched by name, case-insensitively."""

from __future__ import annotations

import csv
import io
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, scope
from app.models import Jurisdiction, Officer, PatrolSite

REQUIRED = {"site", "area"}
MAX_ROWS = 5000


class ImportError_(ValueError):
    pass


def _weight(deaths: float, crashes: float) -> float:
    # 1 for an ordinary place, up to 4 for the worst black spots.
    return round(min(4.0, 1.0 + deaths / 3 + crashes / 20), 2)


async def patrol_sites_from_csv(db: AsyncSession, actor: Officer, data: bytes) -> dict[str, int]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportError_("Save the file as CSV (UTF-8).")
    reader = csv.DictReader(io.StringIO(text))
    cols = {(c or "").strip().lower(): c for c in reader.fieldnames or []}
    if not REQUIRED <= cols.keys():
        raise ImportError_("The file needs at least the columns: site, area. Optional: lat, lon, deaths, crashes, note.")
    areas = {j.path for j in (await db.execute(select(Jurisdiction))).scalars()}
    existing = {(s.name, s.jurisdiction_path): s for s in (await db.execute(select(PatrolSite))).scalars()}
    added = updated = skipped = 0

    def num(row, key):
        try:
            return float((row.get(cols[key]) or "0").strip()) if key in cols else 0.0
        except ValueError:
            return 0.0

    for i, row in enumerate(reader):
        if i >= MAX_ROWS:
            break
        name = (row.get(cols["site"]) or "").strip()[:120]
        area = (row.get(cols["area"]) or "").strip().upper()
        if not name or area not in areas or not scope.covers(actor.jurisdiction_path, area):
            skipped += 1
            continue
        lat, lon = num(row, "lat") or None, num(row, "lon") or None
        weight = _weight(num(row, "deaths"), num(row, "crashes"))
        note = (row.get(cols["note"]) or "").strip()[:200] if "note" in cols else ""
        s = existing.get((name, area))
        if s:
            s.weight, s.lat, s.lon, s.note = weight, lat, lon, note or s.note
            updated += 1
        else:
            db.add(PatrolSite(name=name, jurisdiction_path=area, lat=lat, lon=lon, weight=weight, note=note))
            added += 1
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="data.imported",
                       record_type="integration", record_id="irad",
                       detail={"added": added, "updated": updated, "skipped": skipped, "officer": actor.full_name})
    await db.commit()
    return {"added": added, "updated": updated, "skipped": skipped}


async def crash_stats_from_csv(db: AsyncSession, actor: Officer, data: bytes) -> dict[str, int]:
    """Monthly crash counts per area (an IRAD export): area, month (YYYY-MM), crashes,
    deaths, two_wheeler_deaths. A month loaded again replaces the earlier figures."""
    from datetime import date

    from app.models import CrashStat

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportError_("Save the file as CSV (UTF-8).")
    reader = csv.DictReader(io.StringIO(text))
    cols = {(c or "").strip().lower(): c for c in reader.fieldnames or []}
    if not {"area", "month", "deaths"} <= cols.keys():
        raise ImportError_("The file needs the columns: area, month (YYYY-MM), deaths. Optional: crashes, two_wheeler_deaths.")
    areas = {j.path for j in (await db.execute(select(Jurisdiction))).scalars()}
    existing = {(c.jurisdiction_path, c.month): c for c in (await db.execute(select(CrashStat))).scalars()}
    added = updated = skipped = 0
    for i, row in enumerate(reader):
        if i >= MAX_ROWS:
            break
        area = (row.get(cols["area"]) or "").strip().upper()
        try:
            y, m = (row.get(cols["month"]) or "").strip()[:7].split("-")
            month = date(int(y), int(m), 1)
            vals = {k: int(float((row.get(cols[k]) or "0").strip() or 0)) if k in cols else 0
                    for k in ("crashes", "deaths", "two_wheeler_deaths")}
        except (ValueError, TypeError):
            skipped += 1
            continue
        if area not in areas or not scope.covers(actor.jurisdiction_path, area) or min(vals.values()) < 0:
            skipped += 1
            continue
        c = existing.get((area, month))
        if c:
            c.crashes, c.deaths, c.two_wheeler_deaths = vals["crashes"], vals["deaths"], vals["two_wheeler_deaths"]
            updated += 1
        else:
            db.add(CrashStat(jurisdiction_path=area, month=month, **vals))
            added += 1
    await audit.record(db, actor_type="officer", actor_id=str(actor.id), action="data.imported",
                       record_type="integration", record_id="irad-crashes",
                       detail={"added": added, "updated": updated, "skipped": skipped, "officer": actor.full_name})
    await db.commit()
    return {"added": added, "updated": updated, "skipped": skipped}


def _ring(coords: Any) -> list[list[float]] | None:
    """A GeoJSON outer ring ([lon, lat] pairs) as [lat, lon] pairs, checked."""
    if not isinstance(coords, list) or len(coords) < 4:
        return None
    out = []
    for p in coords[:5000]:
        if not (isinstance(p, list) and len(p) >= 2 and all(isinstance(v, (int, float)) for v in p[:2])):
            return None
        lon, lat = float(p[0]), float(p[1])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        out.append([round(lat, 6), round(lon, 6)])
    return out


async def boundaries_from_geojson(db: AsyncSession, officer: Officer, data: bytes) -> dict[str, int]:
    """Real area outlines: a GeoJSON FeatureCollection whose features carry the area's
    path in properties.area (e.g. "JH/RNC/Z1"), as Polygon or MultiPolygon. Replaces
    the rough circles used until then."""
    import json

    try:
        doc = json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ImportError_("That is not a GeoJSON file.")
    if not isinstance(doc, dict) or doc.get("type") != "FeatureCollection":
        raise ImportError_("Expected a GeoJSON FeatureCollection.")
    added: dict[str, list] = {}
    skipped = 0
    for f in doc.get("features") or []:
        props = (f or {}).get("properties") or {}
        path = str(props.get("area") or props.get("path") or "").strip().upper()
        geom = (f or {}).get("geometry") or {}
        polys = ([geom.get("coordinates")] if geom.get("type") == "Polygon"
                 else geom.get("coordinates") if geom.get("type") == "MultiPolygon" else None)
        j = await db.get(Jurisdiction, path) if path else None
        if not polys or j is None or not scope.covers(officer.jurisdiction_path, path):
            skipped += 1
            continue
        rings = [_ring(p[0]) for p in polys if isinstance(p, list) and p]
        if not rings or any(r is None for r in rings):
            skipped += 1
            continue
        added.setdefault(path, []).extend(rings)
    for path, rings in added.items():
        (await db.get(Jurisdiction, path)).geo = {"polygons": rings}
    await audit.record(db, actor_type="officer", actor_id=str(officer.id), action="data.imported",
                       record_type="feature", record_id="boundaries",
                       detail={"kind": "boundaries", "added": len(added), "skipped": skipped,
                               "officer": officer.full_name})
    await db.commit()
    return {"added": len(added), "updated": 0, "skipped": skipped}
