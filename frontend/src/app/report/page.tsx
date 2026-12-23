"use client";

import { BadgeCheck, Camera, CheckCircle2, ImagePlus, Lock, LocateFixed, ShieldCheck, Video } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { InAppRecorder, type Recorded } from "@/components/InAppRecorder";
import { Installable } from "@/components/Installable";
import { Wordmark } from "@/components/Logo";
import { publicApi, type Area } from "@/lib/api";
import { findArea } from "@/lib/locate";

function nowLocal() {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

/** The citizen side, built for a phone: one column, big targets, the camera one tap away. */
export default function ReportPage() {
  const [areas, setAreas] = useState<Area[]>([]);
  const [violations, setViolations] = useState<Record<string, { label: string; label_hi: string }>>({});
  const [violation, setViolation] = useState("no_helmet");
  const [area, setArea] = useState("");
  const [when, setWhen] = useState(nowLocal());
  const [place, setPlace] = useState("");
  const [plate, setPlate] = useState("");
  const [contact, setContact] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [recording, setRecording] = useState(false);
  const [recorded, setRecorded] = useState<Recorded | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ reference: string; key: string } | null>(null);
  const [locating, setLocating] = useState(false);
  const [located, setLocated] = useState<{ ok: boolean; text: string } | null>(null);

  /** The phone's location picks the zone here, in the browser. It is not sent anywhere. */
  function locate() {
    if (!("geolocation" in navigator)) {
      setLocated({ ok: false, text: "This phone cannot share its location. Choose the area below." });
      return;
    }
    setLocating(true);
    setLocated(null);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false);
        const hit = findArea(pos.coords.latitude, pos.coords.longitude, areas);
        if (!hit) {
          setLocated({ ok: false, text: "You seem to be outside the areas covered so far. Choose the area below if you are sure." });
          return;
        }
        setArea(hit.area.path);
        setLocated({ ok: true, text: hit.approximate ? `${hit.area.name}. Check it: area edges are approximate for now.` : hit.area.name });
      },
      (err) => {
        setLocating(false);
        setLocated({ ok: false, text: err.code === err.PERMISSION_DENIED
          ? "Location is not allowed for this site. Choose the area below, or allow it in your browser settings."
          : "Could not find your location. Choose the area below." });
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    );
  }

  function addFiles(list: FileList | null) {
    const picked = Array.from(list ?? []);
    const video = picked.find((f) => f.type.startsWith("video/"));
    setRecorded(null);
    if (video) setFiles([video]);
    else setFiles((prev) => [...prev.filter((f) => f.type.startsWith("image/")), ...picked].slice(0, 3));
  }

  useEffect(() => {
    publicApi.areas().then(setAreas, () => {});
    publicApi.violations().then(setViolations, () => {});
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await publicApi.submit(
        { violation, area, observed_at: recorded ? recorded.capture.started_at : new Date(when).toISOString(),
          place: place || null, plate: plate || null, contact: contact || null, capture: recorded?.capture ?? null },
        recorded ? [recorded.file] : files,
      );
      setDone(r);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the report.");
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <Shell>
        <div className="animate-rise">
          <CheckCircle2 size={36} style={{ color: "var(--jade)" }} />
          <h1 className="h-page mt-3">Thank you</h1>
          <p className="subtle mt-1">An officer will look at your report. If they agree, the vehicle owner gets a warning. It is never a fine.</p>
          <div className="card mt-5 p-4">
            <div className="label">Reference</div>
            <div className="mono text-xl font-semibold">{done.reference}</div>
            <div className="label mt-3">Key (keep it private)</div>
            <div className="mono break-all text-sm2">{done.key}</div>
            <p className="mt-3 text-xs2 text-muted">Save both. You need them to check what happened. We cannot show them again.</p>
          </div>
          <Link href="/report/status" className="btn-secondary mt-4 w-full">Check a report</Link>
        </div>
      </Shell>
    );
  }

  function gotRecording(r: Recorded) {
    setRecording(false);
    setRecorded(r);
    setFiles([]);
    if (r.spot && !area) {
      const hit = findArea(r.spot.lat, r.spot.lon, areas);
      if (hit) {
        setArea(hit.area.path);
        setLocated({ ok: true, text: hit.approximate ? `${hit.area.name}. Check it: area edges are approximate for now.` : hit.area.name });
      }
    }
  }

  // An in-app recording carries its own time and position; the place can come from its GPS.
  const ok = area && (recorded ? (recorded.spot || place.trim().length >= 3) : place.trim().length >= 3 && files.length > 0);
  if (recording) return <InAppRecorder onDone={gotRecording} onCancel={() => setRecording(false)} />;
  return (
    <Shell>
      <h1 className="h-page">Report a traffic violation</h1>
      <p className="subtle mt-1">यातायात उल्लंघन की सूचना दें. An officer checks every report. The owner gets a warning, never a fine.</p>

      <form onSubmit={submit} className="mt-6 space-y-5">
        <div>
          <div className="label">What did you see?</div>
          <div className="grid gap-2">
            {Object.entries(violations).map(([k, v]) => (
              <label key={k} className="card flex cursor-pointer items-center gap-3 p-3" style={violation === k ? { borderColor: "var(--accent)" } : undefined}>
                <input type="radio" name="violation" checked={violation === k} onChange={() => setViolation(k)} />
                <span>
                  <span className="font-medium">{v.label}</span>
                  <span className="block text-xs2 text-muted">{v.label_hi}</span>
                </span>
              </label>
            ))}
          </div>
        </div>

        <div>
          <label className="label" htmlFor="files">Photos or a video</label>
          {recorded ? (
            <div className="card mb-2 p-3">
              <div className="flex items-center gap-2 font-medium"><BadgeCheck size={18} style={{ color: "var(--jade)" }} /> Recorded in the app</div>
              <p className="mt-1 text-sm2 text-muted">
                {Math.round((new Date(recorded.capture.ended_at).getTime() - new Date(recorded.capture.started_at).getTime()) / 1000)} s
                {recorded.capture.marks.length ? ` · ${recorded.capture.marks.length} moment${recorded.capture.marks.length > 1 ? "s" : ""} marked` : " · nothing marked: the officer will look through it"}
                {recorded.spot ? " · location recorded" : " · no location: say where below"}
              </p>
              <div className="mt-2 flex gap-3 text-sm2">
                <button type="button" className="underline" onClick={() => setRecording(true)}>Record again</button>
                <button type="button" className="text-muted underline" onClick={() => setRecorded(null)}>Remove</button>
              </div>
            </div>
          ) : (
            <button type="button" className="card mb-2 flex w-full items-center gap-3 p-4 text-left" style={{ borderColor: "var(--accent)" }}
              onClick={() => setRecording(true)}>
              <Video size={26} style={{ color: "var(--accent)" }} />
              <span>
                <span className="block font-medium">Record a video in the app (best)</span>
                <span className="block text-xs2 text-muted">Time and place are checked, and you tap “Mark” when you see it. Officers trust these most.</span>
              </span>
            </button>
          )}
          {!recorded && <div className="grid grid-cols-2 gap-2">
            <label htmlFor="camera" className="card flex cursor-pointer flex-col items-center gap-1.5 p-4 text-center" style={{ borderStyle: "dashed" }}>
              <Camera size={24} style={{ color: "var(--accent)" }} />
              <span className="font-medium">Take a photo</span>
            </label>
            <label htmlFor="files" className="card flex cursor-pointer flex-col items-center gap-1.5 p-4 text-center" style={{ borderStyle: "dashed" }}>
              <ImagePlus size={24} style={{ color: "var(--accent)" }} />
              <span className="font-medium">Choose from gallery</span>
            </label>
          </div>}
          {!recorded && <p className="mt-2 text-sm2">
            {files.length
              ? `${files.length} ${files[0].type.startsWith("video/") ? "video" : files.length > 1 ? "photos" : "photo"} added`
              : "Up to 3 photos, or 1 video."}
            {files.length > 0 && (
              <button type="button" className="ml-2 text-muted underline" onClick={() => setFiles([])}>Remove</button>
            )}
          </p>}
          <p className="text-xs2 text-muted">Faces are blurred automatically. Location data in the file is removed.</p>
          <input id="camera" type="file" accept="image/jpeg,image/png" capture="environment" className="sr-only"
            onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
          <input id="files" type="file" accept="image/jpeg,image/png,video/mp4,video/quicktime" multiple className="sr-only"
            onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
        </div>

        <div>
          <label className="label" htmlFor="area">Where (district or zone)</label>
          <button type="button" className="btn-secondary mb-2 w-full" onClick={locate} disabled={locating || !areas.length}>
            <LocateFixed size={15} /> {locating ? "Finding where you are…" : "Use my location"}
          </button>
          {located && (
            <p className={`mb-2 text-sm2 ${located.ok ? "" : "text-muted"}`} style={located.ok ? { color: "var(--jade)" } : undefined} role="status">
              {located.text}
            </p>
          )}
          <select id="area" className="input" value={area} onChange={(e) => setArea(e.target.value)} required>
            <option value="">Choose…</option>
            {areas.map((a) => (
              <option key={a.path} value={a.path}>{a.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="place">Road or landmark</label>
          <input id="place" className="input" value={place} onChange={(e) => setPlace(e.target.value)} placeholder="e.g. Firayalal Chowk, towards Lalpur" maxLength={160} required={!recorded?.spot} />
          {recorded?.spot && <p className="mt-1 text-xs2 text-muted">Optional: the recording&apos;s location is used if you leave this empty.</p>}
        </div>
        {!recorded && (
          <div>
            <label className="label" htmlFor="when">When</label>
            <input id="when" type="datetime-local" className="input" value={when} max={nowLocal()} onChange={(e) => setWhen(e.target.value)} required />
          </div>
        )}
        <div>
          <label className="label" htmlFor="plate">Vehicle number, if you saw it</label>
          <input id="plate" className="input mono uppercase" value={plate} onChange={(e) => setPlate(e.target.value)} placeholder="JH01AB1234" maxLength={14} />
        </div>
        <div>
          <label className="label" htmlFor="contact">Your phone, for updates (optional)</label>
          <input id="contact" className="input" inputMode="tel" value={contact} onChange={(e) => setContact(e.target.value)} maxLength={15} />
          <p className="mt-1 flex items-center gap-1.5 text-xs2 text-muted">
            <Lock size={12} /> Encrypted. Officers and the vehicle owner never see it.
          </p>
        </div>

        {error && <p className="text-base2 text-danger" role="alert">{error}</p>}
        <p className="text-xs2 text-muted">
          By sending, you agree that your recording, its place and time, and your phone number if you gave one are used to act
          on this report and tell you the outcome. Your phone number is deleted soon after; the vehicle owner is never told who
          reported. <Link className="underline" href="/privacy">Privacy notice</Link>.
        </p>
        <button className="btn-primary w-full" disabled={busy || !ok}>{busy ? "Sending…" : "Send report"}</button>
        <p className="text-xs2 text-muted">
          Please do not put yourself at risk to take a photo, and never while driving. False reports are an offence.
        </p>
      </form>
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen px-5 py-6">
      <div className="mx-auto max-w-md">
        <div className="mb-6 flex items-center justify-between">
          <Link href="/"><Wordmark size={30} /></Link>
          <div className="flex items-center gap-4">
            <Installable />
            <Link href="/report/status" className="text-sm2" style={{ color: "var(--accent)" }}>Check a report</Link>
          </div>
        </div>
        {children}
        <p className="mt-10 flex items-center gap-1.5 text-xs2 text-muted">
          <ShieldCheck size={13} style={{ color: "var(--jade)" }} /> Reports go only to traffic officers for the area you choose.
        </p>
      </div>
    </div>
  );
}
