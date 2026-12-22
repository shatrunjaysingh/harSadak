"use client";

import { Circle, Crosshair, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { clockOffset, recordingType, sha256 } from "@/lib/recorder";

export const MAX_SECONDS = 120;

export type Recorded = {
  file: File;
  capture: {
    started_at: string; ended_at: string; clock_offset_ms: number | null; sha256: string;
    marks: { t: number }[]; gps: { t: number; lat: number; lon: number; accuracy_m: number }[];
  };
  /** Where the phone was at the first mark (or the middle), for choosing the area here. */
  spot: { lat: number; lon: number } | null;
};

/**
 * Records video inside the app, so the report carries what a gallery file cannot: the
 * time by a clock checked against the server, where the phone was, the moment the person
 * saw the violation ("Mark"), and a fingerprint made the moment recording stopped. No
 * sound is recorded. The video goes only to the server; nothing is saved on the phone.
 */
export function InAppRecorder({ onDone, onCancel }: { onDone: (r: Recorded) => void; onCancel: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const started = useRef(0);
  const marks = useRef<{ t: number }[]>([]);
  const gps = useRef<Recorded["capture"]["gps"]>([]);
  const offset = useRef<number | null>(null);
  const lastPos = useRef<GeolocationPosition | null>(null);
  const [phase, setPhase] = useState<"starting" | "ready" | "recording" | "sealing">("starting");
  const [elapsed, setElapsed] = useState(0);
  const [marked, setMarked] = useState(0);
  const [fix, setFix] = useState<number | null>(null);
  const [clock, setClock] = useState<string>("Checking the phone's clock…");
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let watch: number | null = null;
    let lock: WakeLockSentinel | null = null;
    const type = recordingType();
    if (!type || !navigator.mediaDevices?.getUserMedia) {
      setProblem("This browser cannot record video here. Use Chrome on Android or Safari on iPhone, or take a photo instead.");
      return;
    }
    navigator.mediaDevices
      .getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 25 } } })
      .then((s) => {
        if (cancelled) { s.getTracks().forEach((t) => t.stop()); return; }
        stream.current = s;
        if (video.current) { video.current.srcObject = s; video.current.play().catch(() => {}); }
        setPhase("ready");
      }, (e) => setProblem(e?.name === "NotAllowedError"
        ? "Camera access was not allowed. Allow it for this site in the browser settings."
        : "Could not open the camera."));
    clockOffset().then((o) => {
      offset.current = o;
      setClock(o == null ? "Clock not checked (no network): the time may be less certain."
        : Math.abs(o) <= 2000 ? "Phone clock is right." : `Phone clock is ${Math.round(Math.abs(o) / 1000)} s ${o > 0 ? "fast" : "slow"}: we correct for it.`);
    });
    if ("geolocation" in navigator) {
      watch = navigator.geolocation.watchPosition((p) => {
        setFix(Math.round(p.coords.accuracy));
        lastPos.current = p;
        if (started.current) {
          gps.current.push({ t: Math.max(0, (p.timestamp - started.current) / 1000), lat: p.coords.latitude,
            lon: p.coords.longitude, accuracy_m: Math.round(p.coords.accuracy) });
        }
      }, () => setFix(null), { enableHighAccuracy: true, maximumAge: 0, timeout: 20_000 });
    }
    navigator.wakeLock?.request("screen").then((l) => { lock = l; }, () => {});
    return () => {
      cancelled = true;
      if (watch != null) navigator.geolocation.clearWatch(watch);
      lock?.release().catch(() => {});
      if (rec.current?.state === "recording") rec.current.stop();
      stream.current?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  useEffect(() => {
    if (phase !== "recording") return;
    const t = setInterval(() => {
      const s = (Date.now() - started.current) / 1000;
      setElapsed(s);
      if (s >= MAX_SECONDS) stop();
    }, 250);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase]);

  function start() {
    if (!stream.current) return;
    const type = recordingType()!;
    chunks.current = [];
    marks.current = [];
    gps.current = [];
    const r = new MediaRecorder(stream.current, { mimeType: type, videoBitsPerSecond: 2_500_000 });
    r.ondataavailable = (e) => { if (e.data.size) chunks.current.push(e.data); };
    r.onstop = finish;
    rec.current = r;
    r.start(1000);
    started.current = Date.now();
    const p = lastPos.current;  // a phone standing still may not report again for a while
    if (p && started.current - p.timestamp < 30_000) {
      gps.current.push({ t: 0, lat: p.coords.latitude, lon: p.coords.longitude, accuracy_m: Math.round(p.coords.accuracy) });
    }
    setMarked(0);
    setElapsed(0);
    setPhase("recording");
  }

  function mark() {
    if (phase !== "recording" || marks.current.length >= 5) return;
    marks.current.push({ t: Math.round((Date.now() - started.current) / 100) / 10 });
    setMarked(marks.current.length);
    navigator.vibrate?.(60);
  }

  function stop() {
    if (rec.current?.state === "recording") {
      setPhase("sealing");
      rec.current.stop();
    }
  }

  async function finish() {
    const ended = Date.now();
    const type = (rec.current?.mimeType || recordingType() || "video/webm").split(";")[0];
    const blob = new Blob(chunks.current, { type });
    stream.current?.getTracks().forEach((t) => t.stop());
    const hash = await sha256(blob);
    const ext = type.includes("mp4") ? "mp4" : "webm";
    const at = marks.current[0]?.t ?? (ended - started.current) / 2000;
    const near = [...gps.current].sort((a, b) => Math.abs(a.t - at) - Math.abs(b.t - at))[0];
    onDone({
      file: new File([blob], `recording.${ext}`, { type }),
      capture: {
        started_at: new Date(started.current).toISOString(), ended_at: new Date(ended).toISOString(),
        clock_offset_ms: offset.current, sha256: hash, marks: marks.current, gps: gps.current,
      },
      spot: near && Math.abs(near.t - at) <= 5 ? { lat: near.lat, lon: near.lon } : null,
    });
  }

  const left = Math.max(0, MAX_SECONDS - elapsed);
  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-black text-white">
      <div className="relative flex-1 overflow-hidden">
        <video ref={video} muted playsInline className="h-full w-full object-cover" />
        <div className="absolute inset-x-0 top-0 flex items-start justify-between gap-2 p-3 text-xs2" style={{ background: "linear-gradient(#000a, #0000)" }}>
          <div className="space-y-0.5">
            <div>{clock}</div>
            <div>{fix == null ? "Waiting for location…" : `Location ±${fix} m`}</div>
            <div>No sound is recorded.</div>
          </div>
          {phase !== "recording" && phase !== "sealing" && (
            <button onClick={onCancel} aria-label="Close" className="rounded-full p-1.5" style={{ background: "#0008" }}><X size={20} /></button>
          )}
        </div>
        {phase === "recording" && (
          <div className="absolute left-3 bottom-3 flex items-center gap-2 rounded-full px-3 py-1 text-sm2" style={{ background: "#000a" }}>
            <Circle size={10} fill="#e5484d" color="#e5484d" className="animate-pulse" />
            {Math.floor(elapsed / 60)}:{String(Math.floor(elapsed % 60)).padStart(2, "0")}
            {left <= 15 && <span> · stops in {Math.ceil(left)} s</span>}
            {marked > 0 && <span> · {marked} marked</span>}
          </div>
        )}
        {problem && <p className="absolute inset-x-4 top-1/3 rounded-md p-3 text-center text-sm2" style={{ background: "#000c" }} role="alert">{problem}</p>}
      </div>
      <div className="grid grid-cols-2 gap-3 p-4" style={{ paddingBottom: "max(1rem, env(safe-area-inset-bottom))" }}>
        {phase === "recording" ? (
          <>
            <button onClick={mark} className="flex h-16 items-center justify-center gap-2 rounded-lg text-base2 font-semibold"
              style={{ background: "#f5a524", color: "#000" }} disabled={marked >= 5}>
              <Crosshair size={20} /> Mark it now
            </button>
            <button onClick={stop} className="flex h-16 items-center justify-center gap-2 rounded-lg text-base2 font-semibold" style={{ background: "#fff", color: "#000" }}>
              <Square size={16} fill="#000" /> Stop
            </button>
          </>
        ) : (
          <button onClick={start} disabled={phase !== "ready"} className="col-span-2 flex h-16 items-center justify-center gap-2 rounded-lg text-base2 font-semibold disabled:opacity-50"
            style={{ background: "#e5484d" }}>
            <Circle size={18} fill="#fff" /> {phase === "sealing" ? "Sealing the recording…" : problem ? "Camera not available" : phase === "starting" ? "Opening the camera…" : "Start recording"}
          </button>
        )}
        <p className="col-span-2 text-center text-xs2" style={{ color: "#bbb" }}>
          {phase === "recording" ? "Tap “Mark it now” the moment you see the violation." : `Up to ${MAX_SECONDS / 60} minutes. Never record while driving.`}
        </p>
      </div>
    </div>
  );
}
