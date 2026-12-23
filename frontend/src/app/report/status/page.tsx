"use client";

import Link from "next/link";
import { useState } from "react";
import { Wordmark } from "@/components/Logo";
import { publicApi, type ReporterReward } from "@/lib/api";

const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;

/**
 * Hindi for what the server says, keyed by its English. The server keeps the English
 * (backend/app/api/v1/reports.py STATUS_FOR_REPORTER and its errors); anything not listed here is shown in English only.
 */
const HI_SERVER: Record<string, string> = {
  "Received. An officer will look at it.": "मिल गई है। एक अधिकारी इसे देखेंगे।",
  "An officer reviewed it and a warning is being sent to the vehicle owner. Thank you.":
    "एक अधिकारी ने इसे देख लिया है और वाहन मालिक को चेतावनी भेजी जा रही है। धन्यवाद।",
  "An officer reviewed it but could not act on it this time. Thank you for reporting.":
    "एक अधिकारी ने इसे देखा, पर इस बार इस पर कार्रवाई नहीं हो सकी। सूचना देने के लिए धन्यवाद।",
  "An officer reviewed it and sent it to another officer to decide on a challan. Thank you.":
    "एक अधिकारी ने इसे देखा और चालान पर निर्णय के लिए दूसरे अधिकारी को भेज दिया है। धन्यवाद।",
  "An officer is working on it.": "एक अधिकारी इस पर काम कर रहे हैं।",
  "No report with that reference and key.": "इस संदर्भ संख्या और कुंजी से कोई रिपोर्ट नहीं मिली।",
  "Too many reports from here. Try again later.": "यहाँ से बहुत अधिक अनुरोध आए हैं। कुछ देर बाद फिर कोशिश करें।",
  "There is no reward to claim on this report.": "इस रिपोर्ट पर दावा करने के लिए कोई पुरस्कार नहीं है।",
  "Enter a UPI ID like name@bank.": "name@bank जैसा UPI ID लिखें।",
  "Could not check.": "जाँच नहीं हो सकी।",
  "Could not claim.": "दावा नहीं हो सका।",
};

/** A server sentence in Hindi, with the English under it; English alone if there is no Hindi for it. */
function Both({ en, className = "" }: { en: string; className?: string }) {
  const hi = HI_SERVER[en];
  return (
    <div className={className}>
      {hi && <p lang="hi" className="font-medium">{hi}</p>}
      <p className={hi ? "text-sm2 text-muted" : ""}>{en}</p>
    </div>
  );
}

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
          <p lang="hi" className="text-xs2">
            {r.claim_by} तक दावा करें। आपका UPI ID सुरक्षित (एन्क्रिप्ट) रखा जाता है, केवल इस पुरस्कार के भुगतान के लिए उपयोग होता है,
            और भुगतान के बाद मिटा दिया जाता है। हम कभी PIN, पासवर्ड या OTP नहीं माँगते: जो माँगे, वह हम नहीं हैं।
          </p>
          <p className="text-xs2 text-muted">
            Claim by {r.claim_by}. Your UPI ID is kept encrypted, used only to pay this reward, and deleted once it is paid.
            We never ask for a PIN, password or OTP: anyone who does is not us.
          </p>
          <button className="btn-primary w-full" disabled={busy}>दावा करें / Claim</button>
          {err && <div className="text-danger" role="alert"><Both en={err} /></div>}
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
        <h1 className="h-page mt-6"><span lang="hi">रिपोर्ट की स्थिति</span> / Check a report</h1>
        <p className="subtle mt-1"><span lang="hi">रिपोर्ट भेजते समय मिली संदर्भ संख्या और कुंजी लिखें।</span> Enter the reference and key you were given.</p>
        <form onSubmit={check} className="mt-6 space-y-4">
          <div>
            <label className="label" htmlFor="ref"><span lang="hi">संदर्भ संख्या</span> / Reference</label>
            <input id="ref" className="input mono uppercase" value={reference} onChange={(e) => setReference(e.target.value)} maxLength={16} required />
          </div>
          <div>
            <label className="label" htmlFor="key"><span lang="hi">कुंजी</span> / Key</label>
            <input id="key" className="input mono" value={key} onChange={(e) => setKey(e.target.value)} maxLength={64} required autoComplete="off" />
          </div>
          <button className="btn-primary w-full"><span lang="hi">स्थिति देखें</span> / Check</button>
        </form>
        <p className="mt-3 text-xs2 text-muted">
          <span lang="hi">कुंजी किसी को न बताएँ।</span> Keep the key private. <Link href="/report" className="underline">
          <span lang="hi">नई रिपोर्ट भेजें</span> / Send a new report</Link>
        </p>
        {result && (
          <div className="card mt-5 p-4">
            <div className="label"><span lang="hi">स्थिति</span> / Status</div>
            <Both en={result} />
          </div>
        )}
        {reward && <RewardBox r={reward} onClaim={async (upi) => setReward((await publicApi.claimReward(reference, key, upi)).reward)} />}
        {error && <div className="mt-4 text-danger" role="alert"><Both en={error} /></div>}
      </div>
    </div>
  );
}
