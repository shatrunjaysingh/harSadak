"use client";

import { EyeOff, Shuffle } from "lucide-react";
import { useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { reportsApi, type PatrolPlan } from "@/lib/api";
import { useT } from "@/lib/i18n";

function day(offset: number) {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return d.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

export default function PatrolPage() {
  const { area } = useOfficer();
  const t = useT();
  const [offset, setOffset] = useState(0);
  const [teams, setTeams] = useState(3);
  const [plan, setPlan] = useState<PatrolPlan | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    reportsApi.patrol({ day: day(offset), area: area || undefined, teams }).then(setPlan, (e) => setError(e.message));
  }, [offset, area, teams]);

  return (
    <div className="animate-fade max-w-4xl">
      <h1 className="h-page">{t("Patrol plan")}</h1>
      <p className="subtle mt-1">
        {t("Where mobile cameras go each day, chosen at random and weighted towards dangerous roads. If riders cannot predict where the cameras are, they wear helmets everywhere.")}
      </p>
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <div className="seg inline-flex">
          {[["Yesterday", -1], ["Today", 0], ["Tomorrow", 1]].map(([l, o]) => (
            <button key={l} aria-pressed={offset === o} onClick={() => setOffset(o as number)} className="filter-chip">{t(l as string)}</button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm2">
          {t("Teams")}
          <select className="input w-20" value={teams} onChange={(e) => setTeams(Number(e.target.value))}>
            {[1, 2, 3, 4, 5, 6].map((n) => <option key={n}>{n}</option>)}
          </select>
        </label>
      </div>
      {error && <p className="mt-4 text-danger">{error}</p>}
      {plan && (
        <>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {plan.plan.map((p) => (
              <div key={p.team} className="card p-4">
                <div className="flex items-center justify-between">
                  <span className="label">{t("Team {n}", { n: p.team })}</span>
                  <span className="badge-info">{t(p.shift)} · {p.window}</span>
                </div>
                <div className="mt-1 font-medium">{p.site}</div>
                <div className="text-sm2 text-muted">{p.area} · {t("stay {n} minutes", { n: p.stay_minutes })}{p.note ? ` · ${p.note}` : ""}</div>
              </div>
            ))}
          </div>
          {plan.plan.length === 0 && <p className="subtle mt-4">{t("No patrol sites in this area yet.")}</p>}
          <p className="mt-4 flex items-center gap-1.5 text-xs2 text-muted">
            <EyeOff size={13} /> {t("Confidential. Drawn from {n} sites with a server secret, so it cannot be predicted from outside. Every view is recorded.", { n: plan.sites })}
            <Shuffle size={13} className="ml-1" />
          </p>
        </>
      )}
    </div>
  );
}
