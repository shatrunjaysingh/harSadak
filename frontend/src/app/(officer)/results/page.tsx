"use client";

import Link from "next/link";
import { CheckCircle2, Clock, Eye, Gauge, HeartPulse, Inbox, type LucideIcon, Repeat2, ScanLine, ShieldAlert, Target, Undo2 } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { STATUS_LABEL, VIOLATION_LABEL, adminApi, api, can, type Accuracy, type Impact, type MarksScore, type PlateScores, type RepeatVehicle, type Results, type Workload } from "@/lib/api";

/** One colour per offence, kept whatever is filtered (the reference categorical order). */
const OFFENCE_TONE: Record<string, string> = {
  no_helmet: "var(--s1)", triple_riding: "var(--s2)", wrong_side: "var(--s3)", red_light: "var(--s8)",
  stop_line: "var(--s4)", no_seatbelt: "var(--s7)", phone_use: "var(--s5)", no_parking: "var(--s6)",
};
/** Where a case stands, grouped: waiting (warm), with the AI (violet), done (green / aqua), turned down (red). */
const STATUS_TONE: [string, string][] = [
  ["ready_for_review", "var(--s1)"], ["needs_plate", "var(--st-warn)"], ["more_evidence", "var(--st-serious)"],
  ["ai_pending", "var(--s7)"], ["challan_issued", "var(--st-good)"], ["approved", "var(--s3)"],
  ["warning_issued", "var(--s3)"], ["rejected", "var(--st-critical)"], ["ai_cleared", "var(--viz-other)"],
];

function Section({ tone, icon: Icon, title, children, className = "" }: {
  tone: string; icon: LucideIcon; title: string; children: React.ReactNode; className?: string;
}) {
  return (
    <section className={`card res-card mt-6 p-4 ${className}`} style={{ "--tone": tone } as React.CSSProperties}>
      <div className="res-head mb-2">
        <span className="chip"><Icon size={16} /></span>
        <h2 className="text-base font-semibold">{title}</h2>
      </div>
      {children}
    </section>
  );
}

function Tile({ tone, icon: Icon, label, value, sub }: { tone: string; icon: LucideIcon; label: string; value: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <div className="res-tile" style={{ "--tone": tone } as React.CSSProperties}>
      <div className="flex items-start justify-between gap-2">
        <div className="label">{label}</div>
        <span className="chip"><Icon size={17} /></span>
      </div>
      <div className="mt-1 text-3xl font-semibold">{value}</div>
      {sub && <div className="mt-1 text-xs2 text-muted">{sub}</div>}
    </div>
  );
}

/** Horizontal bars, each in its entity's colour, labelled with name and count. */
function ToneBars({ data, labels, tone }: { data: Record<string, number>; labels?: Record<string, string>; tone: (k: string) => string }) {
  const rows = Object.entries(data).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...rows.map(([, v]) => v));
  if (rows.length === 0) return <p className="subtle">Nothing yet.</p>;
  return (
    <div className="space-y-2.5">
      {rows.map(([k, v]) => (
        <div key={k} className="grid grid-cols-[11rem_1fr_3rem] items-center gap-3 text-sm2" title={`${labels?.[k] ?? k}: ${v}`}>
          <span className="flex min-w-0 items-center gap-2"><span className="h-2.5 w-2.5 flex-none rounded-full" style={{ background: tone(k) }} /><span className="truncate">{labels?.[k] ?? k}</span></span>
          <span className="h-3 rounded-r" style={{ width: `${Math.max(2, (v / max) * 100)}%`, background: tone(k), borderTopLeftRadius: 2, borderBottomLeftRadius: 2 }} />
          <span className="text-right font-medium tabular-nums">{v}</span>
        </div>
      ))}
    </div>
  );
}

/** Every case in one bar, split by where it stands, with a labelled legend. */
function StatusStack({ data }: { data: Record<string, number> }) {
  const parts = STATUS_TONE.map(([k, c]) => [k, c, data[k] ?? 0] as const).filter(([, , v]) => v > 0);
  const total = parts.reduce((a, [, , v]) => a + v, 0);
  if (!total) return <p className="subtle">Nothing yet.</p>;
  return (
    <>
      <div className="flex h-4 w-full gap-[2px] overflow-hidden rounded">
        {parts.map(([k, c, v]) => <span key={k} title={`${STATUS_LABEL[k] ?? k}: ${v}`} style={{ width: `${(v / total) * 100}%`, background: c, minWidth: 3 }} />)}
      </div>
      <ul className="mt-3 grid gap-x-4 gap-y-1.5 text-sm2 sm:grid-cols-2">
        {parts.map(([k, c, v]) => (
          <li key={k} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 flex-none rounded-sm" style={{ background: c }} />
            <span className="flex-1 truncate">{STATUS_LABEL[k] ?? k}</span>
            <span className="font-medium tabular-nums">{v}</span>
            <span className="w-10 text-right text-xs2 text-muted tabular-nums">{Math.round((v / total) * 100)}%</span>
          </li>
        ))}
      </ul>
      <div className="mt-4 grid grid-cols-3 gap-3">
        <Mini tone="var(--st-warn)" value={(["ready_for_review", "needs_plate", "more_evidence", "ai_pending"] as const).reduce((a, k) => a + (data[k] ?? 0), 0)} label="still open" />
        <Mini tone="var(--st-good)" value={(["challan_issued", "approved", "warning_issued"] as const).reduce((a, k) => a + (data[k] ?? 0), 0)} label="acted on" />
        <Mini tone="var(--st-critical)" value={(["rejected", "ai_cleared"] as const).reduce((a, k) => a + (data[k] ?? 0), 0)} label="turned down or cleared" />
      </div>
    </>
  );
}

/** A figure on a soft tint of its colour. */
function Mini({ tone, value, label }: { tone: string; value: React.ReactNode; label: string }) {
  return (
    <div className="rounded-lg p-3" style={{ background: `color-mix(in srgb, ${tone} 10%, transparent)`, borderLeft: `3px solid ${tone}` }}>
      <div className="text-2xl font-semibold tabular-nums">{value}</div>
      <div className="text-xs2 text-muted">{label}</div>
    </div>
  );
}

/** A share, coloured by how good it is, with the label beside it so colour is never alone. */
function SharePill({ v, n, good = 0.9, ok = 0.8 }: { v: number | null; n?: number; good?: number; ok?: number }) {
  if (v == null) return <span className="text-muted">—</span>;
  const few = n != null && n < 20;
  const tone = few ? "var(--muted)" : v >= good ? "var(--success)" : v >= ok ? "var(--warning)" : "var(--danger)";
  return <span className="res-pill tabular-nums" style={{ "--tone": tone } as React.CSSProperties} title={few ? "Fewer than 20 decided: too few to judge" : undefined}>{Math.round(v * 100)}%</span>;
}

const pct = (v: number | null) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v}%`);

/** Deaths in pilot areas against control areas: the honest measure on the slide. */
function ImpactCard({ impact }: { impact: Impact | null }) {
  return (
    <Section tone="var(--s6)" icon={HeartPulse} title="Lives: pilot areas against control areas (IRAD)">
      {!impact || impact.areas.length === 0 ? (
        <p className="subtle">No pilot or control areas set yet. An administrator sets them under Administration, and loads monthly crash counts from IRAD.</p>
      ) : (
        <>
          <div className="mt-2 grid gap-4 sm:grid-cols-3">
            <Mini tone="var(--s1)" value={pct(impact.pilot_change_pct)} label="deaths per month, pilot areas" />
            <Mini tone="var(--viz-other)" value={pct(impact.control_change_pct)} label="same, control areas" />
            <Mini tone={(impact.difference_pct_points ?? 0) < 0 ? "var(--st-good)" : "var(--st-critical)"} value={impact.difference_pct_points == null ? "—" : `${impact.difference_pct_points} points`} label="difference: what enforcement did" />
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
    </Section>
  );
}

const share = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);

/** Is the system right on real roads? Judged by the officers' own decisions. */
function AccuracyCard({ a }: { a: Accuracy | null }) {
  if (!a) return null;
  const ai = a.ai;
  return (
    <Section tone="var(--s1)" icon={Target} title="Is the system right? (officers' decisions)">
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
                <td className="py-1.5 pr-3"><span className="flex items-center gap-2"><span className="h-2.5 w-2.5 flex-none rounded-full" style={{ background: OFFENCE_TONE[v.violation] ?? "var(--viz-other)" }} />{VIOLATION_LABEL[v.violation] ?? v.label}</span></td><td className="tabular-nums">{v.decided}</td>
                <td className="py-1.5"><SharePill v={v.real_share} n={v.decided} /></td>
                <td className="tabular-nums">{v.wrong}</td><td className="tabular-nums">{share(v.challan_share)}</td>
              </tr>))}</tbody>
          </table>
          <table className="w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted"><th className="py-1.5">Camera</th><th>Kind</th><th>Decided</th><th>Real</th></tr></thead>
            <tbody>{a.by_camera.slice(0, 12).map((c) => (
              <tr key={c.camera_id} style={{ borderTop: "1px solid var(--border)" }}>
                <td className="mono py-1.5">{c.camera_id}</td><td>{c.kind}</td><td className="tabular-nums">{c.decided}</td>
                <td className="py-1.5"><SharePill v={c.real_share} n={c.decided} /></td>
              </tr>))}</tbody>
          </table>
        </div>
      )}
      <div className="label mt-5">AI second look against the officer</div>
      {ai.checked_and_decided === 0 && ai.cleared === 0 ? (
        <p className="text-sm2 text-muted">No cases with an AI second look have been decided yet.</p>
      ) : (
        <div className="mt-1 grid gap-4 sm:grid-cols-4">
          <Mini tone="var(--s1)" value={ai.checked_and_decided ? share(ai.agree / ai.checked_and_decided) : "—"} label={`agreed, of ${ai.checked_and_decided} decided cases`} />
          <Mini tone="var(--s2)" value={ai.ai_yes_officer_no} label="AI saw a violation, officer did not" />
          <Mini tone="var(--s8)" value={ai.ai_no_officer_yes} label="AI missed one the officer approved" />
          <Mini tone="var(--s7)" value={`${ai.cleared_reopened} / ${ai.cleared}`} label="AI clearings an officer reopened (spot checks)" />
        </div>
      )}
    </Section>
  );
}

/** Plate reading camera by camera: hidden and measured until proven. */
function PlatesCard({ p }: { p: PlateScores | null }) {
  if (!p || p.cameras.length === 0) return null;
  return (
    <Section tone="var(--s7)" icon={ScanLine} title="Plate reading, camera by camera">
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
            <td className="py-1.5"><SharePill v={c.share} n={c.checked} good={0.95} ok={0.85} /></td>
            <td><span className={c.trusted ? "badge-success" : "badge"}>{c.trusted ? "Filled in" : c.needed > 0 ? `Measuring: ${c.needed} more checks` : "Hidden: below the line"}</span></td>
          </tr>))}</tbody>
      </table>
    </Section>
  );
}

/** What officers on duty marked, against what their vehicle's or body camera found. */
function MarksCard({ m }: { m: MarksScore | null }) {
  if (!m) return null;
  return (
    <Section tone="var(--s3)" icon={Eye} title={`What the crews saw, against what the cameras found (last ${m.days} days)`}>
      <p className="text-sm2 text-muted">
        Each &quot;I see a violation&quot; mark is matched to a case of the same kind from that shift&apos;s cameras within {m.match_seconds} s.
        A mark with no case is one the cameras missed: look at those cameras&apos; mounting and settings first.
      </p>
      {m.total.marks === 0 && m.total.camera_only === 0 ? <p className="mt-2 text-sm2">No marks yet. Crews mark from the On duty page.</p> : (
        <>
          <div className="mt-3 grid gap-4 sm:grid-cols-4">
            <Mini tone="var(--s3)" value={m.caught_share == null ? "—" : share(m.caught_share)} label={`of ${m.total.marks} marks the cameras also caught`} />
            <Mini tone="var(--s8)" value={m.total.missed} label="seen by the crew, missed by the cameras" />
            <Mini tone="var(--s1)" value={m.total.camera_only} label="found by the cameras only (the crew may not have noticed)" />
            <Mini tone="var(--s4)" value={m.shifts.length} label="shifts with marks or cases" />
          </div>
          <table className="mt-3 w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted"><th className="py-1.5">Violation</th><th>Marks</th><th>Caught</th><th>Missed</th><th>Camera only</th></tr></thead>
            <tbody>{m.by_violation.map((v) => (
              <tr key={v.violation} style={{ borderTop: "1px solid var(--border)" }}>
                <td className="py-1.5 pr-3"><span className="flex items-center gap-2"><span className="h-2.5 w-2.5 flex-none rounded-full" style={{ background: OFFENCE_TONE[v.violation] ?? "var(--viz-other)" }} />{VIOLATION_LABEL[v.violation] ?? v.label}</span></td><td className="tabular-nums">{v.marks}</td>
                <td className="py-1.5"><SharePill v={v.caught_share} n={v.marks} good={0.8} ok={0.6} /></td>
                <td className="tabular-nums">{v.missed}</td><td className="tabular-nums">{v.camera_only}</td>
              </tr>))}</tbody>
          </table>
        </>
      )}
    </Section>
  );
}

const hrs = (h: number | null) => (h == null ? "—" : h < 48 ? `${h} h` : `${Math.round(h / 24)} days`);

function WorkloadCard({ w }: { w: Workload | null }) {
  if (!w) return null;
  return (
    <Section tone="var(--s4)" icon={Inbox} title="The queue, by area">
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
                  <td className="py-1.5 pr-3 tabular-nums">{z.oldest_waiting_hours == null ? "—" : (
                    <span className="res-pill" style={{ "--tone": z.oldest_waiting_hours > 72 ? "var(--danger)" : z.oldest_waiting_hours > 24 ? "var(--warning)" : "var(--success)" } as React.CSSProperties}>
                      {z.oldest_waiting_hours > 72 && <Clock size={11} />}{hrs(z.oldest_waiting_hours)}</span>)}</td>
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
      <p className="mt-2 text-xs2 text-muted">Oldest waiting: green under a day, amber under 3 days, red after. Time to decide: from the camera sending the case to the first officer decision, last 30 days.</p>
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
                      <td className="py-1.5 pr-3 tabular-nums">{o.cancelled_on_appeal_90d ? <span className="res-pill" style={{ "--tone": "var(--danger)" } as React.CSSProperties}>{o.cancelled_on_appeal_90d}</span> : 0}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="mt-2 text-xs2 text-muted">For supervisors only. Approving everything fast is not good work: look at cancellations on appeal too.</p>
        </>
      )}
    </Section>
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
    <Section tone="var(--s8)" icon={Repeat2} title="Repeat offenders">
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
    </Section>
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
      {r && (() => {
        const waiting = (r.by_status.needs_plate ?? 0) + (r.by_status.ready_for_review ?? 0) + (r.by_status.more_evidence ?? 0);
        const issued = r.by_status.challan_issued ?? 0;
        return (
          <>
            <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Tile tone="var(--s1)" icon={Gauge} label="Cases found" value={r.cases.toLocaleString("en-IN")} sub="by cameras, crews and citizens" />
              <Tile tone="var(--st-warn)" icon={Clock} label="Waiting for an officer" value={waiting.toLocaleString("en-IN")}
                sub={`${r.by_status.ready_for_review ?? 0} ready, ${r.by_status.needs_plate ?? 0} need a plate`} />
              <Tile tone="var(--st-good)" icon={CheckCircle2} label="Approved by officers" value={r.approval_rate == null ? "—" : `${Math.round(r.approval_rate * 100)}%`}
                sub={`of decided cases · ${issued} challans issued`} />
              <Tile tone={r.cancelled_on_appeal ? "var(--st-critical)" : "var(--viz-other)"} icon={Undo2} label="Cancelled on appeal" value={r.cancelled_on_appeal}
                sub={r.cancelled_on_appeal ? "look at why: a pattern means a camera or rule to fix" : "none so far"} />
            </div>
            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <Section className="!mt-0" tone="var(--s1)" icon={ShieldAlert} title="By offence">
                <ToneBars data={r.by_violation} labels={VIOLATION_LABEL} tone={(k) => OFFENCE_TONE[k] ?? "var(--viz-other)"} />
              </Section>
              <Section className="!mt-0" tone="var(--st-good)" icon={CheckCircle2} title="Where the cases stand">
                <StatusStack data={r.by_status} />
              </Section>
            </div>
            <Section tone="var(--s2)" icon={Undo2} title="Why officers rejected">
              <ToneBars data={r.reject_reasons} tone={() => "var(--s2)"} />
              <p className="mt-2 text-xs2 text-muted">Many rejections of one kind point at one fix: a camera angle, a rule, a plate model.</p>
            </Section>
          </>
        );
      })()}
      <WorkloadCard w={work} />
      {can(officer, "case:decide") && <RepeatCard key={area} area={area} />}
      <AccuracyCard a={acc} />
      <MarksCard m={marks} />
      <PlatesCard p={plates} />
      <ImpactCard impact={impact} />
    </div>
  );
}
