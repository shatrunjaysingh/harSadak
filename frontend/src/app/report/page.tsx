"use client";

import { Camera, CheckCircle2, Lock, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Wordmark } from "@/components/Logo";
import { publicApi, type Area } from "@/lib/api";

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
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ reference: string; key: string } | null>(null);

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
        { violation, area, observed_at: new Date(when).toISOString(), place, plate: plate || null, contact: contact || null },
        files,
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

  const ok = area && place.trim().length >= 3 && files.length > 0;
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
          <label htmlFor="files" className="card flex cursor-pointer flex-col items-center gap-2 p-6 text-center" style={{ borderStyle: "dashed" }}>
            <Camera size={26} style={{ color: "var(--accent)" }} />
            <span className="font-medium">{files.length ? `${files.length} file${files.length > 1 ? "s" : ""} chosen` : "Take or choose up to 3 photos, or 1 video"}</span>
            <span className="text-xs2 text-muted">Faces are blurred automatically. Location data in the file is removed.</span>
          </label>
          <input
            id="files"
            type="file"
            accept="image/jpeg,image/png,video/mp4,video/quicktime"
            multiple
            capture="environment"
            className="sr-only"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []).slice(0, 3))}
          />
        </div>

        <div>
          <label className="label" htmlFor="area">Where (district or zone)</label>
          <select id="area" className="input" value={area} onChange={(e) => setArea(e.target.value)} required>
            <option value="">Choose…</option>
            {areas.map((a) => (
              <option key={a.path} value={a.path}>{a.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="place">Road or landmark</label>
          <input id="place" className="input" value={place} onChange={(e) => setPlace(e.target.value)} placeholder="e.g. Firayalal Chowk, towards Lalpur" maxLength={160} required />
        </div>
        <div>
          <label className="label" htmlFor="when">When</label>
          <input id="when" type="datetime-local" className="input" value={when} max={nowLocal()} onChange={(e) => setWhen(e.target.value)} required />
        </div>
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
          <Link href="/report/status" className="text-sm2" style={{ color: "var(--accent)" }}>Check a report</Link>
        </div>
        {children}
        <p className="mt-10 flex items-center gap-1.5 text-xs2 text-muted">
          <ShieldCheck size={13} style={{ color: "var(--jade)" }} /> Reports go only to traffic officers for the area you choose.
        </p>
      </div>
    </div>
  );
}
