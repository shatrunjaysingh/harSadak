"use client";

import { Crosshair, MapPin, Power } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { fleetApi, type Duty, type GpsFix } from "@/lib/api";
import { clockOffset } from "@/lib/recorder";
import { useLang, useT } from "@/lib/i18n";

const SEND_EVERY_MS = 10_000;
const MAX_QUEUE = 4 * 3600;
const MARKS: [string, string, string][] = [
  ["no_helmet", "No helmet", "हेलमेट नहीं"],
  ["triple_riding", "Triple riding", "तीन सवारी"],
  ["wrong_side", "Wrong side", "गलत दिशा"],
  ["red_light", "Red light", "लाल बत्ती"],
  ["no_seatbelt", "No seatbelt", "सीट बेल्ट नहीं"],
  ["phone_use", "Phone", "मोबाइल"],
  ["no_parking", "No parking", "नो पार्किंग"],
  ["other", "Other", "अन्य"],
];

/**
 * The crew's phone, on duty. Start a shift with a vehicle (or a body camera), go where
 * today's plan sends you, keep this screen open: it sends the vehicle's position for its
 * cameras and lets you mark what you see, which is how we measure what the cameras miss.
 * The crew never sees cases, owners or plates.
 */
export default function DutyPage() {
  const [duty, setDuty] = useState<Duty | null | undefined>(undefined);
  const [vehicles, setVehicles] = useState<{ id: string; registration: string; name: string }[]>([]);
  const [vehicle, setVehicle] = useState("");
  const [onFoot, setOnFoot] = useState(false);
  const [bodycam, setBodycam] = useState("");
  const [offset, setOffset] = useState<number | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [last, setLast] = useState<GpsFix | null>(null);
  const [sent, setSent] = useState(0);
  const [queued, setQueued] = useState(0);
  const [flash, setFlash] = useState<string | null>(null);
  const queue = useRef<GpsFix[]>([]);
  const markQueue = useRef<{ at: string; violation: string; lat?: number; lon?: number }[]>([]);
  const t = useT();
  const lang = useLang();

  const load = useCallback(() => {
    fleetApi.duty().then(setDuty, (e) => setProblem(e.message));
    fleetApi.dutyVehicles().then((v) => { setVehicles(v); if (v.length === 1) setVehicle(v[0].id); }, () => {});
  }, []);
  useEffect(() => { load(); clockOffset().then(setOffset); }, [load]);

  // On duty: position every second, sent every 10 s (for the vehicle, or on foot for the body
  // camera being worn); marks kept until the network takes them.
  useEffect(() => {
    if (!duty) return;
    let lock: WakeLockSentinel | null = null;
    navigator.wakeLock?.request("screen").then((l) => { lock = l; }, () => {});
    const watch = "geolocation" in navigator ? navigator.geolocation.watchPosition(
      (p) => {
        const fix: GpsFix = {
          at: new Date(p.timestamp - (offset ?? 0)).toISOString(), lat: p.coords.latitude, lon: p.coords.longitude,
          accuracy_m: p.coords.accuracy, speed_kmh: p.coords.speed != null ? p.coords.speed * 3.6 : null,
          heading_deg: p.coords.heading != null && !Number.isNaN(p.coords.heading) ? p.coords.heading : null,
        };
        setLast(fix);
        if (duty.vehicle || duty.bodycam_id) {
          queue.current.push(fix);
          if (queue.current.length > MAX_QUEUE) queue.current.splice(0, queue.current.length - MAX_QUEUE);
          setQueued(queue.current.length);
        }
      },
      (e) => setProblem(t(e.code === e.PERMISSION_DENIED ? "Location is not allowed. Allow it for this site in the browser settings." : "No GPS signal yet.")),
      { enableHighAccuracy: true, maximumAge: 0, timeout: 15_000 },
    ) : null;
    const send = setInterval(async () => {
      const batch = queue.current.slice(0, 600);
      if (batch.length && (duty.vehicle || duty.bodycam_id)) {
        try {
          const r = await fleetApi.gps(batch);
          queue.current.splice(0, batch.length);
          setSent((n) => n + r.stored);
          setQueued(queue.current.length);
          setProblem(null);
        } catch { /* no network: try again */ }
      }
      while (markQueue.current.length) {
        try {
          const r = await fleetApi.mark(markQueue.current[0]);
          markQueue.current.shift();
          setDuty((d) => (d ? { ...d, marks: r.marks } : d));
        } catch { break; }
      }
    }, SEND_EVERY_MS);
    return () => { if (watch != null) navigator.geolocation.clearWatch(watch); clearInterval(send); lock?.release().catch(() => {}); };
  }, [duty?.id, duty?.vehicle, offset]); // eslint-disable-line react-hooks/exhaustive-deps

  async function start() {
    setBusy(true);
    setProblem(null);
    try {
      setDuty(await fleetApi.start(onFoot ? { bodycam_id: bodycam, clock_offset_ms: offset ?? null } : { vehicle_id: vehicle, clock_offset_ms: offset ?? null }));
    } catch (e) {
      setProblem(e instanceof Error ? e.message : t("Could not start."));
    } finally {
      setBusy(false);
    }
  }

  async function end() {
    setBusy(true);
    try {
      await fleetApi.end();
      queue.current = [];
      setDuty(null);
      setSent(0);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : t("Could not end the shift."));
    } finally {
      setBusy(false);
    }
  }

  function mark(violation: string, label: string) {
    const m = { at: new Date(Date.now() - (offset ?? 0)).toISOString(), violation,
      ...(last ? { lat: last.lat, lon: last.lon } : {}) };
    navigator.vibrate?.(60);
    setFlash(label);
    setTimeout(() => setFlash(null), 1200);
    // Sent now; kept for the 10-second retry only if the network is down.
    fleetApi.mark(m).then((r) => setDuty((d) => (d ? { ...d, marks: r.marks } : d)), () => { markQueue.current.push(m); });
  }

  const clockText = offset === undefined ? t("Checking the phone's clock…") : offset === null ? t("Phone clock not checked (no network).")
    : Math.abs(offset) <= 2000 ? t("Phone clock is right.")
    : t(offset > 0 ? "Phone clock is {s} s fast: corrected." : "Phone clock is {s} s slow: corrected.", { s: Math.round(Math.abs(offset) / 1000) });
  const good = last && (last.accuracy_m ?? 99) <= 30;

  if (duty === undefined) return <div className="subtle">{t("Loading…")}</div>;

  if (!duty) {
    return (
      <div className="animate-fade max-w-md">
        <h1 className="h-page">{t("Go on duty")}</h1>
        <p className="subtle mt-1">{t("Plug the phone in and keep this screen open for the whole shift.")}</p>
        <div className="card mt-5 space-y-4 p-4">
          <div className="flex gap-2">
            <button className={!onFoot ? "btn-primary flex-1" : "btn-secondary flex-1"} onClick={() => setOnFoot(false)}>{t("Patrol vehicle")}</button>
            <button className={onFoot ? "btn-primary flex-1" : "btn-secondary flex-1"} onClick={() => setOnFoot(true)}>{t("On foot, body camera")}</button>
          </div>
          {onFoot ? (
            <div>
              <label className="label" htmlFor="bc">{t("Body camera number")}</label>
              <input id="bc" className="input mono" value={bodycam} onChange={(e) => setBodycam(e.target.value)} maxLength={64} placeholder={t("e.g. {x}", { x: "BWC-0142" })} />
            </div>
          ) : (
            <div>
              <label className="label" htmlFor="v">{t("Vehicle")}</label>
              <select id="v" className="input" value={vehicle} onChange={(e) => setVehicle(e.target.value)}>
                <option value="">{t(vehicles.length ? "Choose…" : "No vehicles in your area")}</option>
                {vehicles.map((v) => <option key={v.id} value={v.id}>{v.registration} · {v.name}</option>)}
              </select>
            </div>
          )}
          <p className="text-sm2 text-muted">{clockText}</p>
          <button className="btn-primary w-full" disabled={busy || (onFoot ? !bodycam.trim() : !vehicle)} onClick={start}>
            <Power size={16} /> {t(busy ? "Starting…" : "Start shift")}
          </button>
          {problem && <p className="text-sm2 text-danger" role="alert">{problem}</p>}
        </div>
      </div>
    );
  }

  const a = duty.assignment;
  return (
    <div className="animate-fade max-w-md space-y-4">
      <div>
        <h1 className="h-page">{t("On duty")}</h1>
        <p className="subtle mt-1">
          {duty.vehicle ? `${duty.vehicle.registration} · ${duty.vehicle.name}` : t("On foot · body camera {id}", { id: duty.bodycam_id ?? "" })}
          {` · ${t("since")} `}{new Date(duty.started_at).toLocaleTimeString("en-IN", { timeStyle: "short" })}
        </p>
      </div>

      {a ? (
        <div className="card p-4">
          <div className="label">{t("Today's posting")}</div>
          <div className="text-lg font-semibold">{a.site}</div>
          <p className="text-sm2">{t(a.shift)}, {a.window} · {t("stay {n} minutes", { n: a.stay_minutes })}</p>
          {a.note && <p className="mt-1 text-sm2 text-muted">{a.note}</p>}
          {a.lat != null && a.lon != null && (
            <a className="btn-secondary mt-3 w-full" href={`geo:${a.lat},${a.lon}?q=${a.lat},${a.lon}`}><MapPin size={15} /> {t("Open in the phone's map")}</a>
          )}
          <p className="mt-2 text-xs2 text-muted">{t("Confidential. Do not share where you are posted.")}</p>
        </div>
      ) : (
        <div className="card p-4 text-sm2 text-muted">{t("No posting from today's plan. Follow your supervisor's instructions.")}</div>
      )}

      <div className="card p-4">
        <div className="label">{t("I see a violation")}</div>
        <div className="grid grid-cols-2 gap-2">
          {MARKS.map(([k, label, hi]) => (
            <button key={k} onClick={() => mark(k, lang === "hi" ? hi : label)} className="flex h-20 flex-col items-center justify-center rounded-lg font-semibold"
              style={{ background: "var(--accent-soft, #fff4e5)", border: "1px solid var(--accent)" }}>
              <span className="flex items-center gap-1.5"><Crosshair size={16} /> {lang === "hi" ? hi : label}</span>
              <span className="text-xs2 font-normal text-muted">{lang === "hi" ? label : hi}</span>
            </button>
          ))}
        </div>
        <p className="mt-2 text-sm2" role="status">
          {flash ? <span style={{ color: "var(--jade)" }}>{t("Marked:")} {flash}</span> : t("{n} marked this shift", { n: duty.marks })}
        </p>
        <p className="mt-1 text-xs2 text-muted">
          {t("Tap when you see one. Do not stop the vehicle. Marks are compared with what the cameras found, to make them better; a mark is never a fine.")}
        </p>
      </div>

      <div className="card space-y-1 p-4 text-sm2">
        <div className="flex items-center gap-2">
          <span className={good ? "badge-success" : "badge-warning"}>{t(!last ? "Waiting for GPS" : good ? "GPS good" : "GPS weak")}</span>
          {last && <span className="text-muted">±{Math.round(last.accuracy_m ?? 0)} m{last.speed_kmh != null && ` · ${Math.round(last.speed_kmh)} km/h`}</span>}
        </div>
        {(duty.vehicle || duty.bodycam_id) && <div className="text-muted">{t("Position sent {n}", { n: sent })}{queued > 0 && ` · ${t("{n} waiting for the network", { n: queued })}`}</div>}
        <div className="text-muted">{clockText}</div>
        {!good && last && duty.vehicle && <p className="text-xs2 text-muted">{t("The cameras' evidence needs the vehicle within 30 m. Keep the phone on the dashboard where it sees the sky.")}</p>}
        {problem && <p className="text-danger" role="alert">{problem}</p>}
      </div>

      <ClockCode />

      <button className="btn-secondary w-full" onClick={end} disabled={busy}><Power size={16} /> {t("End shift")}</button>
    </div>
  );
}

/** A signed time code for the body camera or dashcam to film: its clock is then known to within a second. */
function ClockCode() {
  const [open, setOpen] = useState(false);
  const [n, setN] = useState(0);
  const tr = useT();
  useEffect(() => {
    if (!open) return;
    const t = setInterval(() => setN((x) => x + 1), 500);
    return () => clearInterval(t);
  }, [open]);
  if (!open) {
    return (
      <div className="card p-4 text-sm2">
        <div className="label">{tr("Camera clock")}</div>
        <p className="text-muted">{tr("At the start of the shift, film this code with the body camera or dashcam for 5 seconds. The camera's clock is then known to within a second.")}</p>
        <button className="btn-secondary mt-2 w-full" onClick={() => setOpen(true)}>{tr("Show the time code")}</button>
      </div>
    );
  }
  return (
    <div className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-4 bg-white p-6" onClick={() => setOpen(false)}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`/api/v1/fleet/duty/time-code?n=${n}`} alt={tr("Time code for the camera to film")} className="w-full max-w-sm" style={{ imageRendering: "pixelated" }} />
      <p className="text-center text-sm2">{tr("Point the camera at this for 5 seconds, close enough that the code fills a quarter of its picture.")}</p>
      <p className="text-xs2 text-muted">{tr("Tap anywhere to close.")}</p>
    </div>
  );
}
