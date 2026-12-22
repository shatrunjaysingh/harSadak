"use client";

import { useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { api } from "@/lib/api";

export default function AccountPage() {
  const { officer } = useOfficer();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (next !== again) return setMsg({ ok: false, text: "The two new passwords are different." });
    try {
      await api.changePassword(current, next);
      setCurrent(""); setNext(""); setAgain("");
      if (officer.must_change_password) window.location.href = "/cases";
      else setMsg({ ok: true, text: "Password changed. You are signed out everywhere else." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Could not change it." });
    }
  }

  return (
    <div className="animate-fade max-w-md">
      <h1 className="h-page">{officer.must_change_password ? "Choose your password" : "Password"}</h1>
      <p className="subtle mt-1">
        {officer.must_change_password
          ? "Your account was set up with a temporary password. Choose your own before you start."
          : "At least 10 characters. A short sentence is easiest to remember and hardest to guess."}
      </p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <div><label className="label" htmlFor="cur">{officer.must_change_password ? "Temporary password" : "Current password"}</label>
          <input id="cur" type="password" className="input" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required /></div>
        <div><label className="label" htmlFor="new">New password</label>
          <input id="new" type="password" className="input" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} minLength={10} required /></div>
        <div><label className="label" htmlFor="again">New password again</label>
          <input id="again" type="password" className="input" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} required /></div>
        {msg && <p className={`text-sm2 ${msg.ok ? "" : "text-danger"}`} role="alert" style={msg.ok ? { color: "var(--jade)" } : undefined}>{msg.text}</p>}
        <button className="btn-primary w-full">Change password</button>
      </form>
    </div>
  );
}
