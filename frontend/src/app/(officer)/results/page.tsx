"use client";

import Link from "next/link";
import { Fragment, useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { STATUS_LABEL, VIOLATION_LABEL, adminApi, api, can, type Accuracy, type Impact, type MarksScore, type PlateScores, type RepeatVehicle, type Results, type Workload } from "@/lib/api";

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

const share = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);

/** Is the system right on real roads? Judged by the officers' own decisions. */
function AccuracyCard({ a }: { a: Accuracy | null }) {
  if (!a) return null;
  const ai = a.ai;
  const shaky = (s: number | null, n: number) => n >= 20 && s != null && s < 0.8;
  return (
    <div className="card mt-6 p-4">
      <div className="label">Is the system right? (officers&apos; decisions)</div>
      <p className="text-sm2 text-muted">
        &quot;Real&quot; means the officer saw the violation, even if the plate could not be read. Below 80% real, reviewers
        waste their time: fix the camera or the rule before adding more cameras.
      </p>
      {a.by_violation.length === 0 ? <p className="mt-2 text-sm2">No decided cases yet.</p> : (
        <div className="mt-3 grid gap-4 lg:grid-cols-2">
          <table className="w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted"><th className="py-1.5">Violation</th><th className="pr-3">Decided</th><th className="pr-3">Real</th><th className="pr-3">Not a violation</th><th>Challan</th></tr></thead>
            <tbody>{a.by_violation.map((v) => (
              <tr key={v.violation} style={{ borderTop: "1px solid var(--border)" }}>
                <td className="py-1.5 pr-3">{VIOLATION_LABEL[v.violation] ?? v.label}</td><td className="tabular-nums">{v.decided}</td>
                <td className="font-medium tabular-nums" style={{ color: shaky(v.real_share, v.decided) ? "var(--danger)" : undefined }}>{share(v.real_share)}</td>
                <td className="tabular-nums">{v.wrong}</td><td className="tabular-nums">{share(v.challan_share)}</td>
              </tr>))}</tbody>
          </table>
          <table className="w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted"><th className="py-1.5">Camera</th><th>Kind</th><th>Decided</th><th>Real</th></tr></thead>
            <tbody>{a.by_camera.slice(0, 12).map((c) => (
              <tr key={c.camera_id} style={{ borderTop: "1px solid var(--border)" }}>
                <td className="mono py-1.5">{c.camera_id}</td><td>{c.kind}</td><td className="tabular-nums">{c.decided}</td>
                <td className="font-medium tabular-nums" style={{ color: shaky(c.real_share, c.decided) ? "var(--danger)" : undefined }}>{share(c.real_share)}</td>
              </tr>))}</tbody>
          </table>
        </div>
      )}
      <div className="label mt-5">AI second look against the officer</div>
      {ai.checked_and_decided === 0 && ai.cleared === 0 ? (
        <p className="text-sm2 text-muted">No cases with an AI second look have been decided yet.</p>
      ) : (
        <div className="mt-1 grid gap-4 sm:grid-cols-4">
          <div><div className="text-2xl font-semibold tabular-nums">{ai.checked_and_decided ? share(ai.agree / ai.checked_and_decided) : "—"}</div><div className="text-xs2 text-muted">agreed, of {ai.checked_and_decided} decided cases</div></div>
          <div><div className="text-2xl font-semibold tabular-nums">{ai.ai_yes_officer_no}</div><div className="text-xs2 text-muted">AI saw a violation, officer did not</div></div>
          <div><div className="text-2xl font-semibold tabular-nums">{ai.ai_no_officer_yes}</div><div className="text-xs2 text-muted">AI missed one the officer approved</div></div>
          <div><div className="text-2xl font-semibold tabular-nums">{ai.cleared_reopened} / {ai.cleared}</div><div className="text-xs2 text-muted">AI clearings an officer reopened (spot checks)</div></div>
        </div>
      )}
    </div>
  );
}

/** Plate reading camera by camera: hidden and measured until proven. */
function PlatesCard({ p }: { p: PlateScores | null }) {
  if (!p || p.cameras.length === 0) return null;
  return (
    <div className="card mt-6 p-4">
      <div className="label">Plate reading, camera by camera</div>
      <p className="text-sm2 text-muted">
        A camera&apos;s reads stay hidden while officers type plates themselves. Once {p.trust_after} checks are at least
        {" "}{Math.round(p.trust_share * 100)}% right, its confident reads are filled in; {Math.round(p.blind_share * 100)}% stay hidden, and
        every read an officer corrects counts as wrong, so a camera that gets worse goes back to hidden by itself.
      </p>
      <table className="mt-3 w-full text-sm2">
        <thead><tr className="text-left text-xs2 text-muted"><th className="py-1.5">Camera</th><th>Reads</th><th>Checked</th><th>Right</th><th>State</th></tr></thead>
        <tbody>{p.cameras.map((c) => (
          <tr key={c.camera_id} style={{ borderTop: "1px solid var(--border)" }}>
            <td className="mono py-1.5">{c.camera_id}</td><td className="tabular-nums">{c.reads}</td><td className="tabular-nums">{c.checked}</td>
            <td className="font-medium tabular-nums">{c.share == null ? "—" : share(c.share)}</td>
            <td><span className={c.trusted ? "badge-success" : "badge"}>{c.trusted ? "Filled in" : c.needed > 0 ? `Measuring: ${c.needed} more checks` : "Hidden: below the line"}</span></td>
          </tr>))}</tbody>
      </table>
    </div>
  );
}

/** What officers on duty marked, against what their vehicle's or body camera found. */
function MarksCard({ m }: { m: MarksScore | null }) {
  if (!m) return null;
  return (
    <div className="card mt-6 p-4">
      <div className="label">What the crews saw, against what the cameras found (last {m.days} days)</div>
      <p className="text-sm2 text-muted">
        Each &quot;I see a violation&quot; mark is matched to a case of the same kind from that shift&apos;s cameras within {m.match_seconds} s.
        A mark with no case is one the cameras missed: look at those cameras&apos; mounting and settings first.
      </p>
      {m.total.marks === 0 && m.total.camera_only === 0 ? <p className="mt-2 text-sm2">No marks yet. Crews mark from the On duty page.</p> : (
        <>
          <div className="mt-3 grid gap-4 sm:grid-cols-4">
            <div><div className="text-2xl font-semibold tabular-nums">{m.caught_share == null ? "—" : share(m.caught_share)}</div><div className="text-xs2 text-muted">of {m.total.marks} marks the cameras also caught</div></div>
            <div><div className="text-2xl font-semibold tabular-nums">{m.total.missed}</div><div className="text-xs2 text-muted">seen by the crew, missed by the cameras</div></div>
            <div><div className="text-2xl font-semibold tabular-nums">{m.total.camera_only}</div><div className="text-xs2 text-muted">found by the cameras only (the crew may not have noticed)</div></div>
            <div><div className="text-2xl font-semibold tabular-nums">{m.shifts.length}</div><div className="text-xs2 text-muted">shifts with marks or cases</div></div>
          </div>
          <table className="mt-3 w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted"><th className="py-1.5">Violation</th><th>Marks</th><th>Caught</th><th>Missed</th><th>Camera only</th></tr></thead>
            <tbody>{m.by_violation.map((v) => (
              <tr key={v.violation} style={{ borderTop: "1px solid var(--border)" }}>
                <td className="py-1.5 pr-3">{VIOLATION_LABEL[v.violation] ?? v.label}</td><td className="tabular-nums">{v.marks}</td>
                <td className="font-medium tabular-nums">{v.caught_share == null ? "—" : share(v.caught_share)}</td>
                <td className="tabular-nums">{v.missed}</td><td className="tabular-nums">{v.camera_only}</td>
              </tr>))}</tbody>
          </table>
        </>
      )}
    </div>
  );
}

const hrs = (h: number | null) => (h == null ? "—" : h < 48 ? `${h} h` : `${Math.round(h / 24)} days`);

function WorkloadCard({ w }: { w: Workload | null }) {
  if (!w) return null;
  return (
    <div className="card mt-6 p-4">
      <div className="label">The queue, by area</div>
      {w.zones.length === 0 ? <p className="subtle">Nothing waiting and nothing decided in the last 30 days.</p> : (
        <div className="overflow-x-auto">
          <table className="mt-2 w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted">
              {["Area", "Waiting", "Oldest waiting", "Decided (7 days)", "Time to decide (median)", "Citizen reports waiting", "Appeals open"].map((h) => <th key={h} className="py-1 pr-3 font-medium">{h}</th>)}
            </tr></thead>
            <tbody>
              {w.zones.map((z) => (
                <tr key={z.area} style={{ borderTop: "1px solid var(--border)" }}>
                  <td className="mono py-1.5 pr-3">{z.area}</td>
                  <td className="py-1.5 pr-3 tabular-nums" title={Object.entries(z.waiting).map(([k, v]) => `${STATUS_LABEL[k] ?? k}: ${v}`).join("\n")}>{z.waiting_total}{z.waiting.ai_pending ? <span className="text-muted"> (+{z.waiting.ai_pending} AI)</span> : null}</td>
                  <td className="py-1.5 pr-3 tabular-nums" style={{ color: (z.oldest_waiting_hours ?? 0) > 72 ? "var(--danger)" : undefined }}>{hrs(z.oldest_waiting_hours)}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{z.decided_7d}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{hrs(z.median_hours_to_decide)}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{z.reports_waiting}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{z.appeals_open}{z.oldest_appeal_hours != null && <span className="text-muted"> (oldest {hrs(z.oldest_appeal_hours)})</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-2 text-xs2 text-muted">Oldest waiting turns red after 3 days. Time to decide: from the camera sending the case to the first officer decision, last 30 days.</p>
      {w.officers && (
        <>
          <div className="label mt-5">Officers (last 30 days)</div>
          {w.officers.length === 0 ? <p className="subtle">No decisions yet.</p> : (
            <div className="overflow-x-auto">
              <table className="mt-2 w-full text-sm2">
                <thead><tr className="text-left text-xs2 text-muted">
                  {["Officer", "Area", "Decided (7 / 30 days)", "Approved", "Rejected", "Time to decide", "Cancelled on appeal (90 days)"].map((h) => <th key={h} className="py-1 pr-3 font-medium">{h}</th>)}
                </tr></thead>
                <tbody>
                  {w.officers.map((o) => (
                    <tr key={o.badge + o.name} style={{ borderTop: "1px solid var(--border)" }}>
                      <td className="py-1.5 pr-3">{o.name} <span className="text-xs2 text-muted">{o.badge}</span></td>
                      <td className="mono py-1.5 pr-3">{o.area}</td>
                      <td className="py-1.5 pr-3 tabular-nums">{o.decided_7d} / {o.decided_30d}</td>
                      <td className="py-1.5 pr-3 tabular-nums">{o.approved}</td>
                      <td className="py-1.5 pr-3 tabular-nums">{o.rejected}</td>
                      <td className="py-1.5 pr-3 tabular-nums">{hrs(o.median_hours_to_decide)}</td>
                      <td className="py-1.5 pr-3 tabular-nums">{o.cancelled_on_appeal_90d}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="mt-2 text-xs2 text-muted">For supervisors only. Approving everything fast is not good work: look at cancellations on appeal too.</p>
        </>
      )}
    </div>
  );
}

function RepeatCard({ area }: { area: string }) {
  const [days, setDays] = useState(90);
  const [atLeast, setAtLeast] = useState(3);
  const [rows, setRows] = useState<RepeatVehicle[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  async function load() {
    setErr(null);
    try { setRows((await adminApi.repeatOffenders(days, atLeast, area || undefined)).vehicles); } catch (e) { setErr((e as Error).message); }
  }
  return (
    <div className="card mt-6 p-4">
      <div className="label">Repeat offenders</div>
      <p className="text-sm2 text-muted">
        Vehicles with several challans or warnings in your area. Vehicle numbers are personal data: opening this list is recorded
        in the audit log. No helmet and triple riding carry licence disqualification; refer the driver to the licensing authority
        yourself if you judge it right. Nothing is referred automatically.
      </p>
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="text-sm2">In the last
          <select className="input mt-1" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[30, 90, 180, 365].map((d) => <option key={d} value={d}>{d} days</option>)}
          </select>
        </label>
        <label className="text-sm2">At least
          <select className="input mt-1" value={atLeast} onChange={(e) => setAtLeast(Number(e.target.value))}>
            {[2, 3, 5, 10].map((n) => <option key={n} value={n}>{n} times</option>)}
          </select>
        </label>
        <button className="btn-primary" onClick={load}>{rows ? "Refresh" : "Show vehicles"}</button>
      </div>
      {err && <p className="mt-2 text-danger">{err}</p>}
      {rows && (rows.length === 0 ? <p className="subtle mt-3">No vehicle reached that count.</p> : (
        <table className="mt-3 w-full text-sm2">
          <thead><tr className="text-left text-xs2 text-muted">
            {["Vehicle", "Times", "Challans", "Warnings", "Unpaid", "Licence offences", "Last"].map((h) => <th key={h} className="py-1 pr-3 font-medium">{h}</th>)}
          </tr></thead>
          <tbody>
            {rows.map((v) => (
              <Fragment key={v.plate}>
                <tr style={{ borderTop: "1px solid var(--border)" }} className="cursor-pointer" onClick={() => setOpen(open === v.plate ? null : v.plate)}>
                  <td className="mono py-1.5 pr-3 font-medium">{v.plate}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{v.total}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{v.challans}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{v.warnings}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{v.unpaid}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{v.disqualifying ? <span className="badge-warning">{v.disqualifying}</span> : 0}</td>
                  <td className="py-1.5 pr-3">{new Date(v.last).toLocaleDateString("en-IN")}</td>
                </tr>
                {open === v.plate && (
                  <tr><td colSpan={7} className="pb-2 text-xs2">
                    {Object.entries(v.by_offence).map(([k, n]) => `${VIOLATION_LABEL[k] ?? k}: ${n}`).join(" · ")}
                    <div className="mt-1 flex flex-wrap gap-2">
                      {v.cases.map((c) => <Link key={c.id} className="mono underline" href={`/cases/${c.id}`}>{c.number}</Link>)}
                    </div>
                  </td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      ))}
    </div>
  );
}

export default function ResultsPage() {
  const { area, officer } = useOfficer();
  const [r, setR] = useState<Results | null>(null);
  const [work, setWork] = useState<Workload | null>(null);
  const [impact, setImpact] = useState<Impact | null>(null);
  const [acc, setAcc] = useState<Accuracy | null>(null);
  const [marks, setMarks] = useState<MarksScore | null>(null);
  const [plates, setPlates] = useState<PlateScores | null>(null);
  useEffect(() => {
    api.results(area || undefined).then(setR, () => setR(null));
    adminApi.accuracy(area || undefined).then(setAcc, () => setAcc(null));
    adminApi.marks(area || undefined).then(setMarks, () => setMarks(null));
    adminApi.plates(area || undefined).then(setPlates, () => setPlates(null));
    adminApi.workload(area || undefined).then(setWork, () => setWork(null));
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
      <WorkloadCard w={work} />
      {can(officer, "case:decide") && <RepeatCard key={area} area={area} />}
      <AccuracyCard a={acc} />
      <MarksCard m={marks} />
      <PlatesCard p={plates} />
      <ImpactCard impact={impact} />
    </div>
  );
}
