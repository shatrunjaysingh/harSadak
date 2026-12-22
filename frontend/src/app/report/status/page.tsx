"use client";

import Link from "next/link";
import { useState } from "react";
import { Wordmark } from "@/components/Logo";
import { publicApi } from "@/lib/api";

export default function StatusPage() {
  const [reference, setReference] = useState("");
  const [key, setKey] = useState("");
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function check(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    try {
      setResult((await publicApi.status(reference, key)).message);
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
        {error && <p className="mt-4 text-danger">{error}</p>}
      </div>
    </div>
  );
}
