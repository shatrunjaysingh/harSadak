"use client";

import { useCallback, useEffect, useState } from "react";
import { adminApi, type CameraHealth } from "@/lib/api";

const STATE: Record<CameraHealth["state"], { label: string; cls: string; rank: number }> = {
  silent: { label: "Silent", cls: "badge-danger", rank: 0 },
  never: { label: "Not connected", cls: "badge", rank: 5 },
  behind: { label: "Falling behind", cls: "badge-warning", rank: 1 },
  clock: { label: "Clock", cls: "badge-warning", rank: 2 },
  gps: { label: "No GPS", cls: "badge-warning", rank: 3 },
  ok: { label: "Working", cls: "badge-success", rank: 4 },
};

function ago(iso: string | null): string {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 90) return `${Math.round(s)} s ago`;
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 172800) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}

/** Is every camera in your area sending, keeping up, on the right time and, if mobile, located. */
export default function HealthPage() {
  const [rows, setRows] = useState<CameraHealth[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => adminApi.cameraHealth().then(setRows, (e) => setError(e.message)), []);
  useEffect(() => {
    load();
    const t = setInterval(load, 30_000);
    return () => clearInterval(t);
  }, [load]);

  const sorted = rows ? [...rows].sort((a, b) => STATE[a.state].rank - STATE[b.state].rank || a.id.localeCompare(b.id)) : [];
  const count = (s: CameraHealth["state"]) => rows?.filter((r) => r.state === s).length ?? 0;
  const trouble = count("silent") + count("behind") + count("clock") + count("gps");

  return (
    <div className="animate-fade">
      <h1 className="h-page">Camera health</h1>
      <p className="subtle mt-1">Each camera&apos;s software reports every minute. Silent for 5 minutes means it is down: send someone. Updates by itself.</p>
      <div className="mt-5 grid grid-cols-4 gap-3">
        {([["Working", count("ok"), "var(--jade)"], ["Need attention", trouble, trouble ? "var(--danger)" : undefined],
          ["Not connected yet", count("never"), undefined], ["Cameras", rows?.length ?? 0, undefined]] as const).map(([l, v, c]) => (
          <div key={l} className="card p-4"><div className="label">{l}</div><div className="text-2xl font-semibold tabular-nums" style={c ? { color: c } : undefined}>{rows ? v : "…"}</div></div>
        ))}
      </div>
      {error && <p className="mt-3 text-danger" role="alert">{error}</p>}
      <div className="card mt-4 overflow-hidden p-0">
        <table className="w-full text-sm2">
          <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
            {["Camera", "Status", "Last report", "Last frame", "Waiting", "Clock", "GPS"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
          </tr></thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={r.id} style={{ borderBottom: "1px solid var(--border)" }}>
                <td className="px-4 py-2.5"><div className="font-medium">{r.name}</div><div className="mono text-xs2 text-muted">{r.id} · {r.place}</div></td>
                <td className="px-4 py-2.5">
                  <span className={STATE[r.state].cls}>{STATE[r.state].label}</span>
                  {r.state !== "ok" && <div className="mt-1 max-w-[16rem] text-xs2 text-muted">{r.reason}</div>}
                  {r.errors.length > 0 && <div className="mono mt-1 max-w-[16rem] truncate text-xs2 text-muted" title={r.errors.join("\n")}>{r.errors[r.errors.length - 1]}</div>}
                </td>
                <td className="px-4 py-2.5 text-muted">{ago(r.last_seen_at)}</td>
                <td className="px-4 py-2.5 text-muted">{r.last_frame_at ? ago(r.last_frame_at) : "—"}</td>
                <td className="px-4 py-2.5 tabular-nums">{r.backlog_s != null ? `${Math.round(r.backlog_s / 60)} min` : "—"}{r.pending_files ? <span className="text-muted"> · {r.pending_files} file{r.pending_files > 1 ? "s" : ""}</span> : null}</td>
                <td className="whitespace-nowrap px-4 py-2.5 tabular-nums">{r.clock_offset_ms != null ? <span title={r.ntp_server ?? ""}>{r.clock_offset_ms > 0 ? "+" : ""}{Math.round(r.clock_offset_ms)} ms</span> : "—"}</td>
                <td className="px-4 py-2.5 text-muted">{r.mobile ? ago(r.gps_last_at) : "fixed"}</td>
              </tr>
            ))}
            {rows?.length === 0 && <tr><td colSpan={7} className="px-4 py-6 text-center text-muted">No cameras in your area.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs2 text-muted">Clock: how far the camera computer&apos;s clock is from the national time server; over 1 s needs fixing, over 30 s blocks challans. Waiting: video recorded but not yet checked.</p>
    </div>
  );
}
