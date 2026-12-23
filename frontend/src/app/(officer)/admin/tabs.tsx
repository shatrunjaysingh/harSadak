"use client";

import { useLang, useT } from "@/lib/i18n";
import { CheckCircle2, CircleAlert, Copy, Crosshair, FileUp, KeyRound, Plus, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { JunctionEditor } from "@/components/JunctionEditor";
import { LaneEditor } from "@/components/LaneEditor";
import { useOfficer } from "@/components/OfficerShell";
import { ROLE_NAME, VIOLATION_LABEL, adminApi, can, type AreaRow, type AuditRow, type CameraRow, type CitizenChallanRules, type IntegrationRow, type OfficerRow, type RewardRules, type RewardSummary, type RoleRow } from "@/lib/api";
import { when } from "@/lib/format";
import { serverText } from "@/lib/server-text";

function useLoad<T>(fn: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => fn().then(setData, (e) => setError(e.message)), [fn]);
  useEffect(() => { load(); }, [load]);
  return { data, error, setError, load };
}

/** A password shown once, to hand over in person. Not kept anywhere in the browser. */
function OneTime({ value, onDone }: { value: string; onDone: () => void }) {
  const t = useT();
  return (
    <div className="card mt-3 p-4" style={{ borderColor: "var(--warning)" }}>
      <div className="label">{t("Temporary password: shown once")}</div>
      <div className="flex items-center gap-2">
        <span className="mono text-lg font-semibold">{value}</span>
        <button className="btn-ghost" onClick={() => navigator.clipboard.writeText(value)} aria-label={t("Copy")}><Copy size={14} /></button>
      </div>
      <p className="mt-1 text-xs2 text-muted">{t("Give it to the officer in person, not by message. They must choose their own at first sign-in.")}</p>
      <button className="btn-secondary mt-2" onClick={onDone}>{t("Done")}</button>
    </div>
  );
}

// --- officers ----------------------------------------------------------------

export function OfficersTab() {
  const t = useT();
  const { officer, areas } = useOfficer();
  const listFn = useCallback(() => adminApi.officers(), []);
  const rolesFn = useCallback(() => adminApi.roles(), []);
  const list = useLoad(listFn);
  const roles = useLoad(rolesFn);
  const [adding, setAdding] = useState(false);
  const [secret, setSecret] = useState<string | null>(null);
  const writer = can(officer, "officer:write");
  const allAreas = [{ path: officer.jurisdiction_path, name: t("My whole area"), level: "" }, ...areas.filter((a) => a.path !== officer.jurisdiction_path)];

  async function act(fn: () => Promise<unknown>) {
    list.setError(null);
    try { await fn(); await list.load(); } catch (e) { list.setError(e instanceof Error ? e.message : t("Failed.")); }
  }

  return (
    <div>
      <div className="flex items-center justify-between">
        <p className="subtle">{t("Accounts in your area. You can give a role up to your own, inside your own area.")}</p>
        {writer && <button className="btn-primary" onClick={() => setAdding(!adding)}><Plus size={15} />{" "}{t("New officer")}</button>}
      </div>
      {secret && <OneTime value={secret} onDone={() => setSecret(null)} />}
      {adding && roles.data && (
        <NewOfficer roles={roles.data} areas={allAreas} onCreated={(pw) => { setAdding(false); setSecret(pw); list.load(); }} />
      )}
      {list.error && <p className="mt-3 text-danger" role="alert">{list.error}</p>}
      <div className="card mt-4 overflow-hidden p-0">
        <table className="w-full text-sm2">
          <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
            {["Officer", "Username", "Role", "Area", "Last sign-in", "Camera alerts", "Status", ""].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h && t(h)}</th>)}
          </tr></thead>
          <tbody>
            {list.data?.map((o) => (
              <OfficerLine key={o.id} o={o} me={o.id === officer.id} writer={writer} roles={roles.data ?? []} areas={allAreas}
                onChange={(body) => act(() => adminApi.updateOfficer(o.id, body))}
                onReset={() => act(async () => setSecret((await adminApi.resetPassword(o.id)).temporary_password))}
                onResetTwoStep={() => act(async () => { await adminApi.resetTwoStep(o.id); })} />
            ))}
          </tbody>
        </table>
      </div>
      {roles.data && (
        <div className="card mt-5 p-4">
          <div className="label">{t("What each role can do")}</div>
          <ul className="mt-1 space-y-1 text-sm2">
            {roles.data.map((r) => <li key={r.role}><span className="font-medium">{t(ROLE_NAME[r.role] ?? r.role)}</span> <span className="text-muted">· {t(r.label.split(": ")[1] ?? "")}</span></li>)}
          </ul>
        </div>
      )}
    </div>
  );
}

function OfficerLine({ o, me, writer, roles, areas, onChange, onReset, onResetTwoStep }: {
  o: OfficerRow; me: boolean; writer: boolean; roles: RoleRow[]; areas: { path: string; name: string }[];
  onChange: (b: Record<string, unknown>) => void; onReset: () => void; onResetTwoStep: () => void;
}) {
  const t = useT();
  const lang = useLang();
  const editable = writer && !me;
  return (
    <tr style={{ borderBottom: "1px solid var(--border)", opacity: o.active ? 1 : 0.55 }}>
      <td className="px-4 py-2.5"><div className="font-medium">{o.full_name}{me && <span className="text-muted"> {t("(you)")}</span>}</div><div className="text-xs2 text-muted">{o.designation} · {o.badge_no}</div></td>
      <td className="mono px-4 py-2.5">{o.username}</td>
      <td className="px-4 py-2.5">
        {editable ? (
          <select className="input py-1" value={o.role} onChange={(e) => onChange({ role: e.target.value })} aria-label={t("Role")}>
            {roles.filter((r) => r.grantable || r.role === o.role).map((r) => <option key={r.role} value={r.role}>{t(ROLE_NAME[r.role] ?? r.role)}</option>)}
          </select>
        ) : t(ROLE_NAME[o.role] ?? o.role)}
      </td>
      <td className="px-4 py-2.5">
        {editable ? (
          <select className="input py-1" value={o.jurisdiction_path} onChange={(e) => onChange({ jurisdiction_path: e.target.value })} aria-label={t("Area")}>
            {areas.map((a) => <option key={a.path} value={a.path}>{a.path}</option>)}
          </select>
        ) : <span className="mono">{o.jurisdiction_path}</span>}
      </td>
      <td className="px-4 py-2.5 text-muted">{o.last_login_at ? when(o.last_login_at, lang) : t("Never")}</td>
      <td className="px-4 py-2.5"><AlertPhone o={o} editable={writer} onChange={onChange} /></td>
      <td className="px-4 py-2.5">
        {!o.active ? <span className="badge">{t("Deactivated")}</span> : o.must_change_password ? <span className="badge-warning">{t("Password not set")}</span> : <span className="badge-success">{t("Active")}</span>}
        {o.active && <span className={o.two_step ? "badge ml-1" : "badge-warning ml-1"} title={t("Two-step sign-in")}>{o.two_step ? t("2-step on") : t("No 2-step")}</span>}
      </td>
      <td className="whitespace-nowrap px-4 py-2.5 text-right">
        {editable && (
          <>
            <button className="btn-ghost" onClick={onReset} title={t("Reset password")}><KeyRound size={14} /></button>
            {o.two_step && <button className="btn-ghost" onClick={onResetTwoStep} title={t("Reset two-step sign-in (lost phone)")}>{t("Reset 2-step")}</button>}
            <button className="btn-ghost" onClick={() => onChange({ active: !o.active })}>{o.active ? t("Deactivate") : t("Reactivate")}</button>
          </>
        )}
      </td>
    </tr>
  );
}

/** The mobile a camera alert goes to. Typed once; only its last 4 digits are shown after. */
function AlertPhone({ o, editable, onChange }: { o: OfficerRow; editable: boolean; onChange: (b: Record<string, unknown>) => void }) {
  const t = useT();
  const [editing, setEditing] = useState(false);
  const [phone, setPhone] = useState("");
  if (!editable) return <span className="text-muted">{o.camera_alerts ? `${t("On")} · ${o.phone_hint}` : t("Off")}</span>;
  if (editing) {
    return (
      <form className="flex items-center gap-1" onSubmit={(e) => { e.preventDefault(); onChange({ phone, camera_alerts: !!phone.trim() }); setEditing(false); setPhone(""); }}>
        <input className="input w-32 py-1" inputMode="tel" autoComplete="off" data-1p-ignore data-lpignore="true" aria-label={t("Mobile for alerts")}
          placeholder={t("10-digit mobile")} value={phone} onChange={(e) => setPhone(e.target.value)} />
        <button className="btn-ghost" type="submit">{t("Save")}</button>
        <button className="btn-ghost" type="button" onClick={() => setEditing(false)}>{t("Cancel")}</button>
      </form>
    );
  }
  return (
    <div className="flex items-center gap-1">
      {o.phone_hint ? (
        <label className="flex items-center gap-1.5 text-sm2" title={t("WhatsApp or SMS when a camera in their area stops sending video")}>
          <input type="checkbox" checked={o.camera_alerts} onChange={(e) => onChange({ camera_alerts: e.target.checked })} />
          <span className="mono">{o.phone_hint}</span>
        </label>
      ) : <span className="text-muted">{t("No mobile")}</span>}
      <button className="btn-ghost" onClick={() => setEditing(true)}>{o.phone_hint ? t("Change") : t("Add")}</button>
      {o.phone_hint && <button className="btn-ghost" onClick={() => onChange({ phone: "" })}>{t("Remove")}</button>}
    </div>
  );
}

function NewOfficer({ roles, areas, onCreated }: { roles: RoleRow[]; areas: { path: string; name: string }[]; onCreated: (pw: string) => void }) {
  const t = useT();
  const [f, setF] = useState({ username: "", full_name: "", designation: "", badge_no: "", role: "reviewer", jurisdiction_path: areas[areas.length - 1]?.path ?? "" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try { onCreated((await adminApi.createOfficer(f)).temporary_password); }
    catch (err) { setError(err instanceof Error ? err.message : t("Could not create the account.")); }
  }
  return (
    <form onSubmit={submit} className="card mt-3 grid gap-3 p-4 sm:grid-cols-3">
      <div><label className="label">{t("Full name")}</label><input className="input" value={f.full_name} onChange={set("full_name")} required /></div>
      <div><label className="label">{t("Designation")}</label><input className="input" value={f.designation} onChange={set("designation")} placeholder={t("Sub-Inspector (Traffic)")} required /></div>
      <div><label className="label">{t("Badge number")}</label><input className="input" value={f.badge_no} onChange={set("badge_no")} required /></div>
      <div><label className="label">{t("Username")}</label><input className="input mono" value={f.username} onChange={set("username")} placeholder="si.sharma.rnc1" required /></div>
      <div><label className="label">{t("Role")}</label>
        <select className="input" value={f.role} onChange={set("role")}>{roles.filter((r) => r.grantable).map((r) => <option key={r.role} value={r.role}>{t(ROLE_NAME[r.role] ?? r.role)}</option>)}</select></div>
      <div><label className="label">{t("Area")}</label>
        <select className="input" value={f.jurisdiction_path} onChange={set("jurisdiction_path")}>{areas.map((a) => <option key={a.path} value={a.path}>{a.path} · {a.name}</option>)}</select></div>
      {error && <p className="text-danger sm:col-span-3" role="alert">{error}</p>}
      <div className="sm:col-span-3"><button className="btn-primary">{t("Create account")}</button></div>
    </form>
  );
}

// --- connections ----------------------------------------------------------------

export function ConnectionsTab() {
  const t = useT();
  const fn = useCallback(() => adminApi.integrations(), []);
  const { data, error, load } = useLoad(fn);
  return (
    <div className="space-y-4">
      <p className="subtle">
        {t("Systems this application exchanges data with. Secrets are encrypted and never shown again once saved. A live connection to a government system works only after the state has the access agreement listed for it.")}
      </p>
      {error && <p className="text-danger">{error}</p>}
      {data?.map((c) => <Connection key={c.key} c={c} onSaved={load} />)}
    </div>
  );
}

function Connection({ c, onSaved }: { c: IntegrationRow; onSaved: () => void }) {
  const t = useT();
  const [mode, setMode] = useState(c.mode);
  const [config, setConfig] = useState(c.config);
  const [secret, setSecret] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<unknown>, done: string) {
    setBusy(true); setMsg(null);
    try { await fn(); setSecret(""); setMsg(done); onSaved(); }
    catch (e) { setMsg(e instanceof Error ? e.message : t("Failed.")); }
    finally { setBusy(false); }
  }

  return (
    <div className="card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="font-medium">{c.name}</div>
          <div className="text-xs2 text-muted">{c.owner} · {c.purpose}</div>
        </div>
        <div className="seg inline-flex">
          {c.modes.map((m) => <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)} className="filter-chip">{m === "sample" ? t("Sample data") : m === "file" ? t("From files") : m === "live" ? t("Live") : t("Off")}</button>)}
        </div>
      </div>
      {mode === "live" && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {c.fields.map((f) => (
            <div key={f.key}><label className="label">{t(f.label)}</label>
              <input className="input" autoComplete="off" data-1p-ignore data-lpignore="true" name={`cfg-${f.key}`} value={config[f.key] ?? ""} placeholder={f.hint} onChange={(e) => setConfig({ ...config, [f.key]: e.target.value })} /></div>
          ))}
          {c.secret_label && (
            <div><label className="label">{c.secret_label}</label>
              <input className="input" type="password" autoComplete="new-password" data-1p-ignore data-lpignore="true" name="connection-secret" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder={c.secret_set ? t("Saved. Type to replace it.") : ""} /></div>
          )}
          <p className="text-xs2 text-muted sm:col-span-2">{t("Needed first: {what}", { what: t(c.needs ?? "") })}</p>
        </div>
      )}
      {c.accepts_file && mode === "file" && <IradFiles />}
      {c.key === "helpline" && <HelplineKey hasKey={c.secret_set} onMade={onSaved} />}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button className="btn-primary" disabled={busy} onClick={() => run(() => adminApi.saveIntegration(c.key, { mode, config, secret: secret || undefined }), t("Saved."))}>{t("Save")}</button>
        <button className="btn-secondary" disabled={busy} onClick={() => run(async () => { await adminApi.saveIntegration(c.key, { mode, config, secret: secret || undefined }); await adminApi.testIntegration(c.key); }, t("Saved and tested."))}>{t("Test")}</button>
        {c.last_test_at && (
          <span className="flex items-center gap-1.5 text-sm2" style={{ color: c.last_test_ok ? "var(--jade)" : "var(--warning)" }}>
            {c.last_test_ok ? <CheckCircle2 size={14} /> : <CircleAlert size={14} />} {c.last_test_message}
          </span>
        )}
        {msg && <span className="text-sm2 text-muted">{msg}</span>}
      </div>
    </div>
  );
}

/** The key Indicus's helpline bot uses to look things up here: made here, shown once. */
function HelplineKey({ hasKey, onMade }: { hasKey: boolean; onMade: () => void }) {
  const t = useT();
  const [made, setMade] = useState<{ key: string; address: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="mt-3">
      {!made ? (
        <button className="btn-secondary" onClick={async () => {
          if (hasKey && !window.confirm(t("Make a new key? The old one stops working straight away, so the bot stops answering until Indicus has the new one."))) return;
          setErr(null);
          try { setMade(await adminApi.helplineKey()); onMade(); } catch (e) { setErr(e instanceof Error ? e.message : t("Failed.")); }
        }}><KeyRound size={14} /> {hasKey ? t("Make a new key") : t("Make a key")}</button>
      ) : (
        <div className="card p-4" style={{ borderColor: "var(--warning)" }}>
          <div className="label">{t("Helpline address")}</div>
          <div className="mono text-sm2">{made.address}</div>
          <div className="label mt-2">{t("Key: shown once")}</div>
          <div className="flex items-center gap-2">
            <span className="mono break-all text-sm2">{made.key}</span>
            <button className="btn-ghost" onClick={() => navigator.clipboard.writeText(made.key)} aria-label={t("Copy")}><Copy size={14} /></button>
          </div>
          <p className="mt-1 text-xs2 text-muted">
            {t("In Indicus: Chat & Messaging → Connect a system → Traffic department. Paste the address, header X-Api-Key, and this key. The bot then answers owners about their warnings and challans, and citizens about their reports.")}
          </p>
          <button className="btn-secondary mt-2" onClick={() => setMade(null)}>{t("Done")}</button>
        </div>
      )}
      {err && <p className="mt-2 text-danger">{err}</p>}
    </div>
  );
}

function IradFiles() {
  const t = useT();
  const [msg, setMsg] = useState<string | null>(null);
  async function load(kind: "sites" | "crashes", f: File | undefined) {
    if (!f) return;
    try {
      const r = kind === "sites" ? await adminApi.importSites(f) : await adminApi.importCrashes(f);
      setMsg(t("{added} added, {updated} updated, {skipped} skipped.", { added: r.added, updated: r.updated, skipped: r.skipped }));
    } catch (e) { setMsg(e instanceof Error ? e.message : t("Upload failed.")); }
  }
  return (
    <div className="mt-3 grid gap-3 sm:grid-cols-2">
      <label className="card flex cursor-pointer items-start gap-2 p-3" style={{ borderStyle: "dashed" }}>
        <FileUp size={16} className="mt-0.5" />
        <span><span className="font-medium">{t("Black spots → patrol sites")}</span><span className="block text-xs2 text-muted">{t("CSV: site, area, lat, lon, deaths, crashes, note")}</span></span>
        <input type="file" accept=".csv,text/csv" className="sr-only" onChange={(e) => load("sites", e.target.files?.[0])} />
      </label>
      <label className="card flex cursor-pointer items-start gap-2 p-3" style={{ borderStyle: "dashed" }}>
        <FileUp size={16} className="mt-0.5" />
        <span><span className="font-medium">{t("Monthly crash counts → results")}</span><span className="block text-xs2 text-muted">{t("CSV: area, month (YYYY-MM), deaths, crashes, two_wheeler_deaths")}</span></span>
        <input type="file" accept=".csv,text/csv" className="sr-only" onChange={(e) => load("crashes", e.target.files?.[0])} />
      </label>
      {msg && <p className="text-sm2 sm:col-span-2">{msg}</p>}
    </div>
  );
}

// --- rules and modules ---------------------------------------------------------------

/** Challans from citizen recordings: off until the state's notification allows them. */
function ServerHealthCard() {
  const t = useT();
  const lang = useLang();
  const { officer } = useOfficer();
  const [h, setH] = useState<Awaited<ReturnType<typeof adminApi.serverHealth>> | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { adminApi.serverHealth().then(setH, () => setH(null)); }, []);
  if (!h || !officer || officer.jurisdiction_path.includes("/")) return null;
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="font-medium">{t("Server health")}</div>
        <button className="btn-secondary" disabled={busy} onClick={async () => { setBusy(true); try { setH(await adminApi.serverHealth(true)); } finally { setBusy(false); } }}>{t("Check now")}</button>
      </div>
      <p className="text-sm2 text-muted">
        {t("Checked every 5 minutes. A problem goes by WhatsApp or SMS to {n} state administrator(s) with a mobile on record, and again each day while it lasts.", { n: h.recipients })}{h.recipients === 0 && <>{" "}{t("Nobody will be told: add your mobile under Officers.")}</>}
      </p>
      {h.checks.length === 0 ? <p className="mt-2 text-sm2 text-muted">{t("Not checked yet.")}</p> : (
        <ul className="mt-2 space-y-1 text-sm2">
          {h.checks.map((c) => (
            <li key={c.key} className="flex flex-wrap items-center gap-2">
              <span className={c.ok === false ? "badge-danger" : c.ok ? "badge-success" : "badge"}>{c.ok === false ? t("Problem") : c.ok ? t("OK") : t("Not used")}</span>
              <span className="font-medium">{t(c.label)}</span><span className="text-muted">{serverText(lang, c.detail)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const RETENTION_LABEL: Record<string, [string, string]> = {
  rejected: ["Rejected or cleared cases", "frames, plate crop, owner details and plate"],
  challan: ["Challan cases (no appeal open)", "also the challan PDF"],
  reports: ["Citizen reports not made a challan", "frames, owner details and plate"],
  contact: ["Reporter's mobile number", "kept only to tell them the outcome"],
  plate_crops: ["Camera plate crops", "the plate-reading training set"],
  nic_files: ["NIC hand-over files", "once NIC's numbers are recorded"],
};
const DUE_KEY: Record<string, string> = { rejected: "rejected_cases", challan: "challan_cases", reports: "reports", contact: "contacts", plate_crops: "plate_crops", nic_files: "nic_files" };

function RetentionCard() {
  const t = useT();
  const { officer } = useOfficer();
  const [r, setR] = useState<import("@/lib/api").Retention | null>(null);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { adminApi.retention().then((x) => { setR(x); setEdit(Object.fromEntries(Object.entries(x.rules).map(([k, v]) => [k, String(v)]))); }, () => setR(null)); }, []);
  if (!r) return null;
  const state = officer && !officer.jurisdiction_path.includes("/");
  async function save() {
    setMsg(null);
    try { const x = await adminApi.setRetention(Object.fromEntries(Object.entries(edit).map(([k, v]) => [k, Number(v)]))); setR(x); setMsg(t("Saved. Applied in tonight's run.")); }
    catch (e) { setMsg((e as Error).message); }
  }
  return (
    <div className="card p-4">
      <div className="font-medium">{t("How long personal data is kept")}</div>
      <p className="text-sm2 text-muted">
        {t("DPDP Act: kept only as long as the purpose needs it. Removed once a day. What stays is a stub with the counts (offence, district, dates, outcome) and each file's fingerprint, so the audit log still shows what existed. Undecided work is never touched, and the audit log is never deleted.")}
      </p>
      <table className="mt-3 w-full text-sm2">
        <thead><tr className="text-left text-xs2 text-muted"><th className="py-1 font-medium">{t("What")}</th><th className="py-1 font-medium">{t("Days")}</th><th className="py-1 text-right font-medium">{t("Due tonight")}</th></tr></thead>
        <tbody>
          {Object.keys(RETENTION_LABEL).map((k) => (
            <tr key={k} style={{ borderTop: "1px solid var(--border)" }}>
              <td className="py-1.5 pr-3"><div>{t(RETENTION_LABEL[k][0])}</div><div className="text-xs2 text-muted">{t(RETENTION_LABEL[k][1])} · {t("at least {n} days", { n: r.minimum[k] })}</div></td>
              <td className="py-1.5"><input className="input w-24" type="number" min={r.minimum[k]} max={3650} disabled={!state} value={edit[k] ?? ""}
                onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} aria-label={`${t(RETENTION_LABEL[k][0])}: ${t("Days")}`} /></td>
              <td className="py-1.5 text-right tabular-nums">{r.due[DUE_KEY[k]] ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {state ? <button className="btn-primary mt-3" onClick={save}>{t("Save periods")}</button> : <p className="mt-2 text-xs2 text-muted">{t("Only a state-level administrator can change these.")}</p>}
      {msg && <p className="mt-2 text-sm2 text-muted">{msg}</p>}
      <p className="mt-2 text-xs2 text-muted">{t("Live GPS from vehicles is kept 30 days. Backups keep 14 days, so removed data leaves the backups within two weeks.")}</p>
    </div>
  );
}

function PublicDashboardCard() {
  const t = useT();
  const { officer } = useOfficer();
  const [r, setR] = useState<{ on: boolean; note: string } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { adminApi.publicDashboard().then(setR, () => setR(null)); }, []);
  if (!r) return null;
  const state = officer && !officer.jurisdiction_path.includes("/");
  const save = async (on: boolean) => {
    setMsg(null);
    try { setR(await adminApi.setPublicDashboard(on, r.note)); setMsg(t("Saved. The public page updates within 10 minutes.")); } catch (e) { setMsg((e as Error).message); }
  };
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="font-medium">{t("Public dashboard")}</div>
        <span className={r.on ? "badge-success" : "badge"}>{r.on ? t("Published") : t("Not published")}</span>
      </div>
      <p className="text-sm2 text-muted">
        {t("Monthly counts for anyone to see at")}{" "}<a className="underline" href="/dashboard" target="_blank" rel="noreferrer">/dashboard</a>{t(": violations found, rejected by officers, challans issued and cancelled, paid and collected (from NIC's payment report), by district and offence. Counts only: no vehicle number, camera, place finer than a district, or person.")}
      </p>
      <label className="mt-3 block text-sm2">{t("A note shown on the page (optional)")}
        <input className="input mt-1" value={r.note} disabled={!state} maxLength={300} onChange={(e) => setR({ ...r, note: e.target.value })}
          placeholder={t("e.g. Pilot in Ranchi and Jamshedpur from January 2027.")} />
      </label>
      {state ? (
        <div className="mt-3 flex gap-2">
          <button className={r.on ? "btn-secondary" : "btn-primary"} onClick={() => save(!r.on)}>{r.on ? t("Stop publishing") : t("Publish")}</button>
          {r.on && <button className="btn-ghost" onClick={() => save(true)}>{t("Save note")}</button>}
        </div>
      ) : <p className="mt-2 text-xs2 text-muted">{t("Only a state-level administrator can publish it.")}</p>}
      {msg && <p className="mt-2 text-sm2 text-muted">{msg}</p>}
    </div>
  );
}

const REWARD_STATUS: [string, string, string][] = [
  ["earned", "Earned, not claimed", "badge-warning"], ["claimed", "Claimed, to pay", "badge-warning"],
  ["in_batch", "On a payment list", "badge"], ["paid", "Paid", "badge-success"],
  ["void", "Void: challan cancelled", "badge"], ["lapsed", "Lapsed: not claimed", "badge"], ["over_cap", "Over the monthly limit", "badge"],
];

/** Rewards for citizen reports that became a challan which stood. The state sets the amount. */
export function RewardsCard() {
  const t = useT();
  const { officer } = useOfficer();
  const [s, setS] = useState<RewardSummary | null>(null);
  const [r, setR] = useState<RewardRules | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [paidRef, setPaidRef] = useState<Record<string, string>>({});
  const load = useCallback(() => adminApi.rewards().then((x) => { setS(x); setR(x.rules); }, () => setS(null)), []);
  useEffect(() => { load(); }, [load]);
  if (!s || !r) return null;
  const state = officer && !officer.jurisdiction_path.includes("/");
  const save = async (on: boolean) => {
    setMsg(null);
    try { setR(await adminApi.setRewards({ ...r, on })); setMsg(on ? t("Saved. Rewards are checked once a day.") : t("Saved.")); load(); }
    catch (e) { setMsg((e as Error).message); }
  };
  const makeList = async () => {
    setMsg(null);
    try {
      const { batch, file } = await adminApi.rewardBatch();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(file);
      a.download = `${batch}.csv`;
      a.click();
      URL.revokeObjectURL(a.href);
      setMsg(t("Payment list {batch} downloaded. It holds UPI IDs: give it only to the paying office, then delete it.", { batch }));
      load();
    } catch (e) { setMsg((e as Error).message); }
  };
  const markPaid = async (batch: string) => {
    setMsg(null);
    try { const x = await adminApi.rewardsPaid(batch, paidRef[batch] ?? ""); setMsg(t("{n} rewards marked paid; the reporters are told.", { n: x.paid })); load(); }
    catch (e) { setMsg((e as Error).message); }
  };
  const num = (k: keyof RewardRules, v: string) => setR({ ...r, [k]: Number(v) || 0 });
  const toPay = s.by_status.claimed;
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="font-medium">{t("Rewards for citizen reports")}</div>
        <span className={r.on ? "badge-success" : "badge"}>{r.on ? t("On: ₹{amount} each", { amount: r.amount_inr.toLocaleString("en-IN") }) : t("Off")}</span>
      </div>
      <p className="text-sm2 text-muted">
        {t("A reporter earns the amount below when their report became a challan that stood (no appeal won) or was paid. They claim it on the report status page with their reference and key, giving a UPI ID. Payment is made by the state's paying office from a list made here; nothing is paid from this system. Needs challans from citizen reports turned on.")}
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <label className="block text-sm2 sm:col-span-3">{t("Government order that sets the scheme (number and date)")}
          <input className="input mt-1" value={r.order_ref} disabled={!state} maxLength={200} onChange={(e) => setR({ ...r, order_ref: e.target.value })}
            placeholder={t("e.g. Transport Dept. order 45/2027 dated 3 Feb 2027")} />
        </label>
        <label className="block text-sm2">{t("Amount (₹), as the state decided")}
          <input className="input mt-1" type="number" min={0} max={10000} value={r.amount_inr || ""} disabled={!state} onChange={(e) => num("amount_inr", e.target.value)} />
        </label>
        <label className="block text-sm2">{t("Earned when the challan")}
          <select className="input mt-1" value={r.when} disabled={!state} onChange={(e) => setR({ ...r, when: e.target.value as RewardRules["when"] })}>
            <option value="stood">{t("stood for the appeal time")}</option>
            <option value="paid">{t("was paid (NIC payment report)")}</option>
          </select>
        </label>
        {r.when === "stood" && (
          <label className="block text-sm2">{t("Days for appeals")}
            <input className="input mt-1" type="number" min={7} max={180} value={r.hold_days} disabled={!state} onChange={(e) => num("hold_days", e.target.value)} />
          </label>
        )}
        <label className="block text-sm2">{t("Most rewards per mobile each month")}
          <input className="input mt-1" type="number" min={1} max={100} value={r.monthly_cap} disabled={!state} onChange={(e) => num("monthly_cap", e.target.value)} />
        </label>
        <label className="block text-sm2">{t("Days to claim")}
          <input className="input mt-1" type="number" min={30} max={365} value={r.claim_days} disabled={!state} onChange={(e) => num("claim_days", e.target.value)} />
        </label>
      </div>
      {state ? (
        <div className="mt-3 flex gap-2">
          <button className={r.on ? "btn-secondary" : "btn-primary"} onClick={() => save(!r.on)}>{r.on ? t("Turn off") : t("Turn on")}</button>
          {r.on && <button className="btn-ghost" onClick={() => save(true)}>{t("Save changes")}</button>}
        </div>
      ) : <p className="mt-2 text-xs2 text-muted">{t("Only a state-level administrator can change the scheme or handle payments.")}</p>}

      {Object.keys(s.by_status).length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2 text-sm2">
          {REWARD_STATUS.filter(([k]) => s.by_status[k]).map(([k, label, badge]) => (
            <span key={k} className={badge}>{t(label)}: {s.by_status[k].count}{s.by_status[k].inr ? ` · ₹${s.by_status[k].inr.toLocaleString("en-IN")}` : ""}</span>
          ))}
        </div>
      )}
      {state && (
        <div className="mt-4">
          <button className="btn-secondary" disabled={!toPay} onClick={makeList}>
            {t("Make payment list")}{toPay ? ` (${toPay.count} · ₹${toPay.inr.toLocaleString("en-IN")})` : ""}
          </button>
          {s.batches.length > 0 && (
            <table className="mt-3 w-full text-sm2">
              <thead><tr className="text-left text-xs2 text-muted"><th className="py-1.5">{t("List")}</th><th>{t("Rewards")}</th><th>{t("Total")}</th><th>{t("Paid")}</th></tr></thead>
              <tbody>{s.batches.map((b) => (
                <tr key={b.batch} style={{ borderTop: "1px solid var(--border)" }}>
                  <td className="mono py-1.5">{b.batch}</td><td className="tabular-nums">{b.rewards}</td>
                  <td className="tabular-nums">₹{b.inr.toLocaleString("en-IN")}</td>
                  <td>{b.paid_at ? <span className="badge-success">{t("Paid {date}", { date: b.paid_at })}</span> : (
                    <span className="flex items-center gap-2">
                      <input className="input !h-8 !py-1 text-sm2" placeholder={t("Treasury / bank reference")} value={paidRef[b.batch] ?? ""} maxLength={64}
                        onChange={(e) => setPaidRef({ ...paidRef, [b.batch]: e.target.value })} />
                      <button className="btn-ghost whitespace-nowrap" onClick={() => markPaid(b.batch)}>{t("Mark paid")}</button>
                    </span>)}</td>
                </tr>))}</tbody>
            </table>
          )}
        </div>
      )}
      {msg && <p className="mt-2 text-sm2 text-muted">{msg}</p>}
    </div>
  );
}

function NicPayments() {
  const t = useT();
  const { officer } = useOfficer();
  const [msg, setMsg] = useState<string | null>(null);
  if (!officer || officer.jurisdiction_path.includes("/")) return null;
  async function upload(f: File | undefined) {
    if (!f) return;
    setMsg(null);
    try {
      const r = await adminApi.nicPayments(await f.text());
      setMsg(t("{n} payments recorded", { n: r.recorded }) + (r.not_found.length ? `; ${t("not ours or not found: {list}", { list: r.not_found.join(", ") })}` : "") + (r.unreadable_rows ? `; ${t("{n} rows unreadable", { n: r.unreadable_rows })}` : "") + ".");
    } catch (e) { setMsg((e as Error).message); }
  }
  return (
    <div className="card mt-4 p-4">
      <div className="font-medium">{t("Payments reported by NIC")}</div>
      <p className="text-sm2 text-muted">
        {t("Fines are paid on NIC e-Challan, never here. Upload NIC's payment report as CSV with a header naming the challan number (ours or NIC's), the day paid and the amount. It feeds the results and the public dashboard.")}
      </p>
      <label className="btn-secondary mt-3 inline-flex cursor-pointer">{t("Upload payment report")}
        <input type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => upload(e.target.files?.[0])} />
      </label>
      {msg && <p className="mt-2 text-sm2 text-muted">{msg}</p>}
    </div>
  );
}

function CitizenChallansCard() {
  const t = useT();
  const { officer } = useOfficer();
  const [r, setR] = useState<CitizenChallanRules | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { adminApi.citizenChallans().then(setR, () => setR(null)); }, []);
  if (!r) return null;
  const state = officer && !officer.jurisdiction_path.includes("/");
  const save = async (next: CitizenChallanRules) => {
    setMsg(null);
    try { setR(await adminApi.setCitizenChallans(next)); setMsg(t("Saved.")); } catch (e) { setMsg((e as Error).message); }
  };
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="font-medium">{t("Challans from citizen reports")}</div>
        <span className={r.on ? "badge-warning" : "badge"}>{r.on ? t("On") : t("Off: warnings only")}</span>
      </div>
      <p className="text-sm2 text-muted">
        {t("Delhi and Pune issue challans from citizens' photos after police check them. Turn this on only when the state has notified it. Only recordings made in the app qualify (checked clock, GPS within 30 m, unchanged file, no signs of editing), and a different officer decides each one.")}
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="text-sm2">{t("State notification (number and date)")}
          <input className="input mt-1" value={r.notification_ref} disabled={!state} maxLength={200}
            onChange={(e) => setR({ ...r, notification_ref: e.target.value })} placeholder={t("e.g. Notification 12/2027 dated 2 Jan 2027")} />
        </label>
        <label className="text-sm2">{t("Reports up to (days old)")}
          <input type="number" className="input mt-1 w-28" min={1} max={30} value={r.max_age_days} disabled={!state}
            onChange={(e) => setR({ ...r, max_age_days: Number(e.target.value) })} />
        </label>
      </div>
      <div className="mt-2 flex flex-wrap gap-3 text-sm2">
        {Object.entries(VIOLATION_LABEL).map(([k, label]) => (
          <label key={k} className="flex items-center gap-1.5">
            <input type="checkbox" disabled={!state} checked={r.offences.includes(k)}
              onChange={(e) => setR({ ...r, offences: e.target.checked ? [...r.offences, k] : r.offences.filter((x) => x !== k) })} />
            {t(label)}
          </label>
        ))}
      </div>
      {state ? (
        <div className="mt-3 flex gap-2">
          <button className={r.on ? "btn-secondary" : "btn-primary"} onClick={() => save({ ...r, on: !r.on })}>{r.on ? t("Turn off") : t("Turn on")}</button>
          {r.on && <button className="btn-ghost" onClick={() => save(r)}>{t("Save changes")}</button>}
        </div>
      ) : <p className="mt-2 text-xs2 text-muted">{t("Only a state-level administrator can change this.")}</p>}
      {msg && <p className="mt-2 text-sm2" role="status">{msg}</p>}
    </div>
  );
}

export function RulesTab() {
  const t = useT();
  const featuresFn = useCallback(() => adminApi.features(), []);
  const policiesFn = useCallback(() => adminApi.policies(), []);
  const features = useLoad(featuresFn);
  const policies = useLoad(policiesFn);
  const [end, setEnd] = useState<string>("");
  useEffect(() => { setEnd(policies.data?.warning_period_end ?? ""); }, [policies.data]);

  return (
    <div className="space-y-4">
      <div className="card p-4">
        <div className="font-medium">{t("Warning period")}</div>
        <p className="text-sm2 text-muted">{t("Until this date, an approved camera case sends the owner a warning instead of a fine. Plan at least 60 days, announced in advance.")}</p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input type="date" className="input w-48" value={end} onChange={(e) => setEnd(e.target.value)} />
          <button className="btn-primary" onClick={async () => { await adminApi.setPolicies(end || null); policies.load(); }}>{t("Save")}</button>
          {end && <button className="btn-ghost" onClick={async () => { setEnd(""); await adminApi.setPolicies(null); policies.load(); }}>{t("End it now")}</button>}
          {policies.data && (
            <span className={policies.data.warning_period_active ? "badge-warning" : "badge"}>
              {policies.data.warning_period_active ? t("Warnings only until {date}", { date: policies.data.warning_period_end ?? "" }) : t("Fines are issued")}
            </span>
          )}
        </div>
      </div>
      <CitizenChallansCard />
      <RewardsCard />
      <PublicDashboardCard />
      <ServerHealthCard />
      <RetentionCard />
      {features.data?.map((f) => (
        <div key={f.key} className="card flex items-center justify-between gap-4 p-4">
          <div><div className="font-medium">{t(f.label)}</div><div className="text-sm2 text-muted">{t(f.description)}</div></div>
          <button className={f.enabled ? "btn-primary" : "btn-secondary"} onClick={async () => { await adminApi.setFeature(f.key, !f.enabled); features.load(); }}>
            {f.enabled ? t("On") : t("Off")}
          </button>
        </div>
      ))}
    </div>
  );
}

// --- pilot and control areas ---------------------------------------------------------

export function AreasTab() {
  const t = useT();
  const fn = useCallback(() => adminApi.areas(), []);
  const { data, error, load } = useLoad(fn);
  const [msg, setMsg] = useState<string | null>(null);
  async function loadOutlines(f: File | undefined) {
    if (!f) return;
    try {
      const r = await adminApi.importBoundaries(f);
      setMsg(t("Outlines loaded for {n} area(s)", { n: r.added }) + (r.skipped ? `, ${t("{n} skipped (unknown area or outside yours)", { n: r.skipped })}` : "") + ".");
      load();
    } catch (e) { setMsg(e instanceof Error ? e.message : t("Upload failed.")); }
  }
  return (
    <div>
      <p className="subtle">
        {t("To measure results honestly, compare the areas where enforcement starts (pilot) with similar areas where it does not yet (control). Results then shows how deaths changed in both, from the crash counts loaded under Government connections → IRAD.")}
      </p>
      {error && <p className="mt-3 text-danger">{error}</p>}
      <div className="card mt-4 overflow-hidden p-0">
        <table className="w-full text-sm2">
          <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
            {["Area", "Level", "Programme", "Starts", "Outline"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h && t(h)}</th>)}
          </tr></thead>
          <tbody>{data?.map((a) => <AreaLine key={a.path} a={a} onSaved={load} />)}</tbody>
        </table>
      </div>
      <label className="card mt-4 flex cursor-pointer items-start gap-2 p-3" style={{ borderStyle: "dashed" }}>
        <FileUp size={16} className="mt-0.5" />
        <span>
          <span className="font-medium">{t("Load area outlines (GeoJSON)")}</span>
          <span className="block text-xs2 text-muted">
            {t("Police-station or zone boundaries as a FeatureCollection, each feature with properties.area set to the area code (for example JH/RNC/Z1). The citizen app uses them to pick the zone from the phone's location, on the phone itself.")}
          </span>
        </span>
        <input type="file" accept=".geojson,.json,application/geo+json,application/json" className="sr-only" onChange={(e) => loadOutlines(e.target.files?.[0])} />
      </label>
      {msg && <p className="mt-2 text-sm2">{msg}</p>}
    </div>
  );
}

function AreaLine({ a, onSaved }: { a: AreaRow; onSaved: () => void }) {
  const t = useT();
  const [p, setP] = useState(a.programme);
  const [start, setStart] = useState(a.programme_start ?? "");
  const [err, setErr] = useState<string | null>(null);
  async function save(np: string, ns: string) {
    setErr(null);
    try { await adminApi.setArea(a.path, np, np === "none" ? null : ns || null); onSaved(); }
    catch (e) { setErr(e instanceof Error ? e.message : t("Failed.")); }
  }
  return (
    <tr style={{ borderBottom: "1px solid var(--border)" }}>
      <td className="px-4 py-2.5"><div className="font-medium">{a.name}</div><div className="mono text-xs2 text-muted">{a.path}</div></td>
      <td className="px-4 py-2.5 capitalize">{a.level}</td>
      <td className="px-4 py-2.5">
        <select className="input w-36 py-1" value={p} onChange={(e) => { setP(e.target.value); if (e.target.value === "none" || start) save(e.target.value, start); }}>
          <option value="none">{t("Not in study")}</option><option value="pilot">{t("Pilot")}</option><option value="control">{t("Control")}</option>
        </select>
      </td>
      <td className="px-4 py-2.5">
        <input type="date" className="input w-44 py-1" value={start} disabled={p === "none"} onChange={(e) => { setStart(e.target.value); save(p, e.target.value); }} />
        {err && <div className="text-xs2 text-danger">{err}</div>}
      </td>
      <td className="px-4 py-2.5">
        {a.outline === "official" ? <span className="badge-success">{t("Official")}</span>
          : a.outline === "approximate" ? <span className="badge-warning">{t("Approximate")}</span> : <span className="badge">{t("None")}</span>}
      </td>
    </tr>
  );
}

// --- outbox -------------------------------------------------------------------------

/** NIC e-Challan by file: make, download, upload on the NIC portal, record NIC's numbers. */
function NicFiles({ onChange }: { onChange: () => void }) {
  const t = useT();
  const lang = useLang();
  const fn = useCallback(() => adminApi.nicBatches(), []);
  const { data, load } = useLoad(fn);
  const [msg, setMsg] = useState<string | null>(null);
  const [numbersFor, setNumbersFor] = useState<string | null>(null);
  const run = async (f: () => Promise<unknown>, done: string) => {
    setMsg(null);
    try { await f(); if (done) setMsg(done); load(); onChange(); } catch (e) { setMsg((e as Error).message); }
  };
  if (!data) return null;
  return (
    <div className="card mt-4 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="font-medium">{t("Hand-over files for NIC e-Challan")}</div>
          <p className="text-sm2 text-muted">{t("{n} challan(s) or withdrawal(s) waiting. The file has no owner details: NIC takes them from VAHAN.", { n: data.waiting })}</p>
        </div>
        <button className="btn-primary" disabled={data.waiting === 0} onClick={() => run(adminApi.nicMake, t("File made. Download it and upload it on the NIC e-Challan portal."))}>
          <FileUp size={15} />{" "}{t("Make a file")}
        </button>
      </div>
      {data.batches.length > 0 && (
        <table className="mt-3 w-full text-sm2">
          <thead><tr className="text-left text-xs2 text-muted"><th className="py-1.5">{t("File")}</th><th>{t("Rows")}</th><th>{t("Made")}</th><th>{t("Status")}</th><th /></tr></thead>
          <tbody>{data.batches.map((b) => (
            <tr key={b.id} style={{ borderTop: "1px solid var(--border)" }}>
              <td className="mono py-1.5">{b.number}</td><td className="tabular-nums">{b.rows}</td><td className="text-muted">{when(b.made_at, lang)}</td>
              <td><span className={b.status === "ready" ? "badge-warning" : "badge-success"}>
                {b.status === "ready" ? t("Not uploaded") : b.status === "uploaded" ? t("Uploaded · {n} NIC numbers", { n: b.numbered }) : t("NIC numbers recorded")}</span></td>
              <td className="space-x-2 whitespace-nowrap text-right">
                <a className="btn-ghost" href={`/api/v1/settings/echallan/batches/${b.id}/file`}>{t("Download")}</a>
                {b.status === "ready" && <button className="btn-secondary" onClick={() => run(() => adminApi.nicUploaded(b.id), t("Recorded as uploaded."))}>{t("I uploaded it")}</button>}
                {b.status !== "ready" && <button className="btn-ghost" onClick={() => setNumbersFor(b.id)}>{t("NIC numbers…")}</button>}
              </td>
            </tr>))}</tbody>
        </table>
      )}
      {numbersFor && (
        <div className="mt-3">
          <label className="text-sm2">{t("NIC's export for this file (CSV with our challan number and NIC's)")}
            <input type="file" accept=".csv,text/csv" className="mt-1 block text-sm2" onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const text = await f.text();
              await run(async () => {
                const r = await adminApi.nicNumbers(numbersFor, text);
                setMsg(t("{n} NIC numbers recorded", { n: r.recorded }) + (r.not_in_this_file.length ? `; ${t("not in this file: {list}", { list: r.not_in_this_file.join(", ") })}` : "") + ".");
              }, "");
              setNumbersFor(null);
            }} />
          </label>
        </div>
      )}
      {msg && <p className="mt-2 text-sm2" role="status">{msg}</p>}
    </div>
  );
}

export function OutboxTab() {
  const t = useT();
  const lang = useLang();
  const fn = useCallback(() => adminApi.outbox(), []);
  const { data, load } = useLoad(fn);
  const [msg, setMsg] = useState<string | null>(null);
  const NAMES: Record<string, string> = { echallan: "Challans to NIC e-Challan", sms: "Messages (WhatsApp or SMS)" };
  const ABOUT: Record<string, string> = { warning: "Warning", challan: "Challan", report: "Report update", alert: "Camera alert" };
  return (
    <div>
      <p className="subtle">{t("Everything that leaves the system waits here until its connection is live. Nothing is dropped.")}</p>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        {Object.keys(NAMES).map((k) => {
          const rows = data?.counts.filter((c) => c.kind === k) ?? [];
          return (
            <div key={k} className="card p-4">
              <div className="label">{t(NAMES[k] ?? k)}</div>
              {rows.length === 0 ? <div className="text-muted">{t("Nothing yet")}</div> : rows.map((r) => <div key={r.status} className="text-sm2"><span className="text-2xl font-semibold tabular-nums">{r.count}</span> {t(r.status)}</div>)}
              {data?.notes[k] && <div className="mt-1 text-xs2 text-muted">{data.notes[k]}</div>}
            </div>
          );
        })}
      </div>
      <button className="btn-secondary mt-4" onClick={async () => { const r = await adminApi.dispatch(); setMsg(t("{sent} sent, {held} still waiting", { sent: r.sent, held: r.held }) + (r.failed ? `, ${t("{n} cannot be sent", { n: r.failed })}` : "") + "."); load(); }}>{t("Try sending now")}</button>
      {msg && <span className="ml-3 text-sm2 text-muted">{msg}</span>}
      <NicFiles onChange={load} />
      <NicPayments />
      <p className="mt-4 text-xs2 text-muted">{t("Messages go through Indicus Chat & Messaging every minute. Who they went to and what they said is not shown here; it is in Indicus's message log.")}</p>
      {data && data.recent.length > 0 && (
        <div className="card mt-2 overflow-hidden p-0">
          <table className="w-full text-sm2">
            <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
              {["Queued", "What", "Number", "Status", "Delivery", "Note"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h && t(h)}</th>)}
            </tr></thead>
            <tbody>
              {data.recent.map((m) => (
                <tr key={m.id} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td className="whitespace-nowrap px-4 py-2 text-muted">{when(m.created_at, lang)}</td>
                  <td className="px-4 py-2">{m.kind === "echallan" ? t("To NIC e-Challan") : t(ABOUT[m.about] ?? m.about)}</td>
                  <td className="mono px-4 py-2">{m.number ?? ""}</td>
                  <td className="px-4 py-2"><span className={m.status === "sent" ? "badge-success" : m.status === "failed" ? "badge-danger" : "badge-warning"}>{t(m.status)}</span></td>
                  <td className="px-4 py-2">{m.delivery ? `${t(m.delivery)}${m.channel ? ` (${m.channel === "whatsapp" ? "WhatsApp" : "SMS"})` : ""}` : ""}</td>
                  <td className="px-4 py-2 text-xs2 text-muted">{m.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// --- audit -----------------------------------------------------------------------

const ACTION: Record<string, string> = {
  "officer.login": "Signed in", "officer.login_failed": "Failed sign-in", "officer.created": "Account created",
  "officer.updated": "Account changed", "officer.password_reset": "Password reset", "officer.password_changed": "Password changed",
  "case.created": "Case created", "case.plate_checked": "Plate checked", "case.approve": "Case approved", "case.reject": "Case rejected",
  "case.more_evidence": "More evidence asked", "challan.generated": "Challan prepared", "warning.generated": "Warning prepared",
  "evidence.viewed": "Evidence opened", "case.opened": "Case opened", "report.opened": "Report opened",
  "appeal.statement_read": "Owner's appeal read", "repeat_offenders.viewed": "Repeat offenders listed", "report.submitted": "Citizen report received", "report.warn": "Report: warning",
  "report.not_actionable": "Report closed", "appeal.submitted": "Appeal received", "appeal.upheld": "Appeal: upheld",
  "appeal.cancelled": "Appeal: challan cancelled", "integration.updated": "Connection changed", "integration.tested": "Connection tested",
  "feature.updated": "Module switched", "policy.updated": "Rule changed", "area.programme_set": "Study area set",
  "patrol.plan_viewed": "Patrol plan viewed", "data.imported": "Data loaded",
  "camera.created": "Camera added", "camera.updated": "Camera changed", "camera.surveyed": "Camera position surveyed",
  "case.ai_checked": "AI second look", "case.reopened": "Reopened after AI clearing",
  "report.forensics_checked": "Photo forensic check",
  "rewards.swept": "Rewards checked", "rewards.batch_made": "Reward payment list made", "rewards.paid": "Rewards marked paid",
  "reward.claimed": "Reward claimed by reporter", "camera.silent": "Camera went silent", "camera.back": "Camera back", "helpline.lookup": "Helpline bot looked something up",
};

export function AuditTab() {
  const t = useT();
  const lang = useLang();
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [check, setCheck] = useState<{ ok: boolean; entries: number; first_bad_seq: number | null } | null>(null);
  const more = useCallback(async (before?: number) => {
    const r = await adminApi.audit(before);
    setRows((x) => (before ? [...x, ...r.entries] : r.entries));
    setNext(r.next_before);
  }, []);
  useEffect(() => { more(); }, [more]);

  return (
    <div>
      <div className="flex flex-wrap items-center gap-3">
        <button className="btn-secondary" onClick={async () => setCheck(await adminApi.verify())}><ShieldCheck size={15} />{" "}{t("Check the chain")}</button>
        {check && (check.ok
          ? <span className="text-sm2" style={{ color: "var(--jade)" }}>{t("All {n} entries intact. Nothing has been changed or removed.", { n: check.entries })}</span>
          : <span className="text-sm2 text-danger">{t("Entry {n} has been altered. Report this.", { n: check.first_bad_seq ?? "?" })}</span>)}
      </div>
      <div className="card mt-4 overflow-hidden p-0">
        <table className="w-full text-sm2">
          <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
            {["#", "When (IST)", "What", "Details"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h && t(h)}</th>)}
          </tr></thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.seq} style={{ borderBottom: "1px solid var(--border)" }}>
                <td className="mono px-4 py-2 text-muted">{e.seq}</td>
                <td className="whitespace-nowrap px-4 py-2 tabular-nums">{when(e.at, lang)}</td>
                <td className="px-4 py-2">{t(ACTION[e.action] ?? e.action)}</td>
                <td className="px-4 py-2 text-xs2 text-muted">
                  {Object.entries(e.detail).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {next && <button className="btn-ghost mt-3" onClick={() => more(next)}>{t("Older entries")}</button>}
    </div>
  );
}

// --- cameras: the location register ---------------------------------------------------

const KIND_NAME: Record<string, string> = {
  fixed: "Pole camera", cctv: "City CCTV", vehicle: "Patrol vehicle / bus", bodycam: "Body camera",
  drone: "Drone", toll: "Toll plaza", demo: "Demo",
};

export function CamerasTab() {
  const t = useT();
  const lang = useLang();
  const { officer, areas } = useOfficer();
  const fn = useCallback(() => adminApi.cameras(), []);
  const { data, error, load } = useLoad(fn);
  const [surveying, setSurveying] = useState<CameraRow | null>(null);
  const [drawing, setDrawing] = useState<CameraRow | null>(null);
  const [junction, setJunction] = useState<CameraRow | null>(null);
  const [adding, setAdding] = useState(false);
  const zones = areas.filter((a) => a.level === "zone");
  const writer = can(officer, "camera:write");

  return (
    <div>
      <div className="flex items-start justify-between gap-4">
        <p className="subtle">
          {t("Every device and where it is. A challan states this position in court, so it is surveyed by an officer standing at the camera. Mobile devices (vehicles, body cameras) have no fixed position: each frame carries its own GPS.")}
        </p>
        {writer && <button className="btn-primary shrink-0" onClick={() => setAdding(!adding)}><Plus size={15} />{" "}{t("Add camera")}</button>}
      </div>
      {adding && <NewCamera zones={zones} onDone={() => { setAdding(false); load(); }} />}
      {surveying && <Survey cam={surveying} onDone={() => { setSurveying(null); load(); }} />}
      {drawing && <LaneEditor cam={drawing} onClose={() => setDrawing(null)} onSaved={load} />}
      {junction && <JunctionEditor cam={junction} onClose={() => setJunction(null)} onSaved={load} />}
      {error && <p className="mt-3 text-danger">{error}</p>}
      <div className="card mt-4 overflow-hidden p-0">
        <table className="w-full text-sm2">
          <thead><tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
            {["Camera", "Kind", "Area", "Position", "Surveyed", "Rule 167A", "Lanes", "Junction", ""].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h && t(h)}</th>)}
          </tr></thead>
          <tbody>
            {data?.map((c) => (
              <tr key={c.id} style={{ borderBottom: "1px solid var(--border)" }}>
                <td className="px-4 py-2.5"><div className="mono font-medium">{c.id}</div><div className="text-xs2 text-muted">{c.place}</div></td>
                <td className="px-4 py-2.5">{t(KIND_NAME[c.kind] ?? c.kind)}</td>
                <td className="mono px-4 py-2.5">{c.jurisdiction_path}</td>
                <td className="px-4 py-2.5">
                  {c.location_status === "per_frame_gps" ? <span className="badge-info">{t("GPS on every frame")}</span>
                    : c.location_status === "surveyed" ? (
                      <><span className="mono">{c.lat?.toFixed(5)}, {c.lon?.toFixed(5)}</span><span className="text-muted"> ±{c.accuracy_m} m</span>
                        {c.road && <div className="text-xs2 text-muted">{c.road}{c.heading_deg != null && ` · facing ${Math.round(c.heading_deg)}°`}</div>}</>
                    ) : <span className="badge-warning">{t("Not surveyed: no challans")}</span>}
                </td>
                <td className="px-4 py-2.5 text-xs2 text-muted">
                  {c.surveyed_at ? <>{when(c.surveyed_at, lang)}<br />{c.surveyed_by ?? c.note ?? ""}</> : "—"}
                </td>
                <td className="px-4 py-2.5 text-xs2">{c.device_approval_ref ?? <span className="text-muted">{t("Not recorded")}</span>}</td>
                <td className="px-4 py-2.5 text-xs2">
                  {c.mobile ? <span className="text-muted">{t("From the vehicle's movement")}</span>
                    : c.lanes?.length ? t("{n} drawn", { n: c.lanes.length }) : <span className="badge-warning">{t("None: no wrong-side checks")}</span>}
                </td>
                <td className="px-4 py-2.5 text-xs2">
                  {c.mobile ? <span className="text-muted">—</span> : junctionText(c, t)}
                </td>
                <td className="whitespace-nowrap px-4 py-2.5 text-right">
                  {writer && !c.mobile && <button className="btn-secondary mr-1" onClick={() => setDrawing(c)}>{t("Lanes")}</button>}
                  {writer && !c.mobile && <button className="btn-secondary mr-1" onClick={() => setJunction(c)}>{t("Junction")}</button>}
                  {writer && !c.mobile && <button className="btn-secondary" onClick={() => setSurveying(c)}>{c.surveyed_at ? t("Re-survey") : t("Survey")}</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function junctionText(c: CameraRow, t: ReturnType<typeof useT>): React.ReactNode {
  const z = c.zones ?? {};
  const parts = [z.stop_line && t("stop line + signal"), z.no_parking?.length && t("{n} no-parking ({min} min)", { n: z.no_parking.length, min: z.no_parking_minutes ?? "" })].filter(Boolean);
  return parts.length ? parts.join(", ") : <span className="text-muted">{t("Not marked")}</span>;
}

function Survey({ cam, onDone }: { cam: CameraRow; onDone: () => void }) {
  const t = useT();
  const [f, setF] = useState({ lat: "", lon: "", accuracy_m: "", heading_deg: cam.heading_deg?.toString() ?? "", road: cam.road ?? "", note: "" });
  const [gps, setGps] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  /** Watches the GPS until it settles (15 m or better, or 45 seconds), keeping the best reading. */
  function fromGps() {
    if (!("geolocation" in navigator)) return setGps(t("This device has no GPS. Type the position from a survey instrument."));
    let best: GeolocationPosition | null = null;
    setGps(t("Waiting for the GPS to settle… stand at the camera, in the open."));
    const id = navigator.geolocation.watchPosition((p) => {
      if (!best || p.coords.accuracy < best.coords.accuracy) best = p;
      setF((x) => ({ ...x, lat: best!.coords.latitude.toFixed(6), lon: best!.coords.longitude.toFixed(6), accuracy_m: best!.coords.accuracy.toFixed(1) }));
      setGps(t(best.coords.accuracy <= 15 ? "Best so far ±{m} m: good enough to save." : "Best so far ±{m} m. Keep waiting.", { m: best.coords.accuracy.toFixed(0) }));
      if (best.coords.accuracy <= 5) navigator.geolocation.clearWatch(id);
    }, (e) => setGps(e.code === e.PERMISSION_DENIED ? t("Location is not allowed for this site in the browser.") : t("No GPS reading.")),
    { enableHighAccuracy: true, maximumAge: 0, timeout: 45000 });
    setTimeout(() => navigator.geolocation.clearWatch(id), 45000);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await adminApi.surveyCamera(cam.id, {
        lat: Number(f.lat), lon: Number(f.lon), accuracy_m: Number(f.accuracy_m),
        heading_deg: f.heading_deg === "" ? null : Number(f.heading_deg), road: f.road || null, note: f.note || null,
      });
      onDone();
    } catch (err) { setError(err instanceof Error ? err.message : t("Could not save.")); }
  }

  return (
    <form onSubmit={save} className="card mt-3 space-y-3 p-4">
      <div className="font-medium">{t("Survey {id}", { id: cam.id })} <span className="text-muted">· {cam.place}</span></div>
      <button type="button" className="btn-secondary" onClick={fromGps}><Crosshair size={15} />{" "}{t("Use this phone's GPS")}</button>
      {gps && <p className="text-sm2 text-muted">{gps}</p>}
      <div className="grid gap-3 sm:grid-cols-3">
        <div><label className="label">{t("Latitude")}</label><input className="input mono" value={f.lat} onChange={set("lat")} placeholder="23.364120" required /></div>
        <div><label className="label">{t("Longitude")}</label><input className="input mono" value={f.lon} onChange={set("lon")} placeholder="85.326010" required /></div>
        <div><label className="label">{t("Accuracy (m)")}</label><input className="input" value={f.accuracy_m} onChange={set("accuracy_m")} placeholder={t("15 or better")} required /></div>
        <div><label className="label">{t("Facing (degrees from north)")}</label><input className="input" value={f.heading_deg} onChange={set("heading_deg")} placeholder={t("e.g. 180 = facing south")} /></div>
        <div className="sm:col-span-2"><label className="label">{t("Road")}</label><input className="input" value={f.road} onChange={set("road")} placeholder={t("e.g. Main Road, near Firayalal Chowk")} /></div>
      </div>
      <div><label className="label">{t("Note")}</label><input className="input" value={f.note} onChange={set("note")} placeholder={t("e.g. Pole on the north side, 3 m from the kerb")} maxLength={300} /></div>
      {error && <p className="text-danger" role="alert">{error}</p>}
      <p className="text-xs2 text-muted">{t("Saved with your name and the time. Cases already recorded keep the position they were recorded with.")}</p>
      <div className="flex gap-2"><button className="btn-primary">{t("Save position")}</button><button type="button" className="btn-ghost" onClick={onDone}>{t("Cancel")}</button></div>
    </form>
  );
}

function NewCamera({ zones, onDone }: { zones: { path: string; name: string }[]; onDone: () => void }) {
  const t = useT();
  const [f, setF] = useState({ id: "", name: "", place: "", kind: "fixed", jurisdiction_path: zones[0]?.path ?? "", device_approval_ref: "" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try { await adminApi.createCamera(f); onDone(); } catch (err) { setError(err instanceof Error ? err.message : t("Could not add it.")); }
  }
  return (
    <form onSubmit={submit} className="card mt-3 grid gap-3 p-4 sm:grid-cols-3">
      <div><label className="label">{t("Camera ID")}</label><input className="input mono uppercase" value={f.id} onChange={set("id")} placeholder="RNC-FIRAYALAL-01" required /></div>
      <div><label className="label">{t("Name")}</label><input className="input" value={f.name} onChange={set("name")} required /></div>
      <div><label className="label">{t("Place")}</label><input className="input" value={f.place} onChange={set("place")} placeholder={t("Firayalal Chowk, towards Lalpur")} required /></div>
      <div><label className="label">{t("Kind")}</label>
        <select className="input" value={f.kind} onChange={set("kind")}>{Object.entries(KIND_NAME).filter(([k]) => k !== "demo").map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
      <div><label className="label">{t("Zone")}</label>
        <select className="input" value={f.jurisdiction_path} onChange={set("jurisdiction_path")}>{zones.map((z) => <option key={z.path} value={z.path}>{z.name}</option>)}</select></div>
      <div><label className="label">{t("Rule 167A approval")}</label><input className="input" value={f.device_approval_ref} onChange={set("device_approval_ref")} placeholder={t("State notification no.")} /></div>
      {error && <p className="text-danger sm:col-span-3">{error}</p>}
      <div className="sm:col-span-3"><button className="btn-primary">{t("Add camera")}</button></div>
    </form>
  );
}
