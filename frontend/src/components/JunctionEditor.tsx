"use client";

import { useT } from "@/lib/i18n";
import { RotateCcw, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { adminApi, type CameraRow, type Zones } from "@/lib/api";

type Pt = [number, number];
type Step = "idle" | "line" | "towards" | "signal" | "parking";

/**
 * Mark a junction on the camera's latest picture: the stop line and the way traffic
 * crosses it, a box round the signal lamps (red-light cases are judged by the lamp in the
 * picture), and no-parking zones with their time limit. Saved as fractions of the picture.
 */
export function JunctionEditor({ cam, onClose, onSaved }: { cam: CameraRow; onClose: () => void; onSaved: () => void }) {
  const t = useT();
  const [src, setSrc] = useState<string | null>(null);
  const [picErr, setPicErr] = useState<string | null>(null);
  const [z, setZ] = useState<Zones>(cam.zones ?? {});
  const [step, setStep] = useState<Step>("idle");
  const [pts, setPts] = useState<Pt[]>([]);
  const [line, setLine] = useState<[Pt, Pt] | null>(null);
  const [minutes, setMinutes] = useState(String(cam.zones?.no_parking_minutes ?? 5));
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const box = useRef<SVGSVGElement>(null);

  useEffect(() => {
    let url: string | null = null;
    fetch(`/api/v1/cameras/${encodeURIComponent(cam.id)}/snapshot`, { credentials: "same-origin", cache: "no-store" })
      .then(async (r) => {
        if (!r.ok) throw new Error(r.status === 404 ? "No picture from this camera yet. Upload a still in Lanes first." : "Could not load the picture.");
        url = URL.createObjectURL(await r.blob());
        setSrc(url);
      })
      .catch((e) => setPicErr(e.message));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [cam.id]);

  function at(e: React.MouseEvent): Pt {
    const r = box.current!.getBoundingClientRect();
    const f = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 10000) / 10000;
    return [f((e.clientX - r.left) / r.width), f((e.clientY - r.top) / r.height)];
  }

  function click(e: React.MouseEvent) {
    const p = at(e);
    if (step === "line") {
      const next = [...pts, p];
      if (next.length === 2) { setLine([next[0], next[1]]); setPts([]); setStep("towards"); } else setPts(next);
    } else if (step === "towards") {
      const next = [...pts, p];
      if (next.length === 2 && line) {
        setZ({ ...z, stop_line: { line, towards: [next[1][0] - next[0][0], next[1][1] - next[0][1]] } });
        setPts([]); setLine(null); setStep(z.signal ? "idle" : "signal");
      } else setPts(next);
    } else if (step === "signal") {
      const next = [...pts, p];
      if (next.length === 2) { setZ({ ...z, signal: [next[0], next[1]] }); setPts([]); setStep("idle"); } else setPts(next);
    } else if (step === "parking") setPts([...pts, p]);
  }

  async function save() {
    setBusy(true); setMsg(null);
    try {
      await adminApi.setZones(cam.id, { ...z, no_parking_minutes: Number(minutes) || 5 });
      setMsg(t("Saved. The camera manager uses them within a minute.")); onSaved();
    } catch (e) { setMsg(e instanceof Error ? e.message : t("Failed.")); }
    finally { setBusy(false); }
  }

  const hint = {
    idle: t("Mark what this junction has. Red-light and stop-line cases need both the stop line and the signal lamp."),
    line: t("Click the two ends of the stop line ({n} of 2).", { n: pts.length }),
    towards: t("Now click where traffic comes from, then where it goes after the line ({n} of 2).", { n: pts.length }),
    signal: t("Click two corners of a box round the signal lamps that face this road ({n} of 2). Keep the box tight.", { n: pts.length }),
    parking: t("Click the corners of the no-parking zone ({n} so far), then Done.", { n: pts.length }),
  }[step];
  const P = ([x, y]: Pt) => `${x * 1000},${y * 1000}`;
  const sl = z.stop_line;

  return (
    <div className="card mt-4 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="font-medium">{t("Junction:")} <span className="mono">{cam.id}</span> · {cam.place}</div>
          <div className="text-xs2 text-muted">{t("On the latest picture, faces blurred. If the camera moves, mark it again.")}</div>
        </div>
        <button className="btn-ghost" onClick={onClose} aria-label={t("Close")}><X size={16} /></button>
      </div>
      <p className="mt-2 text-sm2">{hint}</p>
      <div className="relative mt-2 w-full overflow-hidden rounded" style={{ background: "#111", aspectRatio: "16 / 9" }}>
        {src && <img src={src} alt={`Latest picture from ${cam.id}`} className="absolute inset-0 h-full w-full object-fill" />}
        {!src && <div className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm2 text-white/80">{picErr ?? t("Loading…")}</div>}
        <svg ref={box} viewBox="0 0 1000 1000" preserveAspectRatio="none" className="absolute inset-0 h-full w-full"
          style={{ cursor: step === "idle" ? "default" : "crosshair" }} onClick={click}>
          <defs><marker id="jarrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#facc15" /></marker></defs>
          {(sl?.line || line) && (() => {
            const [a, b] = (sl?.line ?? line)!;
            return <line x1={a[0] * 1000} y1={a[1] * 1000} x2={b[0] * 1000} y2={b[1] * 1000} stroke="#fff" strokeWidth={6} vectorEffect="non-scaling-stroke" />;
          })()}
          {sl && (() => {
            const [a, b] = sl.line, mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
            const n = Math.hypot(...sl.towards) || 1, dx = (sl.towards[0] / n) * 0.08, dy = (sl.towards[1] / n) * 0.08;
            return <line x1={(mx - dx) * 1000} y1={(my - dy) * 1000} x2={(mx + dx) * 1000} y2={(my + dy) * 1000} stroke="#facc15" strokeWidth={5} vectorEffect="non-scaling-stroke" markerEnd="url(#jarrow)" />;
          })()}
          {z.signal && (() => {
            const [[x1, y1], [x2, y2]] = z.signal;
            return <rect x={Math.min(x1, x2) * 1000} y={Math.min(y1, y2) * 1000} width={Math.abs(x2 - x1) * 1000} height={Math.abs(y2 - y1) * 1000} fill="none" stroke="#ef4444" strokeWidth={4} vectorEffect="non-scaling-stroke" />;
          })()}
          {z.no_parking?.map((poly, i) => (
            <polygon key={i} points={poly.map(P).join(" ")} fill="#ef4444" fillOpacity={0.2} stroke="#ef4444" strokeDasharray="10 6" strokeWidth={3} vectorEffect="non-scaling-stroke" />
          ))}
          {pts.length > 0 && <polyline points={pts.map(P).join(" ")} fill="none" stroke="#fff" strokeDasharray="12 8" strokeWidth={3} vectorEffect="non-scaling-stroke" />}
          {pts.map(([x, y], i) => <circle key={i} cx={x * 1000} cy={y * 1000} r={9} fill="#fff" stroke="#000" strokeWidth={2} vectorEffect="non-scaling-stroke" />)}
        </svg>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {step === "idle" ? (
          <>
            <button className="btn-secondary" disabled={!src} onClick={() => { setPts([]); setStep("line"); }}>{sl ? t("Redraw stop line") : t("Stop line")}</button>
            <button className="btn-secondary" disabled={!src} onClick={() => { setPts([]); setStep("signal"); }}>{z.signal ? t("Redraw signal box") : t("Signal lamp")}</button>
            <button className="btn-secondary" disabled={!src || (z.no_parking?.length ?? 0) >= 6} onClick={() => { setPts([]); setStep("parking"); }}>{t("Add no-parking zone")}</button>
          </>
        ) : (
          <>
            {step === "parking" && (
              <button className="btn-primary" disabled={pts.length < 3} onClick={() => { setZ({ ...z, no_parking: [...(z.no_parking ?? []), pts] }); setPts([]); setStep("idle"); }}>{t("Done")}</button>
            )}
            <button className="btn-ghost" disabled={!pts.length} onClick={() => setPts(pts.slice(0, -1))}><RotateCcw size={14} />{" "}{t("Undo")}</button>
            <button className="btn-ghost" onClick={() => { setPts([]); setLine(null); setStep("idle"); }}>{t("Cancel")}</button>
          </>
        )}
      </div>

      <ul className="mt-3 space-y-1 text-sm2">
        <li className="flex items-center gap-2">{t("Stop line:")} {sl ? t("marked") : t("none")}
          {sl && <button className="btn-ghost" onClick={() => setZ({ ...z, stop_line: undefined })} aria-label={t("Remove the stop line")}><Trash2 size={13} /></button>}</li>
        <li className="flex items-center gap-2">{t("Signal lamp:")} {z.signal ? t("marked") : t("none")}
          {z.signal && <button className="btn-ghost" onClick={() => setZ({ ...z, signal: undefined })} aria-label={t("Remove the signal box")}><Trash2 size={13} /></button>}</li>
        {z.no_parking?.map((_, i) => (
          <li key={i} className="flex items-center gap-2">{t("No-parking zone {n}", { n: i + 1 })}
            <button className="btn-ghost" onClick={() => setZ({ ...z, no_parking: z.no_parking!.filter((__, j) => j !== i) })} aria-label={t("Remove no-parking zone {n}", { n: i + 1 })}><Trash2 size={13} /></button></li>
        ))}
        {!!z.no_parking?.length && (
          <li className="flex items-center gap-2">
            <label htmlFor="np-min">{t("Booked after standing")}</label>
            <input id="np-min" className="input w-20" type="number" min={1} max={9} value={minutes} onChange={(e) => setMinutes(e.target.value)} /> {t("minutes")}
          </li>
        )}
      </ul>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button className="btn-primary" disabled={busy || step !== "idle"} onClick={save}>{t("Save junction")}</button>
        {msg && <span className="text-sm2 text-muted">{msg}</span>}
      </div>
      <p className="mt-2 text-xs2 text-muted">
        {t("A vehicle is booked for red light only if it crosses the line after the lamp has been red for more than a second, with one frame before the line and one past it. Every change is in the audit log.")}
      </p>
    </div>
  );
}
