"use client";

import { ArrowLeft, Lock, ScanSearch, Send, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { REPORT_STATUS, reportsApi, type Capture, type ReportDetail } from "@/lib/api";
import { when } from "@/lib/format";

const LEVEL: Record<string, [string, string]> = {
  clear: ["badge-success", "No signs of editing"],
  low: ["badge", "Small signs: usually phone or app processing"],
  medium: ["badge-warning", "Signs of editing"],
  high: ["badge-danger", "Strong signs of editing or an AI-made image"],
  unchecked: ["badge", "Could not be checked"],
};

/** What the in-app recorder captured, as checked by the server. Gallery uploads have none. */
function CaptureCard({ c }: { c: Capture | null }) {
  if (!c) {
    return (
      <div className="card p-4 text-sm2">
        <div className="label">How it was taken</div>
        <span className="text-muted">Picked from the phone&apos;s gallery: the time, place and age are only what the reporter typed.</span>
      </div>
    );
  }
  const row = (ok: boolean | null, label: string, text: string) => (
    <li className="flex gap-2">
      <span className={ok == null ? "badge-info" : ok ? "badge-success" : "badge-warning"} style={{ minWidth: 64, justifyContent: "center" }}>
        {ok == null ? "Unknown" : ok ? "Yes" : "Check"}
      </span>
      <span><span className="font-medium">{label}.</span> <span className="text-muted">{text}</span></span>
    </li>
  );
  const at = (iso: string) => new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "medium" });
  return (
    <div className="card p-4">
      <div className="label">Recorded in the app</div>
      <ul className="mt-1 space-y-2 text-sm2">
        {row(c.sealed, "Unchanged since recording", c.sealed ? "The file's fingerprint matches the one the app made when recording stopped." : "The fingerprint does not match: the file was changed after recording, or sent by something other than the app.")}
        {row(c.clock.status === "unknown" ? null : c.clock.status !== "bad", "Time", c.clock.text)}
        {row(c.gps === "yes" ? c.in_chosen_area !== "no" : null, "Place",
          c.gps === "yes" ? `Phone's GPS at the marked moment, ±${c.accuracy_m ?? "?"} m.${c.in_chosen_area === "no" ? " It is outside the area the reporter chose." : ""}` : "No GPS while recording.")}
        {row(c.marked, "Marked", c.marked ? `The reporter tapped at ${c.moments.map((m) => `${m.t.toFixed(1)} s`).join(", ")}; the frames are from just before.` : "Nothing marked: the frames are spread across the clip.")}
      </ul>
      {c.moments.length > 0 && <p className="mt-2 text-sm2">At {at(c.moments[0].at)} ({c.seconds} s clip).</p>}
      <p className="mt-2 text-xs2 text-muted">{c.note} A modified app could fake these, so weigh them, as with any tip.</p>
    </div>
  );
}

/** Forensic AI's verdict on the original photos. A sign to weigh, never proof on its own. */
function ForensicsCard({ f }: { f: ReportDetail["forensics"] }) {
  if (!f) return <div className="card p-4 text-sm2"><div className="label">Photo check</div><span className="text-muted">Running…</span></div>;
  if (f.status !== "done") {
    const why = f.reason === "video" ? "Videos are not checked yet." : f.reason === "not_connected" ? "Forensic AI is not connected." : "The check failed for this report.";
    return <div className="card p-4 text-sm2"><div className="label">Photo check</div><span className="text-muted">{why} Look closely at the frames yourself.</span></div>;
  }
  const [badge, text] = LEVEL[f.level ?? "unchecked"] ?? LEVEL.unchecked;
  const found = (f.photos ?? []).flatMap((p, i) => p.found.map((x) => ({ ...x, photo: i + 1 })));
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between gap-2">
        <div className="label">Photo check (Forensic AI)</div>
        <span className={badge}>{text}</span>
      </div>
      {found.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-sm2">
          {found.map((x, i) => <li key={i}>Photo {x.photo}: {x.title}</li>)}
        </ul>
      )}
      <p className="mt-2 text-xs2 text-muted">
        Checked on the original upload, which is not kept. Phones and WhatsApp also re-save photos, so treat this as a
        sign to weigh. If you agree it looks edited, close the report with "Photo looks edited or AI-made".
      </p>
    </div>
  );
}

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const { officer } = useOfficer();
  const [r, setR] = useState<ReportDetail | null>(null);
  const [plate, setPlate] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => reportsApi.get(id).then((d) => { setR(d); setPlate((p) => p || d.plate || ""); }, (e) => setError(e.message)), [id]);
  useEffect(() => { load(); }, [load]);

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  if (!r) return <p className={error ? "text-danger" : "subtle"}>{error ?? "Loading…"}</p>;
  const open = r.status === "submitted" && officer.role !== "admin";
  const v = r.vehicle;

  return (
    <div className="animate-fade max-w-6xl">
      <Link href="/reports" className="inline-flex items-center gap-1.5 text-sm2 text-muted"><ArrowLeft size={14} /> Citizen reports</Link>
      <div className="mt-2 flex items-center gap-3">
        <h1 className="h-page mono">{r.reference}</h1>
        <span className="badge-info">{REPORT_STATUS[r.status]}</span>
      </div>
      <p className="subtle mt-1">{r.offence.label} ({r.offence.label_hi}) · {r.place} · seen {when(r.observed_at)} IST · sent {when(r.created_at)}</p>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          {r.frames.map((f, i) => (
            <div key={f.id} className="card p-3">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={reportsApi.frameUrl(r.id, f.id)} alt={`Frame ${i + 1}`} className="block w-full rounded-md" />
              <div className="mt-2 flex justify-between text-xs2 text-muted">
                <span>{r.media_kind === "video" ? `Video frame ${i + 1}` : `Photo ${i + 1}`} · {f.faces_blurred} face{f.faces_blurred === 1 ? "" : "s"} blurred</span>
                <span className="mono">{f.sha256.slice(0, 16)}…</span>
              </div>
            </div>
          ))}
          <p className="flex items-center gap-1.5 text-xs2 text-muted"><ShieldCheck size={13} style={{ color: "var(--jade)" }} /> The original upload is not kept, only these blurred frames and its fingerprint.</p>
        </div>

        <div className="space-y-4">
          <CaptureCard c={r.capture} />
          {!r.capture && <ForensicsCard f={r.forensics} />}
          <div className="card p-4">
            <div className="label">Number plate</div>
            {open ? (
              <form onSubmit={(e) => { e.preventDefault(); act(() => reportsApi.plate(r.id, plate)); }} className="flex gap-2">
                <input className="input mono uppercase" value={plate} onChange={(e) => setPlate(e.target.value)} maxLength={14} aria-label="Number plate" />
                <button className="btn-secondary shrink-0" disabled={busy || plate.trim().length < 6}><ScanSearch size={15} /> Check</button>
              </form>
            ) : (
              <div className="mono font-medium">{r.plate ?? "—"}</div>
            )}
            {v && (
              <div className="mt-3 rounded-md p-3 text-sm2" style={{ background: "var(--raised)", border: "1px solid var(--border)" }}>
                <div className="font-medium">{v.colour} {v.maker} {v.model}</div>
                <div className="text-muted">{v["class"]} · {v.rto}</div>
                <div className="mt-2 flex items-center gap-1.5 text-xs2 text-muted"><Lock size={12} /> Owner details are not shown.</div>
              </div>
            )}
          </div>

          {open && (
            <div className="card p-4">
              <div className="label">Decision</div>
              <button className="btn-primary w-full" disabled={busy || !v} onClick={() => act(() => reportsApi.decide(r.id, "warn"))}>
                <Send size={15} /> Prepare a warning to the owner
              </button>
              {!v && <p className="mt-1 text-xs2 text-muted">Check the plate first.</p>}
              {r.challan?.turned_on && (
                <div className="mt-3">
                  <button className="btn-secondary w-full" disabled={busy || r.challan!.problems.length > 0}
                    onClick={() => act(() => reportsApi.decide(r.id, "challan"))}>
                    <ShieldCheck size={15} /> Send for a challan
                  </button>
                  {r.challan!.problems.length > 0 ? (
                    <ul className="mt-1 list-disc pl-5 text-xs2 text-muted">{r.challan!.problems.map((p) => <li key={p}>{p}</li>)}</ul>
                  ) : (
                    <p className="mt-1 text-xs2 text-muted">Makes a case that a different officer decides, with the same checks as a camera case.</p>
                  )}
                </div>
              )}
              <div className="mt-4 flex gap-2">
                <select className="input" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason">
                  <option value="">Not actionable because…</option>
                  {Object.entries(r.reasons).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
                <button className="btn-secondary shrink-0" disabled={busy || !reason} onClick={() => act(() => reportsApi.decide(r.id, "not_actionable", reason))}>Close</button>
              </div>
            </div>
          )}
          {error && <p className="text-sm2 text-danger" role="alert">{error}</p>}

          {r.decided_by && (
            <div className="card p-4 text-sm2">
              <div className="label">Outcome</div>
              {r.status === "warning_prepared" ? "Warning prepared" : r.status === "sent_for_challan" ? "Sent for a challan" : `Not actionable: ${r.reasons[r.reason_code ?? ""] ?? r.reason_code}`} by {r.decided_by} on {when(r.decided_at!)} IST
              {r.challan?.case && (
                <div className="mt-2"><Link className="link" href={`/cases/${r.challan!.case!.id}`}>Case {r.challan!.case!.number}</Link>: a different officer decides it.</div>
              )}
              {r.warning && (
                <>
                  <div className="label mt-3">Message to the owner ({r.warning.number})</div>
                  <p className="rounded-md p-3 text-sm2" style={{ background: "var(--raised)" }}>{r.warning.text}</p>
                  <p className="mt-1 text-xs2 text-muted">Name and number are filled in only when it is sent, by SMS or WhatsApp through Indicus.</p>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
