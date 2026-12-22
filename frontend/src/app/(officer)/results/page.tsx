"use client";

import { useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { STATUS_LABEL, VIOLATION_LABEL, api, type Results } from "@/lib/api";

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

export default function ResultsPage() {
  const { area } = useOfficer();
  const [r, setR] = useState<Results | null>(null);
  useEffect(() => {
    api.results(area || undefined).then(setR, () => setR(null));
  }, [area]);

  return (
    <div className="animate-fade max-w-5xl">
      <h1 className="h-page">Results</h1>
      <p className="subtle mt-1">For your area. How many cases the cameras found and what officers decided.</p>
      {r && (
        <>
          <div className="mt-5 grid gap-4 sm:grid-cols-3">
            <div className="stat-tile card p-4"><div className="label">Cases</div><div className="text-3xl font-semibold tabular-nums">{r.cases}</div></div>
            <div className="stat-tile card p-4"><div className="label">Waiting for review</div><div className="text-3xl font-semibold tabular-nums">{(r.by_status.needs_plate ?? 0) + (r.by_status.ready_for_review ?? 0) + (r.by_status.more_evidence ?? 0)}</div></div>
            <div className="stat-tile card p-4"><div className="label">Approved by officers</div><div className="text-3xl font-semibold tabular-nums">{r.approval_rate == null ? "—" : `${Math.round(r.approval_rate * 100)}%`}</div><div className="text-xs2 text-muted">of decided cases. Low means the system needs work.</div></div>
          </div>
          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <Bars title="By violation" data={r.by_violation} labels={VIOLATION_LABEL} />
            <Bars title="By status" data={r.by_status} labels={STATUS_LABEL} />
            <Bars title="Why officers rejected" data={r.reject_reasons} />
          </div>
        </>
      )}
    </div>
  );
}
