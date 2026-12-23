"use client";

import { Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { can, fleetApi, type Approval, type Connection, type Duty, type VehicleRow } from "@/lib/api";
import { clock } from "@/lib/format";
import { useLang, useT } from "@/lib/i18n";

const APPROVAL: Record<Approval, [string, string]> = {
  ok: ["badge-success", "Valid"],
  expiring: ["badge-warning", "Renew soon"],
  expired: ["badge-danger", "Expired"],
  missing: ["badge-warning", "Not recorded"],
  police: ["badge-info", "Police vehicle"],
};
const th = "px-4 py-2.5 font-medium";
const td = "px-4 py-2.5 align-top";

function Badge({ a, until }: { a: Approval; until?: string | null }) {
  const t = useT();
  const [cls, text] = APPROVAL[a];
  return <span className={cls} title={until ? t("Until {date}", { date: until }) : undefined}>{t(text)}{until && a !== "missing" ? ` · ${until}` : ""}</span>;
}

/**
 * Where the video comes from: our patrol vehicles (authorised by the state, cameras on
 * board, footage copied at the depot) and the cameras connected live (city CCTV through
 * the control room). An expired authorisation or device approval stops challans.
 */
export default function FleetPage() {
  const { officer, areas } = useOfficer();
  const t = useT();
  const lang = useLang();
  const writer = can(officer, "camera:write");
  const [vehicles, setVehicles] = useState<VehicleRow[] | null>(null);
  const [conns, setConns] = useState<Connection[] | null>(null);
  const [shifts, setShifts] = useState<Duty[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const load = useCallback(() => {
    fleetApi.vehicles().then(setVehicles, (e) => setProblem(e.message));
    fleetApi.shifts().then(setShifts, () => setShifts([]));
    if (writer) fleetApi.connections().then(setConns, (e) => setProblem(e.message));
  }, [writer]);
  useEffect(load, [load]);

  async function act(fn: () => Promise<unknown>) {
    setProblem(null);
    try { await fn(); load(); } catch (e) { setProblem(e instanceof Error ? e.message : t("That did not work.")); }
  }

  return (
    <div className="animate-fade space-y-8">
      <div>
        <h1 className="h-page">{t("Vehicles and cameras")}</h1>
        <p className="subtle mt-1">{t("Patrol vehicles carry cameras to a different place each day. City cameras are connected through the control room.")}</p>
        {problem && <p className="mt-3 text-sm2 text-danger" role="alert">{problem}</p>}
      </div>

      <section>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-base2 font-semibold">{t("Patrol vehicles")}</h2>
          {writer && !adding && <button className="btn-secondary" onClick={() => setAdding(true)}><Plus size={15} /> {t("Add vehicle")}</button>}
        </div>
        {adding && <NewVehicle areas={areas.filter((a) => a.level !== "state")} onDone={() => { setAdding(false); load(); }} onError={setProblem} />}
        <div className="card overflow-x-auto">
          <table className="w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
              {["Vehicle", "Area", "State authorisation", "Cameras on board", ""].map((h) => <th key={h} className={th}>{h && t(h)}</th>)}
            </tr></thead>
            <tbody>
              {vehicles?.length === 0 && <tr><td className={td + " text-muted"} colSpan={5}>{t("No vehicles yet.")}</td></tr>}
              {vehicles?.map((v) => (
                <tr key={v.id} style={{ borderTop: "1px solid var(--border)", opacity: v.active ? 1 : 0.55 }}>
                  <td className={td}><div className="mono font-medium">{v.registration}</div><div className="text-xs2 text-muted">{v.name} · {v.id}{v.operator === "own" ? ` · ${t("ours")}` : ""}</div></td>
                  <td className={td + " text-muted"}>{v.jurisdiction_path}</td>
                  <td className={td}>
                    <Badge a={v.authorisation} until={v.authorisation_expires} />
                    {v.authorisation_ref && <div className="mt-1 text-xs2 text-muted">{v.authorisation_ref}</div>}
                  </td>
                  <td className={td}>
                    {v.cameras.length === 0 ? <span className="text-muted">{t("None")}</span> : v.cameras.map((c) => (
                      <div key={c.id} className="text-xs2"><span className="mono">{c.id}</span> · {c.mount ?? "?"} · <Badge a={c.approval} /></div>
                    ))}
                  </td>
                  <td className={td + " text-right"}>
                    {writer && (
                      <div className="flex justify-end gap-3 text-xs2">
                        <RefEditor label={t("Authorisation")} what={t("State order (number and date)")} refText={v.authorisation_ref} until={v.authorisation_expires}
                          onSave={(ref, until) => act(() => fleetApi.changeVehicle(v.id, { authorisation_ref: ref, authorisation_expires: until }))} />
                        <button className="underline text-muted" onClick={() => act(() => fleetApi.changeVehicle(v.id, { active: !v.active }))}>
                          {v.active ? t("Take out of service") : t("Back in service")}
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-xs2 text-muted">
          {t("Rule 167A: a dashboard camera counts only on a police vehicle or a vehicle the state has authorised, and each camera needs an approval certificate renewed every year. Footage recorded after either runs out cannot become a challan.")}
        </p>
      </section>

      {writer && (
        <section>
          <h2 className="mb-2 text-base2 font-semibold">{t("Camera connections")}</h2>
          <div className="card overflow-x-auto">
            <table className="w-full text-sm2">
              <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
                {["Camera", "How video arrives", "On vehicle", "Device approval", "Running"].map((h) => <th key={h} className={th}>{t(h)}</th>)}
              </tr></thead>
              <tbody>
                {conns?.map((c) => <ConnectionRow key={c.id} c={c} vehicles={vehicles ?? []} act={act} />)}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs2 text-muted">
            {t("Stream addresses are stored encrypted and never shown again, nor written to the audit log. Use a view-only account from the control room. The camera manager on their network picks up changes within a minute.")}
          </p>
        </section>
      )}

      <section>
        <h2 className="mb-2 text-base2 font-semibold">{t("On duty today")}</h2>
        <div className="card overflow-x-auto">
          <table className="w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
              {["Who", "With", "Posted to", "Hours", "Marked", "Phone clock"].map((h) => <th key={h} className={th}>{t(h)}</th>)}
            </tr></thead>
            <tbody>
              {shifts?.length === 0 && <tr><td className={td + " text-muted"} colSpan={6}>{t("Nobody has gone on duty today.")}</td></tr>}
              {shifts?.map((s) => (
                <tr key={s.id} style={{ borderTop: "1px solid var(--border)" }}>
                  <td className={td}><div className="font-medium">{s.officer}</div><div className="text-xs2 text-muted">{s.badge}</div></td>
                  <td className={td}>{s.vehicle ? <span className="mono">{s.vehicle.registration}</span> : t("Body camera {id}", { id: s.bodycam_id ?? "" })}</td>
                  <td className={td}>{s.assignment ? <>{s.assignment.site}<div className="text-xs2 text-muted">{s.assignment.window}</div></> : <span className="text-muted">—</span>}</td>
                  <td className={td + " tabular-nums"}>
                    {clock(s.started_at, lang)}–{s.ended_at ? clock(s.ended_at, lang) : <span className="badge-success">{t("on duty")}</span>}
                  </td>
                  <td className={td + " tabular-nums"}>{s.marks}</td>
                  <td className={td + " text-muted"}>{s.phone_clock_offset_ms == null ? t("Not checked") : `${(s.phone_clock_offset_ms / 1000).toFixed(1)} s`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function ConnectionRow({ c, vehicles, act }: { c: Connection; vehicles: VehicleRow[]; act: (fn: () => Promise<unknown>) => void }) {
  const t = useT();
  const [addr, setAddr] = useState("");
  const [editing, setEditing] = useState(false);
  const put = (body: Record<string, unknown>) => act(() => fleetApi.connect(c.id, body));
  const mobile = ["vehicle", "bodycam", "demo"].includes(c.kind);
  return (
    <tr style={{ borderTop: "1px solid var(--border)" }}>
      <td className={td}><div className="font-medium">{c.name}</div><div className="mono text-xs2 text-muted">{c.id} · {c.kind} · {c.jurisdiction_path}</div></td>
      <td className={td}>
        <select className="input" style={{ minWidth: 190 }} value={c.ingest} onChange={(e) => put({ ingest: e.target.value })}>
          <option value="stream">{t("Live stream (network)")}</option>
          <option value="depot">{t("Copied at the depot")}</option>
        </select>
        {c.ingest === "stream" && (
          editing ? (
            <form className="mt-1.5 flex gap-1.5" onSubmit={(e) => { e.preventDefault(); put({ stream: addr }); setAddr(""); setEditing(false); }}>
              <input className="input mono" type="password" autoComplete="off" placeholder="rtsp://user:password@10.0.0.5:554/stream1"
                value={addr} onChange={(e) => setAddr(e.target.value)} style={{ minWidth: 260 }} />
              <button className="btn-primary">{t("Save")}</button>
              <button type="button" className="btn-secondary" onClick={() => setEditing(false)}>{t("Cancel")}</button>
            </form>
          ) : (
            <div className="mt-1 text-xs2">
              <span className="mono text-muted">{c.stream ?? t("No address")}</span>{" "}
              <button className="underline" onClick={() => setEditing(true)}>{c.stream ? t("Change") : t("Set address")}</button>
            </div>
          )
        )}
      </td>
      <td className={td}>
        {mobile ? (
          <div className="flex gap-1.5">
            <select className="input" value={c.vehicle_id ?? ""} onChange={(e) => put({ vehicle_id: e.target.value || "" })}>
              <option value="">—</option>
              {vehicles.map((v) => <option key={v.id} value={v.id}>{v.registration}</option>)}
            </select>
            {c.vehicle_id && (
              <select className="input" value={c.mount ?? ""} onChange={(e) => put({ mount: e.target.value })}>
                <option value="">{t("Where?")}</option>
                {["front", "rear", "left", "right"].map((m) => <option key={m} value={m}>{t(m)}</option>)}
              </select>
            )}
          </div>
        ) : <span className="text-muted">{t("Fixed")}</span>}
      </td>
      <td className={td}>
        <Badge a={c.approval} until={c.device_approval_expires} />
        <div className="mt-1"><RefEditor label={c.device_approval_ref ?? t("Record certificate")} what={t("Rule 167A certificate number")}
          refText={c.device_approval_ref} until={c.device_approval_expires}
          onSave={(ref, until) => put({ device_approval_ref: ref, device_approval_expires: until })} /></div>
      </td>
      <td className={td}>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={c.enabled} onChange={(e) => put({ enabled: e.target.checked })} />
          {c.enabled ? t("On") : t("Off")}
        </label>
      </td>
    </tr>
  );
}

/** A reference number and its expiry, edited in place. */
function RefEditor({ label, what, refText, until, onSave }: {
  label: string; what: string; refText: string | null; until: string | null; onSave: (ref: string, until: string | null) => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [ref, setRef] = useState(refText ?? "");
  const [date, setDate] = useState(until ?? "");
  if (!open) return <button className="text-xs2 underline" onClick={() => setOpen(true)}>{label}</button>;
  return (
    <form className="mt-1 flex flex-wrap items-end gap-1.5 text-left" onSubmit={(e) => { e.preventDefault(); onSave(ref, date || null); setOpen(false); }}>
      <label className="text-xs2">{what}<input className="input" value={ref} onChange={(e) => setRef(e.target.value)} maxLength={160} style={{ minWidth: 200 }} /></label>
      <label className="text-xs2">{t("Valid until")}<input type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      <button className="btn-primary">{t("Save")}</button>
      <button type="button" className="btn-secondary" onClick={() => setOpen(false)}>{t("Cancel")}</button>
    </form>
  );
}

function NewVehicle({ areas, onDone, onError }: { areas: { path: string; name: string }[]; onDone: () => void; onError: (m: string) => void }) {
  const t = useT();
  const [f, setF] = useState({ id: "", registration: "", name: "", jurisdiction_path: "", operator: "own", authorisation_ref: "", authorisation_expires: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <form className="card mb-3 grid gap-3 p-4 sm:grid-cols-3" onSubmit={async (e) => {
      e.preventDefault();
      try {
        await fleetApi.addVehicle({ ...f, authorisation_ref: f.authorisation_ref || null, authorisation_expires: f.authorisation_expires || null });
        onDone();
      } catch (err) { onError(err instanceof Error ? err.message : t("Could not add the vehicle.")); }
    }}>
      <div><label className="label">{t("ID")}</label><input className="input mono" value={f.id} onChange={set("id")} placeholder="JSR-PV-02" required /></div>
      <div><label className="label">{t("Registration")}</label><input className="input mono uppercase" value={f.registration} onChange={set("registration")} placeholder="JH05AB1234" required /></div>
      <div><label className="label">{t("Name")}</label><input className="input" value={f.name} onChange={set("name")} placeholder={t("Patrol 2, Jamshedpur")} required /></div>
      <div><label className="label">{t("Home area")}</label>
        <select className="input" value={f.jurisdiction_path} onChange={set("jurisdiction_path")} required>
          <option value="">{t("Choose…")}</option>
          {areas.map((a) => <option key={a.path} value={a.path}>{a.name}</option>)}
        </select></div>
      <div><label className="label">{t("Whose")}</label>
        <select className="input" value={f.operator} onChange={set("operator")}>
          <option value="own">{t("Ours, authorised by the state")}</option>
          <option value="police">{t("Police vehicle")}</option>
        </select></div>
      <div />
      {f.operator === "own" && <>
        <div className="sm:col-span-2"><label className="label">{t("State order authorising it")}</label><input className="input" value={f.authorisation_ref} onChange={set("authorisation_ref")} placeholder={t("Transport Dept order no. and date")} /></div>
        <div><label className="label">{t("Valid until")}</label><input type="date" className="input" value={f.authorisation_expires} onChange={set("authorisation_expires")} /></div>
      </>}
      <div className="flex gap-2 sm:col-span-3">
        <button className="btn-primary">{t("Add vehicle")}</button>
        <button type="button" className="btn-secondary" onClick={onDone}>{t("Cancel")}</button>
      </div>
    </form>
  );
}
