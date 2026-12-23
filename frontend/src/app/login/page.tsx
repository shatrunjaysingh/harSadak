"use client";

import { MapPinned, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Wordmark } from "@/components/Logo";
import { RoadScene } from "@/components/RoadScene";
import { api } from "@/lib/api";
import { LangSwitch, useT } from "@/lib/i18n";

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [needCode, setNeedCode] = useState(false);
  const [code, setCode] = useState("");
  const idle = params?.get("why") === "idle";
  const t = useT();

  function go() {
    // Only ever an in-app path: an absolute URL here would be an open redirect.
    const next = params?.get("next");
    router.push(next && next.startsWith("/") && !next.startsWith("//") ? next : "/cases");
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (needCode) {
        await api.twoStep(code);
        return go();
      }
      const r = await api.login(username.trim(), password);
      setPassword("");
      if ("two_step" in r && r.two_step === true) setNeedCode(true);
      else go();
    } catch (err) {
      setPassword("");
      setCode("");
      if (needCode && err instanceof Error && err.message.startsWith("Sign in again")) setNeedCode(false);
      setError(err instanceof Error ? err.message : t("Something went wrong."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen">
      <div
        className="relative hidden flex-1 flex-col justify-between overflow-hidden p-12 lg:flex"
        style={{ background: "var(--surface)", borderRight: "1px solid var(--border)" }}
      >
        <div
          aria-hidden
          className="animate-drift-a pointer-events-none absolute -inset-1/4"
          style={{ background: "radial-gradient(closest-side, var(--d-skill) 0%, transparent 70%)", opacity: 0.2, filter: "blur(60px)" }}
        />
        <div
          aria-hidden
          className="animate-drift-b pointer-events-none absolute -inset-1/4"
          style={{ background: "radial-gradient(closest-side, var(--d-connect) 0%, transparent 70%)", opacity: 0.2, filter: "blur(70px)" }}
        />

        <div className="animate-fade relative flex items-center gap-2">
          <Link href="/" aria-label="Home">
            <Wordmark size={40} />
          </Link>
        </div>

        <div className="relative max-w-md">
          <h1 className="animate-rise delay-1 text-3xl font-semibold leading-tight tracking-[-0.02em]">
            {t("Road rules on every road.")}
            <br />
            <span style={{ color: "var(--jade)" }}>{t("Every challan decided by an officer.")}</span>
          </h1>
          <p className="animate-rise delay-2 subtle mt-4 leading-relaxed">
            {t("The cameras find helmetless riding, triple riding and wrong-side driving, and prepare the case with its evidence. You check it, and you decide. Nothing is issued without you.")}
          </p>
          <div className="animate-rise delay-3 mt-8 flex justify-center lg:justify-start">
            <RoadScene size={250} />
          </div>
          <div className="animate-rise delay-4 animate-breathe mt-6 flex items-center gap-2">
            <ShieldCheck size={15} style={{ color: "var(--jade)" }} />
            <span className="text-base2" style={{ color: "var(--jade)" }}>
              {t("Owner details encrypted · every view on record")}
            </span>
          </div>
        </div>

        <p className="animate-fade delay-4 relative text-xs text-muted">{t("Transport and Traffic Police · officer access only")}</p>
      </div>

      <div className="flex flex-1 items-center justify-center p-8">
        <form onSubmit={submit} className="animate-rise w-full max-w-sm">
          <div className="mb-6 flex items-center justify-end gap-4 text-muted"><a href="/guide" className="text-xs2 underline">मार्गदर्शिका / Guide</a><LangSwitch className="text-muted" /></div>
          <div className="mb-8 lg:hidden">
            <Wordmark size={36} />
          </div>
          <h2 className="h-page">{needCode ? t("Enter your code") : t("Sign in")}</h2>
          <p className="subtle mt-1">{needCode ? t("Open your authenticator app and type the 6-digit code for this system.") : t("Welcome back, officer.")}</p>
          {idle && !needCode && <p className="mt-3 rounded p-2 text-sm2" style={{ background: "var(--raised)" }}>{t("You were signed out because the screen was not used for a while.")}</p>}

          {needCode ? (
            <div className="mt-6">
              <label className="label" htmlFor="code">{t("Code")}</label>
              <input id="code" className="input mono text-lg tracking-[0.3em]" inputMode="numeric" autoComplete="one-time-code"
                value={code} onChange={(e) => setCode(e.target.value)} maxLength={14} required autoFocus />
              <p className="mt-2 text-xs2 text-muted">{t("Lost your phone? Type one of your recovery codes instead, or ask your administrator to reset two-step sign-in.")}</p>
            </div>
          ) : (
          <div className="mt-6 space-y-4">
            <div>
              <label className="label" htmlFor="username">{t("Username")}</label>
              <input
                id="username"
                className="input"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                autoFocus
              />
            </div>
            <div>
              <label className="label" htmlFor="password">{t("Password")}</label>
              <input
                id="password"
                type="password"
                className="input"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
          </div>
          )}

          {error && <p className="mt-3 text-base2 text-danger" role="alert">{error}</p>}

          <button className="btn-primary mt-5 w-full" disabled={busy || (needCode ? code.length < 6 : !username || !password)}>
            {busy ? "…" : needCode ? t("Continue") : t("Sign in")}
          </button>

          <p className="mt-6 flex items-start gap-2 text-xs2 text-muted">
            <MapPinned size={14} className="mt-0.5 shrink-0" />
            {t("You will see cases only from the area your account is assigned to. Accounts are created by your department; there is no self sign-up.")}
          </p>
        </form>
      </div>
    </div>
  );
}
