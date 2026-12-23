"use client";

import { ArrowLeft, Check, FileText, Lock, ScanSearch, ShieldCheck, X, Copy } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { EvidenceFrame } from "@/components/EvidenceFrame";
import { useOfficer } from "@/components/OfficerShell";
import { STATUS_LABEL, VIOLATION_LABEL, api, can, challanUrl, reportsApi, type CaseDetail } from "@/lib/api";
import { BAND_BADGE, STATUS_BADGE, when } from "@/lib/format";
import { useLang, useT } from "@/lib/i18n";

const OPEN = new Set(["needs_plate", "ready_for_review", "more_evidence"]);

const ACTION: Record<string, string> = {
  "case.ai_checked": "AI second look",
  "case.reopened": "Reopened after AI clearing",
  "case.created": "Case created from a detection",
  "case.detection_added": "Another frame added",
  "case.plate_checked": "Plate checked against the registry",
  "evidence.viewed": "Evidence opened",
  "case.opened": "Case opened",
  "appeal.statement_read": "Owner's appeal read",
  "case.approve": "Approved",
  "case.reject": "Rejected",
  "case.more_evidence": "More evidence asked for",
  "challan.generated": "Challan prepared",
};

export default function CasePage() {
  const { id } = useParams<{ id: string }>();
  const { officer } = useOfficer();
  const [c, setC] = useState<CaseDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const t = useT();
  const lang = useLang();

  const load = useCallback(() => api.case(id).then(setC, (e) => setError(e.message)), [id]);
  useEffect(() => {
    load();
    api.reference().then((r) => setReasons(r.reject_reasons), () => {});
  }, [load]);

  if (error) return <p className="text-danger">{error}</p>;
  if (!c) return <p className="subtle">{t("Loading…")}</p>;

  // The permission, not the role name: administrators, state administrators, auditors and
  // viewers read cases; only reviewers and supervisors decide them (the server enforces it).
  const canDecide = OPEN.has(c.status) && can(officer, "case:decide");

  return (
    <div className="animate-fade max-w-6xl">
      <Link href="/cases" className="inline-flex items-center gap-1.5 text-sm2 text-muted">
        <ArrowLeft size={14} /> {t("Cases")}
      </Link>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <h1 className="h-page mono">{c.number}</h1>
        <span className={STATUS_BADGE[c.status] ?? "badge"}>{t(STATUS_LABEL[c.status] ?? c.status)}</span>
        <span className={BAND_BADGE[c.confidence_band]}>{t("{band} confidence", { band: t(c.confidence_band) })} · {Math.round(c.confidence * 100)}%</span>
      </div>
      <p className="subtle mt-1">
        {lang === "hi" ? c.offence.label_hi : `${VIOLATION_LABEL[c.violation] ?? c.violation} (${c.offence.label_hi})`} · {c.camera.place} · {when(c.observed_at, lang)} IST
      </p>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          {c.detections.map((d, i) => (
            <div key={d.id} className="card p-3">
              {c.purged_at ? (
                <div className="flex aspect-video items-center justify-center rounded bg-black/80 p-6 text-center text-sm2 text-white/80">
                  {t("Frame removed on {date} under the state's retention rules. Its fingerprint below is kept.", { date: when(c.purged_at, lang) })}
                </div>
              ) : <EvidenceFrame frameId={d.frame.id} boxes={d.boxes} />}
              <div className="mt-2 flex flex-wrap justify-between gap-2 text-xs2 text-muted">
                <span>{t("Frame {n} of {total}", { n: i + 1, total: c.detections.length })} · {Math.round(d.confidence * 100)}% · {t("track")} {d.track_id}</span>
                <span className="mono" title={t("SHA-256 of the stored frame")}>{d.frame.sha256.slice(0, 16)}…</span>
              </div>
            </div>
          ))}
          <p className="flex items-center gap-1.5 text-xs2 text-muted">
            <ShieldCheck size={13} style={{ color: "var(--jade)" }} />
            {t("Faces are blurred before frames are stored. Each frame is checked against its fingerprint when it is opened, and the opening is recorded.")}
          </p>
        </div>

        <div className="space-y-4">
          <div className="card p-4">
            <div className="label">{t("Offence")}</div>
            <div className="font-medium">{lang === "hi" ? c.offence.label_hi : c.offence.label}</div>
            <div className="text-sm2 text-muted">{c.offence.section} · {t("fine")} ₹{c.offence.fine_inr.toLocaleString("en-IN")}</div>
            <div className="label mt-3">{t("Camera")}</div>
            <div className="text-sm2">{c.camera.name} <span className="mono text-muted">({c.camera.id})</span></div>
            <div className="text-xs2 text-muted">{t("Device approval:")} {c.camera.device_approval_ref ?? t("not recorded (demo device)")}</div>
          </div>

          <LocationCard c={c} />
          <TimeCard c={c} />
          <AiCheckCard c={c} editable={canDecide} onDone={load} />
          <PlateCard key={c.ai_check?.status ?? "none"} c={c} editable={canDecide} onDone={load} />
          <Checks c={c} />

          {canDecide ? (
            <DecisionCard c={c} reasons={reasons} onDone={load} />
          ) : (
            <Outcome c={c} reasons={reasons} />
          )}

          <div className="card p-4">
            <div className="label">{t("History")}</div>
            <ol className="mt-1 space-y-1.5 text-sm2">
              {collapse(c.history).map(({ h, times }) => (
                <li key={h.seq} className="flex justify-between gap-3">
                  <span>
                    {ACTION[h.action] ? t(ACTION[h.action]) : h.action}
                    {times > 1 && <span className="text-muted"> ×{times}</span>}
                    {typeof h.detail.officer === "string" && <span className="text-muted"> · {h.detail.officer}</span>}
                  </span>
                  <span className="shrink-0 tabular-nums text-muted">{when(h.at, lang)}</span>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </div>
    </div>
  );
}

/** The same officer opening the case or its evidence several times in a row is one line, with a count. */
function collapse(history: CaseDetail["history"]) {
  const out: { h: CaseDetail["history"][number]; times: number }[] = [];
  for (const h of history) {
    const last = out[out.length - 1];
    if (last && last.h.action === h.action && last.h.detail.officer === h.detail.officer
        && (h.action === "evidence.viewed" || h.action === "case.opened")) last.times += 1;
    else out.push({ h, times: 1 });
  }
  return out;
}

const FLAG: Record<string, string> = {
  insurance_expired: "Insurance had expired on that day",
  puc_expired: "Pollution certificate (PUC) had expired on that day",
};

/** What the registry says about this vehicle beyond this case. Counts only. */
function Checks({ c }: { c: CaseDetail }) {
  const h = c.vehicle_history;
  const t = useT();
  if (!h && c.flags.length === 0) return null;
  return (
    <div className="card p-4">
      <div className="label">{t("Vehicle record")}</div>
      {h && (
        <p className="text-sm2">
          {h.earlier_cases === 0 && h.warnings === 0 ? (
            t("No earlier cases or warnings for this vehicle.")
          ) : (
            <>
              <span className="font-medium">{t("Repeat:")}</span>{" "}
              {t("earlier cases {n} · challans {c} · citizen-report warnings {w} (whole state)", { n: h.earlier_cases, c: h.challans, w: h.warnings })}
            </>
          )}
        </p>
      )}
      {c.flags.map((f) => (
        <p key={f} className="mt-1 text-sm2" style={{ color: "var(--warning)" }}>{FLAG[f] ? t(FLAG[f]) : f}</p>
      ))}
      {c.flags.length > 0 && <p className="mt-1 text-xs2 text-muted">{t("Separate offences. They are not added to this challan.")}</p>}
    </div>
  );
}

function Notice({ caseId }: { caseId: string }) {
  const [n, setN] = useState<{ text: string; source: string } | null>(null);
  const t = useT();
  useEffect(() => {
    reportsApi.notice(caseId).then(setN, () => {});
  }, [caseId]);
  if (!n) return null;
  return (
    <>
      <div className="label mt-4">{t("Message to the owner")}</div>
      <p className="rounded-md p-3 text-sm2" style={{ background: "var(--raised)" }}>{n.text}</p>
      <p className="mt-1 text-xs2 text-muted">
        {n.source === "indicus" ? t("Worded by Indicus.") : t("Standard wording.")} {t("Name and number are filled in only when it is sent. Sending comes in the next phase.")}
      </p>
    </>
  );
}

/** Where it happened, as the challan and the court certificate will state it. */
/** How the time on the evidence was kept: the challan and the court certificate state it. */
function TimeCard({ c }: { c: CaseDetail }) {
  const lang = useLang();
  const t = c.time_source;
  const tr = useT();
  const clockName = tr(t.source === "receiver" ? "receiving computer's clock" : t.source ? "camera's own clock" : "camera software");
  const ok = t.status === "ok" || t.status === "drift";
  return (
    <div className="card p-4" style={t.status === "bad" ? { borderColor: "var(--danger)" } : t.status !== "ok" ? { borderColor: "var(--warning)" } : undefined}>
      <div className="flex items-center justify-between">
        <div className="label">{tr("Time")}</div>
        <span className={t.status === "ok" ? "badge-success" : t.status === "bad" ? "badge-danger" : "badge-warning"}>
          {tr({ ok: "Checked", drift: "Slightly off", unknown: "Not checked", bad: "Wrong clock" }[t.status])}
        </span>
      </div>
      <div className="text-sm2">{when(c.observed_at, lang)}</div>
      {c.recorded_on_duty && (
        <div className="mt-1 text-sm2">
          {tr(c.recorded_on_duty.bodycam_id ? "Worn by" : "Vehicle crewed by")} {c.recorded_on_duty.officer}, {c.recorded_on_duty.designation} ({c.recorded_on_duty.badge_no})
        </div>
      )}
      <div className="mt-1 text-sm2 text-muted">
        {t.source === "camera_checked" && t.status === "ok"
          ? <>{tr("From the camera's own clock, corrected by {s} s using the time code it filmed from the duty phone.", { s: (Math.abs(t.offset_ms ?? 0) / 1000).toFixed(1) })}</>
          : ok && t.offset_ms != null
          ? <>{tr(t.offset_ms > 0 ? "From the {clock}, {off} ahead of {server}." : "From the {clock}, {off} behind {server}.", {
              clock: clockName, server: t.ntp_server ?? "",
              off: Math.abs(t.offset_ms) < 1000 ? `${Math.round(Math.abs(t.offset_ms))} ms` : `${(Math.abs(t.offset_ms) / 1000).toFixed(1)} s` })}</>
          : t.problem}
      </div>
      {t.status === "bad" && <p className="mt-2 text-xs2 text-muted">{tr("A challan needs a time within 30 s of standard time. Reject it or ask for more evidence.")}</p>}
      {t.status === "unknown" && <p className="mt-2 text-xs2 text-muted">{tr("The challan will say the time was not checked against a time server. The owner may dispute it.")}</p>}
    </div>
  );
}

function LocationCard({ c }: { c: CaseDetail }) {
  const l = c.location;
  const t = useT();
  const lang = useLang();
  if (l.status !== "ok") {
    return (
      <div className="card p-4" style={{ borderColor: "var(--warning)" }}>
        <div className="flex items-center justify-between">
          <div className="label">{t("Location")}</div>
          <span className="badge-warning">{t("Uncertain")}</span>
        </div>
        <ul className="mt-1 space-y-0.5 text-sm2">{l.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        <p className="mt-2 text-xs2 text-muted">{t("Without a certain location this cannot become a challan. Reject it or ask for more evidence.")}</p>
      </div>
    );
  }
  const coords = `${l.lat.toFixed(6)}, ${l.lon.toFixed(6)}`;
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <div className="label">{t("Location")}</div>
        <span className="badge-success">{t(l.source === "device_gps" ? "Device GPS" : "Surveyed camera")}</span>
      </div>
      <div className="flex items-center gap-2">
        <span className="mono font-medium">{coords}</span>
        {l.accuracy_m != null && <span className="text-sm2 text-muted">±{Math.round(l.accuracy_m)} m</span>}
        <button className="btn-ghost" onClick={() => navigator.clipboard.writeText(coords)} aria-label={t("Copy coordinates")}><Copy size={13} /></button>
      </div>
      <div className="mt-1 text-sm2 text-muted">
        {l.road && <>{l.road} · </>}
        {l.source === "device_gps"
          ? <>{t("GPS of {device} at {at}", { device: l.device ?? "", at: l.gps_at ? when(l.gps_at, lang) : "?" })}{l.speed_kmh != null && <> · {Math.round(l.speed_kmh)} km/h</>}</>
          : <>{t("Camera {device}, surveyed {at}", { device: l.device ?? "", at: l.surveyed_at ? when(l.surveyed_at, lang) : "?" })}{l.heading_deg != null && <> · {t("facing {deg}°", { deg: Math.round(l.heading_deg) })}</>}</>}
      </div>
      {/* Drawn by our server from the state's own map; the location is never sent to an outside map. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`/api/v1/cases/${c.id}/map.png`} alt={t("Map around {coords}", { coords })} className="mt-3 w-full rounded"
        style={{ border: "1px solid var(--border)" }} />
      {l.backfilled && <p className="mt-1 text-xs2 text-muted">{t("Recorded before the location register: the camera's position was added afterwards.")}</p>}
    </div>
  );
}

/** What the AI second look saw. Advice only: the officer still checks and decides. */
function AiCheckCard({ c, editable, onDone }: { c: CaseDetail; editable: boolean; onDone: () => void }) {
  const ai = c.ai_check;
  const [error, setError] = useState<string | null>(null);
  const t = useT();
  if (!ai) return null;
  if (ai.status !== "done" || !ai.answer) {
    return (
      <div className="card p-4 text-sm2">
        <div className="label">{t("AI second look")}</div>
        <span className="text-muted">
          {t(ai.status === "unavailable" ? "Not connected, so an officer looks at every case." : "The AI could not answer for this case. Judge the frames yourself.")}
        </span>
      </div>
    );
  }
  const a = ai.answer;
  const said = t(ai.outcome === "yes" ? "Sees the violation" : ai.outcome === "no" ? "Does not see the violation" : "Not sure");
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <div className="label">{t("AI second look")}</div>
        <span className={ai.outcome === "yes" ? "badge-warning" : ai.outcome === "no" ? "badge-success" : "badge"}>{said}</span>
      </div>
      <ul className="mt-1 space-y-0.5 text-sm2">
        {a.riders != null && <li>{t("Riders:")} {a.riders}</li>}
        {a.riders_without_helmet != null && <li>{t("Without a helmet:")} {a.riders_without_helmet}</li>}
        {a.wrong_side != null && <li>{t("Going the wrong way:")} {t(a.wrong_side ? "yes" : "no")}</li>}
        <li>{t("Plate:")} {a.plate_readable ? <span className="mono">{a.plate}</span> : <span className="text-muted">{t("not readable")}</span>}</li>
        {a.note && <li className="text-muted">{a.note}</li>}
      </ul>
      {c.status === "ai_cleared" && editable && (
        <div className="mt-3">
          <p className="text-xs2 text-muted">{t("Closed without reaching the queue. If you see a violation in the frames, reopen it.")}</p>
          <button className="btn-secondary mt-2" onClick={async () => {
            try { await api.reopen(c.id); onDone(); } catch (e) { setError(e instanceof Error ? e.message : t("Failed.")); }
          }}>{t("Reopen for review")}</button>
          {error && <p className="mt-1 text-sm2 text-danger">{error}</p>}
        </div>
      )}
      <p className="mt-2 text-xs2 text-muted">{t("Advice only, from a model that can be wrong. Look at the frames and decide yourself.")}</p>
    </div>
  );
}

function PlateCard({ c, editable, onDone }: { c: CaseDetail; editable: boolean; onDone: () => void }) {
  const suggested = c.ai_check?.answer?.plate_readable ? c.ai_check.answer.plate : "";
  const [plate, setPlate] = useState(c.plate ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const v = c.lookup?.vehicle;
  const t = useT();

  async function check(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.setPlate(c.id, plate);
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Could not check the plate."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card p-4">
      <div className="label">{t("Number plate")}</div>
      {editable ? (
        <form onSubmit={check} className="flex gap-2">
          <input
            className="input mono uppercase"
            placeholder="JH01AB1234"
            value={plate}
            onChange={(e) => setPlate(e.target.value)}
            maxLength={14}
            aria-label={t("Number plate as read from the frame")}
          />
          <button className="btn-secondary shrink-0" disabled={busy || plate.trim().length < 6}>
            <ScanSearch size={15} /> {t("Check")}
          </button>
        </form>
      ) : (
        <div className="mono font-medium">{c.plate ?? "—"}</div>
      )}
      {editable && !c.plate && suggested && plate !== suggested && (
        <button className="mt-2 text-sm2" style={{ color: "var(--accent)" }} onClick={() => setPlate(suggested)}>
          {t("Use the AI reading")} <span className="mono">{suggested}</span>{t(", then compare it with the frame")}
        </button>
      )}
      {error && <p className="mt-2 text-sm2 text-danger">{error}</p>}
      {c.plate_source === "vision" && (
        <p className="mt-2 text-xs2 text-muted">{t("Filled in from the camera's read: this camera has proven itself. Compare it with the frame; if it is wrong, type the right one.")}</p>
      )}
      {c.plate_read && c.plate_source !== "vision" && (
        <div className="mt-2 flex items-center gap-2 text-xs2 text-muted">
          {c.plate_read.crop_evidence_id && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={`/api/v1/cases/${c.id}/plate-crop`} alt={t("The camera's crop of the plate")} className="h-8 rounded" />
          )}
          <span>{t("Camera read")} <span className="mono">{c.plate_read.text}</span>
            {c.plate_read.match === true ? ` — ${t("matched yours")}` : c.plate_read.match === false ? ` — ${t("did not match yours")}` : ""}</span>
        </div>
      )}
      {c.lookup && (
        <div className="mt-3 rounded-md p-3 text-sm2" style={{ background: "var(--raised)", border: "1px solid var(--border)" }}>
          {c.lookup.found && v ? (
            <>
              <div className="font-medium">
                {v.colour} {v.maker} {v.model}
              </div>
              <div className="text-muted">
                {v["class"]} · {v.fuel} · {t("registered")} {v.registered} · {v.rto}<br />{t("Insurance to")} {v.insurance_valid_upto} · {t("PUC to")} {v.puc_valid_upto}
              </div>
            </>
          ) : (
            <div className="text-danger">{t("No registration found for {plate}.", { plate: c.lookup.plate })}</div>
          )}
          <div className="mt-2 flex items-center gap-1.5 text-xs2 text-muted">
            <Lock size={12} /> {t("Owner details are encrypted and are not shown here. They are printed only on the approved challan.")}{" "}
            {t("Source:")} {c.lookup.source === "sample" ? t("sample registry (demo)") : c.lookup.source}.
          </div>
        </div>
      )}
    </div>
  );
}

function DecisionCard({ c, reasons, onDone }: { c: CaseDetail; reasons: Record<string, string>; onDone: () => void }) {
  const [match, setMatch] = useState(false);
  const [mode, setMode] = useState<"approve" | "reject" | "more_evidence">("approve");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = c.status === "ready_for_review" && c.lookup?.found;
  const t = useT();

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api.decide(c.id, {
        decision: mode,
        vehicle_match_confirmed: mode === "approve" ? match : undefined,
        reason_code: mode === "reject" ? reason : undefined,
        reason_text: note || undefined,
        // What this officer is looking at. If a new frame arrived meanwhile, the
        // server refuses, so nobody approves evidence they have not seen.
        evidence_seen: c.evidence_hashes,
      });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Could not record the decision."));
    } finally {
      setBusy(false);
    }
  }

  const disabled =
    busy ||
    (mode === "approve" && (!ready || !match)) ||
    (mode === "reject" && (!reason || (reason === "other" && !note.trim()))) ||
    (mode === "more_evidence" && !note.trim());

  return (
    <div className="card p-4">
      <div className="label">{t("Your decision")}</div>
      <div className="seg inline-flex">
        {(["approve", "reject", "more_evidence"] as const).map((m) => (
          <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)} className="filter-chip">
            {t(m === "approve" ? "Approve" : m === "reject" ? "Reject" : "More evidence")}
          </button>
        ))}
      </div>

      {mode === "approve" && (
        <div className="mt-3 space-y-2 text-sm2">
          {!ready && <p className="text-muted">{t("Enter the plate and check it against the registry first.")}</p>}
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={match} onChange={(e) => setMatch(e.target.checked)} disabled={!ready} />
            <span>{t("I have looked at every frame. The vehicle in them matches the registered vehicle, and the violation is visible.")}</span>
          </label>
        </div>
      )}
      {mode === "reject" && (
        <div className="mt-3">
          <select className="input" value={reason} onChange={(e) => setReason(e.target.value)} aria-label={t("Reason")}>
            <option value="">{t("Choose a reason…")}</option>
            {Object.entries(reasons).map(([k, label]) => (
              <option key={k} value={k}>{t(label)}</option>
            ))}
          </select>
        </div>
      )}
      {(mode !== "approve" || note) && (
        <textarea
          className="input mt-3"
          rows={2}
          placeholder={t(mode === "more_evidence" ? "What is missing?" : "Note (required for “Other”)")}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={500}
        />
      )}
      <p className="mt-2 text-xs2 text-muted">{t("Do not write names, phone numbers or addresses in notes.")}</p>

      {error && <p className="mt-2 text-sm2 text-danger" role="alert">{error}</p>}
      <button className="btn-primary mt-3 w-full" disabled={disabled} onClick={submit}>
        {busy ? "…" : mode === "approve" ? (<><Check size={15} /> {t("Approve and prepare challan")}</>) : mode === "reject" ? (<><X size={15} /> {t("Reject")}</>) : t("Ask for more evidence")}
      </button>
    </div>
  );
}

function Outcome({ c, reasons }: { c: CaseDetail; reasons: Record<string, string> }) {
  const d = c.decisions[c.decisions.length - 1];
  const t = useT();
  const lang = useLang();
  return (
    <div className="card p-4">
      <div className="label">{t("Outcome")}</div>
      {d ? (
        <p className="text-sm2">
          <span className="font-medium">{t(d.decision === "approve" ? "Approved" : d.decision === "reject" ? "Rejected" : "More evidence asked")}</span>{" "}
          {t("by {officer} ({badge}) on {date} IST", { officer: d.officer, badge: d.badge_no, date: when(d.decided_at, lang) })}
          {d.reason_code && <> · {reasons[d.reason_code] ? t(reasons[d.reason_code]) : d.reason_code}</>}
        </p>
      ) : (
        <p className="subtle">{t("Waiting for a reviewing officer.")}</p>
      )}
      {c.challan && (
        <a href={challanUrl(c.challan.id)} target="_blank" rel="noopener noreferrer" className="btn-secondary mt-3 w-full">
          <FileText size={15} /> {t("Open challan")} {c.challan.number}{c.challan.demo ? ` (${t("demo")})` : ""}
        </a>
      )}
      {c.challan && <Notice caseId={c.id} />}
    </div>
  );
}
