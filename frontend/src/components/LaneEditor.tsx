"use client";

import { useLang, useT } from "@/lib/i18n";
import { ArrowRight, ImageUp, RotateCcw, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { adminApi, type CameraRow, type Lane } from "@/lib/api";
import { when } from "@/lib/format";

type Pt = [number, number];
type Step = "idle" | "corners" | "from" | "to";

const COLOURS = ["#2563eb", "#d97706", "#059669", "#db2777", "#7c3aed", "#0891b2", "#65a30d", "#dc2626"];

/**
 * Draw a camera's lanes on its latest picture.
 * A lane: click its corners, then "Done with corners", then click two points: where
 * traffic comes from and where it goes. Saved as fractions of the picture (0–1), so the
 * lanes hold whatever resolution the camera sends.
 */
export function LaneEditor({ cam, onClose, onSaved }: { cam: CameraRow; onClose: () => void; onSaved: () => void }) {
  const t = useT();
  const lang = useLang();
  const [src, setSrc] = useState<string | null>(null);
  const [picErr, setPicErr] = useState<string | null>(null);
  const [lanes, setLanes] = useState<Lane[]>(cam.lanes ?? []);
  const [draft, setDraft] = useState<Pt[]>([]);
  const [from, setFrom] = useState<Pt | null>(null);
  const [step, setStep] = useState<Step>("idle");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const box = useRef<SVGSVGElement>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let url: string | null = null;
    setPicErr(null);
    fetch(`/api/v1/cameras/${encodeURIComponent(cam.id)}/snapshot`, { credentials: "same-origin", cache: "no-store" })
      .then(async (r) => {
        if (!r.ok) throw new Error(r.status === 404 ? "No picture from this camera yet. It sends one every 10 minutes while it runs, or upload a still below." : "Could not load the picture.");
        url = URL.createObjectURL(await r.blob());
        setSrc(url);
      })
      .catch((e) => setPicErr(e.message));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [cam.id, version]);

  function at(e: React.MouseEvent): Pt {
    const r = box.current!.getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    const y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
    return [Math.round(x * 10000) / 10000, Math.round(y * 10000) / 10000];
  }

  function click(e: React.MouseEvent) {
    if (step === "corners") setDraft([...draft, at(e)]);
    else if (step === "from") { setFrom(at(e)); setStep("to"); }
    else if (step === "to" && from) {
      const to = at(e);
      const d: Pt = [to[0] - from[0], to[1] - from[1]];
      if (Math.hypot(d[0], d[1]) < 0.02) { setMsg(t("Click further away from the first point.")); return; }
      setLanes([...lanes, { polygon: draft, direction: d }]);
      setDraft([]); setFrom(null); setStep("idle"); setMsg(null);
    }
  }

  async function save() {
    setBusy(true); setMsg(null);
    try { await adminApi.setLanes(cam.id, lanes); setMsg(t("Saved. The camera manager uses them within a minute.")); onSaved(); }
    catch (e) { setMsg(e instanceof Error ? e.message : t("Failed.")); }
    finally { setBusy(false); }
  }

  async function uploadPic(f: File | undefined) {
    if (!f) return;
    setBusy(true); setMsg(null);
    try { await adminApi.uploadSnapshot(cam.id, f); setVersion(version + 1); onSaved(); }
    catch (e) { setMsg(e instanceof Error ? e.message : t("Failed.")); }
    finally { setBusy(false); }
  }

  const hint = step === "corners" ? t("Click the corners of lane {n} on the road ({k} so far), then press Done with corners.", { n: lanes.length + 1, k: draft.length })
    : step === "from" ? t("Now click where traffic in this lane comes from…")
    : step === "to" ? t("…and where it goes. The arrow shows the allowed direction.")
    : t("Wrong-side checks need each lane and the way traffic is allowed to move in it.");

  return (
    <div className="card mt-4 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="font-medium">{t("Lanes:")} <span className="mono">{cam.id}</span> · {cam.place}</div>
          <div className="text-xs2 text-muted">
            {cam.snapshot_at ? t(cam.snapshot_source === "upload" ? "Picture from {when} (uploaded), faces blurred." : "Picture from {when} (sent by the camera), faces blurred.", { when: when(cam.snapshot_at, lang) }) : t("No picture yet.")}
            {cam.lanes_at && <>{" "}{t("Lanes last set {when}.", { when: when(cam.lanes_at, lang) })}</>}
          </div>
        </div>
        <button className="btn-ghost" onClick={onClose} aria-label={t("Close")}><X size={16} /></button>
      </div>

      <p className="mt-2 text-sm2">{hint}</p>
      <div className="relative mt-2 w-full overflow-hidden rounded" style={{ background: "#111", aspectRatio: "16 / 9" }}>
        {src && <img src={src} alt={`Latest picture from ${cam.id}`} className="absolute inset-0 h-full w-full object-fill" />}
        {!src && <div className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm2 text-white/80">{picErr ?? t("Loading…")}</div>}
        <svg ref={box} viewBox="0 0 1000 1000" preserveAspectRatio="none" className="absolute inset-0 h-full w-full"
          style={{ cursor: step === "idle" ? "default" : "crosshair" }} onClick={click}>
          <defs>
            {COLOURS.map((c, i) => (
              <marker key={c} id={`arrow-${i}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
                <path d="M0,0 L10,5 L0,10 z" fill={c} />
              </marker>
            ))}
          </defs>
          {lanes.map((l, i) => {
            const c = COLOURS[i % COLOURS.length];
            const cx = l.polygon.reduce((s, p) => s + p[0], 0) / l.polygon.length;
            const cy = l.polygon.reduce((s, p) => s + p[1], 0) / l.polygon.length;
            const n = Math.hypot(l.direction[0], l.direction[1]) || 1;
            const dx = (l.direction[0] / n) * 0.08, dy = (l.direction[1] / n) * 0.08;
            return (
              <g key={i}>
                <polygon points={l.polygon.map(([x, y]) => `${x * 1000},${y * 1000}`).join(" ")} fill={c} fillOpacity={0.22} stroke={c} strokeWidth={4} vectorEffect="non-scaling-stroke" />
                <line x1={(cx - dx) * 1000} y1={(cy - dy) * 1000} x2={(cx + dx) * 1000} y2={(cy + dy) * 1000} stroke={c} strokeWidth={6} vectorEffect="non-scaling-stroke" markerEnd={`url(#arrow-${i % COLOURS.length})`} />
                <text x={cx * 1000} y={cy * 1000 - 40} fill="#fff" fontSize="34" textAnchor="middle" style={{ paintOrder: "stroke" }} stroke="#000" strokeWidth={6}>{i + 1}</text>
              </g>
            );
          })}
          {draft.length > 0 && (
            <polyline points={draft.map(([x, y]) => `${x * 1000},${y * 1000}`).join(" ")} fill="none" stroke="#fff" strokeDasharray="12 8" strokeWidth={3} vectorEffect="non-scaling-stroke" />
          )}
          {draft.map(([x, y], i) => <circle key={i} cx={x * 1000} cy={y * 1000} r={9} fill="#fff" stroke="#000" strokeWidth={2} vectorEffect="non-scaling-stroke" />)}
          {from && <circle cx={from[0] * 1000} cy={from[1] * 1000} r={11} fill="#facc15" stroke="#000" strokeWidth={2} vectorEffect="non-scaling-stroke" />}
        </svg>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {step === "idle" && <button className="btn-secondary" disabled={!src || lanes.length >= 8} onClick={() => { setStep("corners"); setDraft([]); }}>{t("Add a lane")}</button>}
        {step === "corners" && (
          <>
            <button className="btn-primary" disabled={draft.length < 3} onClick={() => setStep("from")}>{t("Done with corners")}{" "}<ArrowRight size={14} /></button>
            <button className="btn-ghost" disabled={!draft.length} onClick={() => setDraft(draft.slice(0, -1))}><RotateCcw size={14} />{" "}{t("Undo corner")}</button>
          </>
        )}
        {step !== "idle" && <button className="btn-ghost" onClick={() => { setStep("idle"); setDraft([]); setFrom(null); }}>{t("Cancel this lane")}</button>}
        <label className="btn-ghost cursor-pointer"><ImageUp size={14} />{" "}{t("Upload a still instead")}
          <input type="file" accept="image/jpeg,image/png" className="hidden" onChange={(e) => uploadPic(e.target.files?.[0])} />
        </label>
      </div>

      {lanes.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm2">
          {lanes.map((l, i) => (
            <li key={i} className="flex items-center gap-2">
              <span className="inline-block h-3 w-3 rounded-sm" style={{ background: COLOURS[i % COLOURS.length] }} />
              {t("Lane {n}: {k} corners, traffic moves {dir}", { n: i + 1, k: l.polygon.length, dir: t(direction(l.direction)) })}
              <button className="btn-ghost" onClick={() => setLanes(lanes.filter((_, j) => j !== i))} aria-label={t("Remove lane {n}", { n: i + 1 })}><Trash2 size={13} /></button>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button className="btn-primary" disabled={busy || step !== "idle"} onClick={save}>{t("Save lanes")}</button>
        {msg && <span className="text-sm2 text-muted">{msg}</span>}
      </div>
      <p className="mt-2 text-xs2 text-muted">
        {t("Draw each lane where vehicles drive, not the footpath. If the camera is moved or turned, the picture will no longer match: draw the lanes again. Every change is in the audit log.")}
      </p>
    </div>
  );
}

function direction([dx, dy]: [number, number]): string {
  const a = (Math.atan2(dy, dx) * 180) / Math.PI;
  if (a > -45 && a <= 45) return "left to right";
  if (a > 45 && a <= 135) return "towards the camera (down the picture)";
  if (a > 135 || a <= -135) return "right to left";
  return "away from the camera (up the picture)";
}
