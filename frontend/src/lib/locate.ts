import type { Area } from "@/lib/api";

/** Which area a point lies in, worked out on the phone: the location is never sent. */

function inPolygon(lat: number, lon: number, ring: number[][]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [yi, xi] = ring[i], [yj, xj] = ring[j];
    if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi + 1e-12) + xi) inside = !inside;
  }
  return inside;
}

function km(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const r = Math.PI / 180, a = Math.sin(((lat2 - lat1) * r) / 2) ** 2 +
    Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin(((lon2 - lon1) * r) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(a));
}

/** The best match: a zone before its district; a real outline before a rough circle;
 *  among circles, the nearest. Null when the point is in none of them. */
export function findArea(lat: number, lon: number, areas: Area[]): { area: Area; approximate: boolean } | null {
  const hits: { area: Area; rank: number; approximate: boolean }[] = [];
  for (const a of areas) {
    const g = a.geo;
    if (!g) continue;
    const levelRank = a.level === "zone" ? 0 : 1000;
    if (g.polygons?.some((ring) => inPolygon(lat, lon, ring))) {
      hits.push({ area: a, rank: levelRank, approximate: false });
    } else if (g.points && g.radius_km) {
      const d = Math.min(...g.points.map(([y, x]) => km(lat, lon, y, x)));
      if (d <= g.radius_km) hits.push({ area: a, rank: levelRank + 100 + d, approximate: true });
    }
  }
  hits.sort((x, y) => x.rank - y.rank);
  return hits[0] ? { area: hits[0].area, approximate: hits[0].approximate } : null;
}
