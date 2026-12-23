"use client";

import Link from "next/link";
import { useState } from "react";
import { Wordmark } from "@/components/Logo";
import { publicApi, type ReporterReward } from "@/lib/api";

const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;

/** What the reporter is told about their reward, in Hindi and English. */
function RewardBox({ r, onClaim }: { r: ReporterReward; onClaim: (upi: string) => Promise<void> }) {
  const [upi, setUpi] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const line: Record<ReporterReward["status"], [string, string]> = {
    earned: [`आपको ${inr(r.amount_inr)} का पुरस्कार मिला है।`, `You have earned a reward of ${inr(r.amount_inr)}.`],
    claimed: ["आपका दावा मिल गया है। भुगतान राज्य के कार्यालय से होगा।", "Your claim is in. The state's paying office will pay it."],
    in_batch: ["भुगतान की सूची में है।", "It is on a payment list."],
    paid: [`${inr(r.amount_inr)} आपके UPI ID पर भेज दिए गए (${r.paid_at})। धन्यवाद।`, `${inr(r.amount_inr)} was paid to your UPI ID on ${r.paid_at}. Thank you.`],
    void: ["चालान अपील में रद्द हुआ, इसलिए पुरस्कार नहीं मिलेगा।", "The challan was cancelled on appeal, so there is no reward."],
    lapsed: ["दावे का समय निकल गया।", "The time to claim it has passed."],
  };
  const [hi, en] = line[r.status];
  async function claim(e: React.FormEvent) {
    e.preventDefault();
    setErr(null);
    setBusy(true);
    try { await onClaim(upi); } catch (x) { setErr(x instanceof Error ? x.message : "Could not claim."); } finally { setBusy(false); }
  }
  return (
    <div className="card mt-4 p-4" style={{ borderLeft: "3px solid var(--success)" }}>
      <div className="label">पुरस्कार / Reward</div>
      <p lang="hi" className="font-medium">{hi}</p>
      <p className="text-sm2 text-muted">{en}</p>
      {r.status === "earned" && (
        <form onSubmit={claim} className="mt-3 space-y-2">
          <label className="label" htmlFor="upi">UPI ID</label>
          <input id="upi" className="input mono" value={upi} onChange={(e) => setUpi(e.target.value)} placeholder="name@bank"
            maxLength={100} required autoComplete="off" inputMode="email" />
          <p className="text-xs2 text-muted">
            Claim by {r.claim_by}. Your UPI ID is kept encrypted, used only to pay this reward, and deleted once it is paid.
            We never ask for a PIN, password or OTP: anyone who does is not us.
          </p>
          <button className="btn-primary w-full" disabled={busy}>दावा करें / Claim</button>
          {err && <p className="text-danger">{err}</p>}
        </form>
      )}
    </div>
  );
}

export default function StatusPage() {
  const [reference, setReference] = useState("");
  const [key, setKey] = useState("");
  const [result, setResult] = useState<string | null>(null);
  const [reward, setReward] = useState<ReporterReward | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function check(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    setReward(null);
    try {
      const s = await publicApi.status(reference, key);
      setResult(s.message);
      setReward(s.reward);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not check.");
    }
  }

  return (
    <div className="min-h-screen px-5 py-6">
      <div className="mx-auto max-w-md">
        <Link href="/report"><Wordmark size={30} /></Link>
        <h1 className="h-page mt-6">Check a report</h1>
        <p className="subtle mt-1">Enter the reference and key you were given.</p>
        <form onSubmit={check} className="mt-6 space-y-4">
          <div>
            <label className="label" htmlFor="ref">Reference</label>
            <input id="ref" className="input mono uppercase" value={reference} onChange={(e) => setReference(e.target.value)} maxLength={16} required />
          </div>
          <div>
            <label className="label" htmlFor="key">Key</label>
            <input id="key" className="input mono" value={key} onChange={(e) => setKey(e.target.value)} maxLength={64} required autoComplete="off" />
          </div>
          <button className="btn-primary w-full">Check</button>
        </form>
        {result && <div className="card mt-5 p-4">{result}</div>}
        {reward && <RewardBox r={reward} onClaim={async (upi) => setReward((await publicApi.claimReward(reference, key, upi)).reward)} />}
        {error && <p className="mt-4 text-danger">{error}</p>}
      </div>
    </div>
  );
}
