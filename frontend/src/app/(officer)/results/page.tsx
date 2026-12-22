"use client";

import { useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { STATUS_LABEL, VIOLATION_LABEL, adminApi, api, type Impact, type Results } from "@/lib/api";

function Bars({ title, data, labels }: { title: string; data: Record<string, number>; labels?: Record<string, string> }) {
  const max = Math.max(1, ...Object.values(data));
  const rows = Object.entries(data).sort((a, b) => b[1] - a[1]);
  return (
    <div className="card p-4">
      <div className="label">{title}</div>
      {rows.length === 0 && <p className="subtle">Nothing yet.</p>}
      <div className="space-y-2">
        {rows.map(([k, v]) => (
          <div key={k} className="grid grid-cols-[10rem_1fr_3rem] items-center gap-3 text-sm2">
            <span className="truncate">{labels?.[k] ?? k}</span>
            <span className="h-2 rounded-full" style={{ width: `${(v / max) * 100}%`, background: "var(--accent)" }} />
            <span className="text-right tabular-nums">{v}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

const pct = (v: number | null) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v}%`);

/** Deaths in pilot areas against control areas: the honest measure on the slide. */
function ImpactCard({ impact }: { impact: Impact | null }) {
  return (
    <div className="card mt-6 p-4">
      <div className="label">Lives: pilot areas against control areas (IRAD)</div>
      {!impact || impact.areas.length === 0 ? (
        <p className="subtle">No pilot or control areas set yet. An administrator sets them under Administration, and loads monthly crash counts from IRAD.</p>
      ) : (
        <>
          <div className="mt-2 grid gap-4 sm:grid-cols-3">
            <div><div className="text-xs2 text-muted">Deaths per month, pilot areas</div><div className="text-2xl font-semibold">{pct(impact.pilot_change_pct)}</div></div>
            <div><div className="text-xs2 text-muted">Same, control areas</div><div className="text-2xl font-semibold">{pct(impact.control_change_pct)}</div></div>
            <div><div className="text-xs2 text-muted">Difference (what enforcement did)</div><div className="text-2xl font-semibold" style={{ color: (impact.difference_pct_points ?? 0) < 0 ? "var(--jade)" : undefined }}>{impact.difference_pct_points == null ? "—" : `${impact.difference_pct_points} points`}</div></div>
          </div>
          <table className="mt-4 w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted">{["Area", "Group", "Start", "Before /month", "After /month", "Months after"].map((h) => <th key={h} className="py-1.5 font-medium">{h}</th>)}</tr></thead>
            <tbody>{impact.areas.map((a) => (
              <tr key={a.path} style={{ borderTop: "1px solid var(--border)" }}>
                <td className="py-1.5">{a.name}</td><td className="capitalize">{a.programme}</td><td>{a.start}</td>
                <td className="tabular-nums">{a.deaths_per_month_before}</td><td className="tabular-nums">{a.deaths_per_month_after ?? "—"}</td><td>{a.months_after}</td>
              </tr>))}</tbody>
          </table>
          <p className="mt-2 text-xs2 text-muted">{impact.note} A fall that also happened in control areas was not caused by enforcement.</p>
        </>
      )}
    </div>
  );
}

export default function ResultsPage() {
  const { area } = useOfficer();
  const [r, setR] = useState<Results | null>(null);
  const [impact, setImpact] = useState<Impact | null>(null);
  useEffect(() => {
    api.results(area || undefined).then(setR, () => setR(null));
  }, [area]);
  useEffect(() => {
    adminApi.impact().then(setImpact, () => setImpact(null));
  }, []);

  return (
    <div className="animate-fade max-w-5xl">
      <h1 className="h-page">Results</h1>
      <p className="subtle mt-1">For your area. How many cases the cameras found and what officers decided.</p>
      {r && (
        <>
          <div className="mt-5 grid gap-4 sm:grid-cols-3">
            <div className="stat-tile card p-4"><div className="label">Cases</div><div className="text-3xl font-semibold tabular-nums">{r.cases}</div></div>
            <div className="stat-tile card p-4"><div className="label">Waiting for review</div><div className="text-3xl font-semibold tabular-nums">{(r.by_status.needs_plate ?? 0) + (r.by_status.ready_for_review ?? 0) + (r.by_status.more_evidence ?? 0)}</div></div>
            <div className="stat-tile card p-4"><div className="label">Approved by officers</div><div className="text-3xl font-semibold tabular-nums">{r.approval_rate == null ? "—" : `${Math.round(r.approval_rate * 100)}%`}</div><div className="text-xs2 text-muted">of decided cases. Low means the system needs work.</div>{r.cancelled_on_appeal > 0 && <div className="mt-1 text-xs2" style={{ color: "var(--warning)" }}>{r.cancelled_on_appeal} challan{r.cancelled_on_appeal === 1 ? "" : "s"} cancelled on appeal</div>}</div>
          </div>
          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <Bars title="By violation" data={r.by_violation} labels={VIOLATION_LABEL} />
            <Bars title="By status" data={r.by_status} labels={STATUS_LABEL} />
            <Bars title="Why officers rejected" data={r.reject_reasons} />
          </div>
        </>
      )}
      <ImpactCard impact={impact} />
    </div>
  );
}
