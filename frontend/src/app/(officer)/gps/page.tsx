"use client";

import { useEffect, useRef, useState } from "react";
import { adminApi, type CameraRow, type GpsFix } from "@/lib/api";

const SEND_EVERY_MS = 10_000;
const MAX_QUEUE = 4 * 3600; // about four hours of readings if the network is down

/**
 * The phone in a patrol vehicle: while its camera records, this sends the vehicle's
 * position every second so each frame can be located for the challan. Readings are
 * held in memory (never stored on the phone) until the network takes them.
 */
export default function GpsPage() {
  const [cams, setCams] = useState<CameraRow[] | null>(null);
  const [cam, setCam] = useState("");
  const [on, setOn] = useState(false);
  const [last, setLast] = useState<GpsFix | null>(null);
  const [sent, setSent] = useState(0);
  const [queued, setQueued] = useState(0);
  const [problem, setProblem] = useState<string | null>(null);
  const queue = useRef<GpsFix[]>([]);

  useEffect(() => {
    adminApi.cameras().then((all) => {
      const mobile = all.filter((c) => c.mobile);
      setCams(mobile);
      if (mobile.length === 1) setCam(mobile[0].id);
    }, (e) => setProblem(e.message));
  }, []);

  useEffect(() => {
    if (!on || !cam) return;
    if (!("geolocation" in navigator)) { setProblem("This browser cannot read the GPS."); setOn(false); return; }
    let lock: WakeLockSentinel | null = null;
    // The screen must stay on, or the phone stops reading the GPS.
    navigator.wakeLock?.request("screen").then((l) => { lock = l; }, () => {});
    const watch = navigator.geolocation.watchPosition(
      (p) => {
        const fix: GpsFix = {
          at: new Date(p.timestamp).toISOString(), lat: p.coords.latitude, lon: p.coords.longitude,
          accuracy_m: p.coords.accuracy, speed_kmh: p.coords.speed != null ? p.coords.speed * 3.6 : null,
          heading_deg: p.coords.heading != null && !Number.isNaN(p.coords.heading) ? p.coords.heading : null,
        };
        setLast(fix);
        queue.current.push(fix);
        if (queue.current.length > MAX_QUEUE) queue.current.splice(0, queue.current.length - MAX_QUEUE);
        setQueued(queue.current.length);
        setProblem(null);
      },
      (e) => setProblem(e.code === e.PERMISSION_DENIED ? "Location is not allowed. Allow it for this site in the browser settings." : "No GPS signal yet."),
      { enableHighAccuracy: true, maximumAge: 0, timeout: 15_000 },
    );
    const send = setInterval(async () => {
      const batch = queue.current.slice(0, 600);
      if (!batch.length) return;
      try {
        const r = await adminApi.sendGps(cam, batch);
        queue.current.splice(0, batch.length);
        setSent((n) => n + r.stored);
        setQueued(queue.current.length);
      } catch {
        /* no network: keep them, try again in 10 s */
      }
    }, SEND_EVERY_MS);
    return () => { navigator.geolocation.clearWatch(watch); clearInterval(send); lock?.release().catch(() => {}); };
  }, [on, cam]);

  const age = last ? (Date.now() - new Date(last.at).getTime()) / 1000 : null;
  const good = last && (last.accuracy_m ?? 99) <= 30;

  return (
    <div className="animate-fade max-w-md">
      <h1 className="h-page">Vehicle GPS</h1>
      <p className="subtle mt-1">Use the phone that rides in the patrol vehicle. Start this when the camera starts recording and keep the screen on; plug the phone in.</p>
      <div className="card mt-5 space-y-4 p-4">
        <div>
          <label className="label" htmlFor="cam">Vehicle camera</label>
          <select id="cam" className="input" value={cam} disabled={on} onChange={(e) => setCam(e.target.value)}>
            <option value="">{cams === null ? "Loading…" : cams.length ? "Choose…" : "No vehicle cameras in your area"}</option>
            {cams?.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.id})</option>)}
          </select>
        </div>
        <button className={on ? "btn-secondary w-full" : "btn-primary w-full"} disabled={!cam} onClick={() => setOn(!on)}>
          {on ? "Stop" : "Start sending position"}
        </button>
        {on && (
          <div className="space-y-1 text-sm2">
            <div className="flex items-center gap-2">
              <span className={good ? "badge-success" : "badge-warning"}>{!last ? "Waiting for GPS" : good ? "Good fix" : "Weak fix"}</span>
              {last && <span className="text-muted">±{Math.round(last.accuracy_m ?? 0)} m{last.speed_kmh != null && ` · ${Math.round(last.speed_kmh)} km/h`}{age != null && age > 5 && ` · ${Math.round(age)} s old`}</span>}
            </div>
            <div className="text-muted">Sent {sent}{queued > 0 && ` · ${queued} waiting for the network`}</div>
            {!good && last && <p className="text-xs2 text-muted">A challan needs the vehicle located within 30 m. Keep the phone where it sees the sky (on the dashboard).</p>}
          </div>
        )}
        {problem && <p className="text-sm2 text-danger" role="alert">{problem}</p>}
      </div>
      <p className="mt-3 text-xs2 text-muted">The position is used only to place the camera&apos;s evidence. Raw readings are deleted after 30 days; a case keeps only the position of its own frames.</p>
    </div>
  );
}
