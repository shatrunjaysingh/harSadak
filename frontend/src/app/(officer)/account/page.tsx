"use client";

import { useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { api, type Officer } from "@/lib/api";
import { useT } from "@/lib/i18n";

export default function AccountPage() {
  const { officer } = useOfficer();
  const t = useT();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (next !== again) return setMsg({ ok: false, text: t("The two new passwords are different.") });
    try {
      await api.changePassword(current, next);
      setCurrent(""); setNext(""); setAgain("");
      if (officer.must_change_password) window.location.href = "/cases";
      else setMsg({ ok: true, text: t("Password changed. You are signed out everywhere else.") });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : t("Could not change it.") });
    }
  }

  if (officer.must_set_up_two_step && !officer.must_change_password) {
    return (
      <div className="animate-fade max-w-md">
        <h1 className="h-page">{t("Set up two-step sign-in")}</h1>
        <p className="subtle mt-1">{t("Your department asks for a code from your phone at every sign-in. Set it up once; it takes two minutes.")}</p>
        <TwoStep officer={officer} />
      </div>
    );
  }

  return (
    <div className="animate-fade max-w-md">
      {!officer.must_change_password && (
        <>
          <h1 className="h-page">{t("Two-step sign-in")}</h1>
          <TwoStep officer={officer} />
        </>
      )}
      <h1 className={`h-page ${officer.must_change_password ? "" : "mt-10"}`}>{t(officer.must_change_password ? "Choose your password" : "Password")}</h1>
      <p className="subtle mt-1">
        {t(officer.must_change_password
          ? "Your account was set up with a temporary password. Choose your own before you start."
          : "At least 10 characters. A short sentence is easiest to remember and hardest to guess.")}
      </p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <div><label className="label" htmlFor="cur">{t(officer.must_change_password ? "Temporary password" : "Current password")}</label>
          <input id="cur" type="password" className="input" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required /></div>
        <div><label className="label" htmlFor="new">{t("New password")}</label>
          <input id="new" type="password" className="input" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} minLength={10} required /></div>
        <div><label className="label" htmlFor="again">{t("New password again")}</label>
          <input id="again" type="password" className="input" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} required /></div>
        {msg && <p className={`text-sm2 ${msg.ok ? "" : "text-danger"}`} role="alert" style={msg.ok ? { color: "var(--jade)" } : undefined}>{msg.text}</p>}
        <button className="btn-primary w-full">{t("Change password")}</button>
      </form>
    </div>
  );
}

/** Authenticator app codes after the password, with one-time recovery codes. */
function TwoStep({ officer }: { officer: Officer }) {
  const [setup, setSetup] = useState<{ secret: string; qr_svg: string } | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const t = useT();

  async function run(fn: () => Promise<void>) {
    setError(null);
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : t("Something went wrong.")); }
  }

  if (codes) {
    return (
      <div className="card mt-4 p-4">
        <div className="font-medium">{t("Your recovery codes")}</div>
        <p className="mt-1 text-sm2 text-muted">{t("Each works once, if your phone is lost. Write them down or print them, and keep them away from the phone. They are not shown again.")}</p>
        <div className="mono mt-3 grid grid-cols-2 gap-1.5 text-base2">{codes.map((c) => <span key={c}>{c}</span>)}</div>
        <div className="mt-4 flex gap-2">
          <button className="btn-secondary" onClick={() => window.print()}>{t("Print")}</button>
          <button className="btn-primary" onClick={() => { window.location.href = officer.must_set_up_two_step ? "/cases" : "/account"; }}>{t("I have kept them")}</button>
        </div>
      </div>
    );
  }

  if (officer.two_step) {
    return (
      <div className="card mt-4 space-y-3 p-4">
        <p className="text-sm2"><span className="badge-success">{t("On")}</span> {t("A code from your authenticator app is asked after your password.")} {t("Recovery codes left:")} <b>{officer.recovery_codes_left}</b>.</p>
        <div className="flex gap-2">
          <input className="input mono w-40" inputMode="numeric" placeholder={t("Code from the app")} value={code} onChange={(e) => setCode(e.target.value)} />
          <button className="btn-secondary" disabled={code.length < 6} onClick={() => run(async () => setCodes((await api.newRecoveryCodes(code)).recovery_codes))}>{t("New recovery codes")}</button>
        </div>
        {!officer.two_step_required && (
          <div className="flex gap-2">
            <input className="input w-40" type="password" autoComplete="current-password" placeholder={t("Your password")} value={password} onChange={(e) => setPassword(e.target.value)} />
            <button className="btn-ghost text-danger" disabled={!password} onClick={() => run(async () => { await api.twoStepDisable(password); window.location.reload(); })}>{t("Switch off")}</button>
          </div>
        )}
        {error && <p className="text-danger text-sm2" role="alert">{error}</p>}
      </div>
    );
  }

  return (
    <div className="card mt-4 space-y-3 p-4">
      {!setup ? (
        <>
          <p className="text-sm2">{t("After your password, you will type a 6-digit code from an authenticator app on your phone (Google Authenticator, Microsoft Authenticator or similar). A stolen password alone then cannot open your account.")}</p>
          <button className="btn-primary" onClick={() => run(async () => setSetup(await api.twoStepSetup()))}>{t("Set up")}</button>
        </>
      ) : (
        <>
          <p className="text-sm2"><b>1.</b> {t("In the authenticator app, add an account and scan this code.")}</p>
          {/* The QR is drawn by our server from the secret; nothing goes to an outside service. */}
          <div className="w-48 rounded bg-white p-2 [&>svg]:h-auto [&>svg]:w-full" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
          <p className="text-xs2 text-muted">{t("Cannot scan? Type this key in the app:")} <span className="mono select-all">{setup.secret}</span></p>
          <p className="text-sm2"><b>2.</b> {t("Type the 6-digit code the app now shows.")}</p>
          <div className="flex gap-2">
            <input className="input mono w-40 tracking-[0.2em]" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} maxLength={6} autoFocus />
            <button className="btn-primary" disabled={code.length !== 6} onClick={() => run(async () => setCodes((await api.twoStepEnable(code)).recovery_codes))}>{t("Switch on")}</button>
          </div>
        </>
      )}
      {error && <p className="text-danger text-sm2" role="alert">{error}</p>}
    </div>
  );
}
