"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Wordmark } from "@/components/Logo";
import { publicApi, type Dashboard, type DashboardRow } from "@/lib/api";

type Pub = Extract<Dashboard, { published: true }>;
type Sum = Omit<DashboardRow, "month" | "district" | "offence">;
const ZERO: Sum = { found: 0, rejected: 0, challans: 0, cancelled: 0, paid: 0, fines_inr: 0, paid_inr: 0, appeals: 0, appeals_cancelled: 0, citizen_reports: 0 };

function add(rows: DashboardRow[]): Sum {
  const s = { ...ZERO };
  for (const r of rows) for (const k of Object.keys(ZERO) as (keyof Sum)[]) s[k] += r[k];
  return s;
}
const n = (v: number) => v.toLocaleString("en-IN");
const inr = (v: number) => `₹${v.toLocaleString("en-IN")}`;
const share = (a: number, b: number) => (b ? `${Math.round((a / b) * 100)}%` : "—");
function monthName(m: string) {
  const [y, mo] = m.split("-").map(Number);
  return new Date(Date.UTC(y, mo - 1, 1)).toLocaleDateString("en-IN", { month: "short", year: "numeric", timeZone: "UTC" });
}
function lastMonths(asOf: string, count = 12): string[] {
  const d = new Date(asOf);
  const ist = new Date(d.getTime() + 5.5 * 3600_000);
  const out: string[] = [];
  for (let i = count - 1; i >= 0; i--) {
    const x = new Date(Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth() - i, 1));
    out.push(`${x.getUTCFullYear()}-${String(x.getUTCMonth() + 1).padStart(2, "0")}`);
  }
  return out;
}

/** The public dashboard: what the cameras found and what came of it, by month and district. No login. */
export default function DashboardPage() {
  const [d, setD] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [district, setDistrict] = useState("");
  const [month, setMonth] = useState("");

  useEffect(() => { publicApi.dashboard().then(setD, (e) => setError(e instanceof Error ? e.message : "Could not load.")); }, []);

  return (
    <div className="min-h-screen px-5 py-6">
      <div className="mx-auto max-w-5xl">
        <Link href="/"><Wordmark size={30} /></Link>
        <h1 className="h-page mt-6">Road enforcement: the public record</h1>
        <p className="subtle mt-1">सड़क नियम पालन: सार्वजनिक आँकड़े. What the cameras found each month, what officers did with it, and what was paid.</p>
        {error && <p className="mt-4 text-danger" role="alert">{error}</p>}
        {!d && !error && <p className="subtle mt-6">Loading…</p>}
        {d && !d.published && <div className="card mt-6 p-4"><p>The figures have not been published yet.</p></div>}
        {d && d.published && <Figures d={d} district={district} setDistrict={setDistrict} month={month} setMonth={setMonth} />}
      </div>
    </div>
  );
}

function Figures({ d, district, setDistrict, month, setMonth }: {
  d: Pub; district: string; setDistrict: (v: string) => void; month: string; setMonth: (v: string) => void;
}) {
  const months = useMemo(() => lastMonths(d.as_of), [d.as_of]);
  const shown = month || months[months.length - 1];
  const inArea = d.rows.filter((r) => !district || r.district === district);
  const thisMonth = inArea.filter((r) => r.month === shown);
  const t = add(thisMonth);
  const perMonth = months.map((m) => ({ m, s: add(inArea.filter((r) => r.month === m)) }));
  const max = Math.max(1, ...perMonth.map((x) => x.s.challans));
  const [hover, setHover] = useState<string | null>(null);
  const byOffence = Object.keys(d.offences).map((k) => ({ k, s: add(thisMonth.filter((r) => r.offence === k)) })).filter((x) => x.s.found || x.s.challans);
  const byDistrict = Object.entries(d.districts).map(([p, name]) => ({ p, name, s: add(d.rows.filter((r) => r.district === p && r.month === shown)) }));

  return (
    <>
      {d.demo && <div className="badge-warning mt-4">Demonstration data: not real enforcement</div>}
      {d.note && <p className="mt-3 text-sm2">{d.note}</p>}

      <div className="mt-5 flex flex-wrap items-end gap-3">
        <div>
          <label className="label" htmlFor="dist">District</label>
          <select id="dist" className="input" value={district} onChange={(e) => setDistrict(e.target.value)}>
            <option value="">All of {d.state}</option>
            {Object.entries(d.districts).map(([p, name]) => <option key={p} value={p}>{name}</option>)}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="month">Month</label>
          <select id="month" className="input" value={shown} onChange={(e) => setMonth(e.target.value)}>
            {[...months].reverse().map((m) => <option key={m} value={m}>{monthName(m)}</option>)}
          </select>
        </div>
        <span className="pb-2 text-xs2 text-muted">Updated {new Date(d.as_of).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</span>
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Violations found" value={n(t.found)} sub={`${n(t.rejected)} rejected by officers (${share(t.rejected, t.found)})`} />
        <Tile label="Challans issued" value={n(t.challans)} sub={`${n(t.cancelled)} cancelled on appeal`} />
        <Tile label="Paid" value={n(t.paid)} sub={`${share(t.paid, t.challans - t.cancelled)} of challans standing`} />
        <Tile label="Collected" value={inr(t.paid_inr)} sub={`of ${inr(t.fines_inr)} in fines issued`} />
      </div>

      <div className="card mt-5 p-4">
        <div className="label">Challans issued each month{district ? `: ${d.districts[district]}` : ""}</div>
        <div className="relative mt-3 flex h-44 items-end gap-[2px]" onMouseLeave={() => setHover(null)}>
          {perMonth.map(({ m, s }, i) => (
            <button key={m} type="button" className="group relative flex h-full flex-1 flex-col justify-end"
              onMouseEnter={() => setHover(m)} onFocus={() => setHover(m)} onClick={() => setMonth(m)}
              aria-label={`${monthName(m)}: ${s.challans} challans issued`}>
              <span className="mx-auto w-full max-w-[36px] rounded-t-[4px]"
                style={{ height: `${(s.challans / max) * 100}%`, minHeight: s.challans ? 2 : 0, background: "var(--accent)", opacity: hover && hover !== m ? 0.45 : 1 }} />
              {hover === m && (
                <span className={`card pointer-events-none absolute bottom-full z-10 mb-1 whitespace-nowrap ${i < 2 ? "left-0" : i > perMonth.length - 4 ? "right-0" : "left-1/2 -translate-x-1/2"} px-2 py-1 text-xs2`}>
                  <b>{monthName(m)}</b><br />{n(s.challans)} challans · {n(s.found)} found · {inr(s.paid_inr)} collected
                </span>
              )}
            </button>
          ))}
        </div>
        <div className="mt-1 flex gap-[2px] text-[10px] text-muted">
          {perMonth.map(({ m }) => <span key={m} className="flex-1 text-center">{monthName(m).split(" ")[0]}</span>)}
        </div>
        <div className="mt-1 text-xs2 text-muted">Highest month: {n(max)} challans. Click a month to see it below.</div>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Table title={`By offence, ${monthName(shown)}`} head={["Offence", "Found", "Rejected", "Challans", "Paid"]}
          rows={byOffence.map(({ k, s }) => [d.offences[k].label, n(s.found), n(s.rejected), n(s.challans), n(s.paid)])} />
        <Table title={`By district, ${monthName(shown)}`} head={["District", "Found", "Challans", "Paid", "Collected"]}
          rows={byDistrict.map(({ name, s }) => [name, n(s.found), n(s.challans), n(s.paid), inr(s.paid_inr)])} />
      </div>

      <div className="card mt-5 p-4 text-sm2">
        <div className="label">How these figures are made</div>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          <li><b>Found</b>: cases the cameras sent to an officer that month. Cases the AI second look closed as nothing are not counted.</li>
          <li><b>Rejected</b>: an officer looked and found no violation, or not enough evidence. No challan is ever issued without an officer.</li>
          <li><b>Paid</b> and <b>collected</b>: as NIC e-Challan reports it, for challans issued that month. Payment is made on NIC, never here.</li>
          <li>Citizen reports received: {n(t.citizen_reports)}. Appeals: {n(t.appeals)}, of which {n(t.appeals_cancelled)} cancelled the challan.</li>
          <li>Counts only. No vehicle number, place finer than a district, camera or person is published. <Link className="underline" href="/privacy">Privacy notice</Link>.</li>
        </ul>
      </div>
    </>
  );
}

function Tile({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="card p-4">
      <div className="label">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{value}</div>
      <div className="mt-1 text-xs2 text-muted">{sub}</div>
    </div>
  );
}

function Table({ title, head, rows }: { title: string; head: string[]; rows: string[][] }) {
  return (
    <div className="card overflow-hidden p-0">
      <div className="label px-4 pt-3">{title}</div>
      <table className="w-full text-sm2">
        <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
          {head.map((h, i) => <th key={h} className={`px-4 py-2 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}
        </tr></thead>
        <tbody>
          {rows.length === 0 && <tr><td className="px-4 py-3 text-muted" colSpan={head.length}>Nothing this month.</td></tr>}
          {rows.map((r) => (
            <tr key={r[0]} style={{ borderBottom: "1px solid var(--border)" }}>
              {r.map((c, i) => <td key={i} className={`px-4 py-2 ${i ? "text-right tabular-nums" : ""}`}>{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
