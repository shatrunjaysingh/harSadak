"use client";

import { ExternalLink, Gavel, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Wordmark } from "@/components/Logo";
import { ownerApi } from "@/lib/api";
import { when } from "@/lib/format";

type Found = Awaited<ReturnType<typeof ownerApi.lookup>>;

/** Step 6 on the slide: the owner sees the evidence, pays, or appeals. */
export default function ChallanPage() {
  const [number, setNumber] = useState("");
  const [plate, setPlate] = useState("");
  const [c, setC] = useState<Found | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [statement, setStatement] = useState("");
  const [sent, setSent] = useState<string | null>(null);

  async function find(e: React.FormEvent) {
    e.preventDefault();
    setError(null); setC(null); setSent(null);
    try { setC(await ownerApi.lookup(number, plate)); } catch (err) { setError(err instanceof Error ? err.message : "Not found."); }
  }
  async function appeal(e: React.FormEvent) {
    e.preventDefault();
    try { setSent((await ownerApi.appeal(number, plate, reason, statement)).message); setC(await ownerApi.lookup(number, plate)); }
    catch (err) { setError(err instanceof Error ? err.message : "Could not send the appeal."); }
  }

  return (
    <div className="min-h-screen px-5 py-6">
      <div className="mx-auto max-w-xl">
        <Link href="/"><Wordmark size={30} /></Link>
        <h1 className="h-page mt-6">Your challan</h1>
        <p className="subtle mt-1">चालान देखें, भुगतान करें या अपील करें. See the evidence, pay, or appeal.</p>
        <form onSubmit={find} className="mt-5 grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
          <input className="input mono uppercase" placeholder="Challan number" value={number} onChange={(e) => setNumber(e.target.value)} required aria-label="Challan number" />
          <input className="input mono uppercase" placeholder="Vehicle number" value={plate} onChange={(e) => setPlate(e.target.value)} required aria-label="Vehicle number" />
          <button className="btn-primary">Open</button>
        </form>
        <p className="mt-2 text-xs2 text-muted">Both are needed, so nobody else can open your challan with the number alone. <Link className="underline" href="/privacy">How your data is used</Link>.</p>
        {error && <p className="mt-4 text-danger" role="alert">{error}</p>}

        {c && (
          <div className="animate-rise mt-6 space-y-4">
            {c.demo && <div className="badge-warning">Demonstration challan: not real, nothing to pay</div>}
            <div className="card p-4">
              <div className="flex items-center justify-between">
                <span className="mono font-semibold">{c.number}</span>
                <span className={c.status === "cancelled" ? "badge-success" : "badge-info"}>{c.status === "cancelled" ? "Cancelled" : "Issued"}</span>
              </div>
              <div className="mt-2 font-medium">{c.offence}</div>
              <div className="text-sm2 text-muted">{c.section}</div>
              <div className="mt-2 text-sm2">{c.place} · {when(c.observed_at)} IST</div>
              <div className="mt-1 text-sm2">Approved by {c.approved_by.designation}, badge {c.approved_by.badge_no}</div>
              <div className="mt-3 text-2xl font-semibold">₹{c.fine_inr.toLocaleString("en-IN")}</div>
            </div>
            <div className="card p-3">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={`data:image/jpeg;base64,${c.evidence.jpeg_base64}`} alt="Evidence" className="w-full rounded-md" />
              <p className="mt-2 flex items-center gap-1.5 text-xs2 text-muted"><ShieldCheck size={13} style={{ color: "var(--jade)" }} /> Faces are blurred. Fingerprint {c.evidence.sha256.slice(0, 16)}…</p>
            </div>
            {c.status === "issued" && (
              <a href={c.pay_url} target="_blank" rel="noopener noreferrer" className="btn-primary w-full">
                Pay on the government e-Challan site <ExternalLink size={14} />
              </a>
            )}
            {c.appeal ? (
              <div className="card p-4 text-sm2">
                <div className="label">Your appeal</div>
                {c.appeal.status === "open" ? "With an officer who did not issue the challan." : c.appeal.status === "cancelled" ? "Accepted: the challan is cancelled." : "Not accepted: the challan stands."}
                {c.appeal.note && <p className="mt-1 text-muted">Reason: {c.appeal.note}</p>}
              </div>
            ) : c.status === "issued" && (
              <form onSubmit={appeal} className="card space-y-3 p-4">
                <div className="flex items-center gap-2 font-medium"><Gavel size={16} /> Appeal</div>
                <select className="input" value={reason} onChange={(e) => setReason(e.target.value)} required aria-label="Reason">
                  <option value="">Why is this challan wrong?</option>
                  {Object.entries(c.appeal_reasons).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                </select>
                <textarea className="input" rows={3} maxLength={2000} placeholder="Explain (optional). Only the officer deciding sees this." value={statement} onChange={(e) => setStatement(e.target.value)} />
                <button className="btn-secondary w-full" disabled={!reason}>Send appeal</button>
              </form>
            )}
            {sent && <p className="text-sm2" style={{ color: "var(--jade)" }}>{sent}</p>}
          </div>
        )}
      </div>
    </div>
  );
}
