"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { adminApi, can, type AppealRow } from "@/lib/api";
import { when } from "@/lib/format";
import { useLang, useT } from "@/lib/i18n";

export default function AppealsPage() {
  const { officer } = useOfficer();
  const t = useT();
  const lang = useLang();
  const [rows, setRows] = useState<AppealRow[] | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => adminApi.appeals().then(setRows, (e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  async function decide(id: string, d: "upheld" | "cancelled") {
    setError(null);
    try { await adminApi.decideAppeal(id, d, notes[id] ?? ""); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : t("Could not record it.")); }
  }

  return (
    <div className="animate-fade max-w-5xl">
      <h1 className="h-page">{t("Appeals")}</h1>
      <p className="subtle mt-1">{t("Owners contesting a challan. An officer who did not approve the challan decides. The owner is told your reason.")}</p>
      {error && <p className="mt-3 text-danger" role="alert">{error}</p>}
      <div className="mt-5 space-y-3">
        {rows?.length === 0 && <p className="subtle">{t("No appeals.")}</p>}
        {rows?.map((a) => (
          <div key={a.id} className="card p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="mono font-medium">{a.challan}</span>
                <span className="text-muted"> · {t("case")} </span>
                <Link href={`/cases/${a.case_id}`} className="mono" style={{ color: "var(--accent)" }}>{a.case}</Link>
                <span className="text-muted"> · {when(a.created_at, lang)}</span>
              </div>
              <span className={a.status === "open" ? "badge-info" : a.status === "cancelled" ? "badge-success" : "badge"}>
                {t(a.status === "open" ? "Open" : a.status === "cancelled" ? "Challan cancelled" : "Challan upheld")}
              </span>
            </div>
            <p className="mt-2 font-medium">{t(a.reason)}</p>
            {a.statement && <p className="mt-1 rounded-md p-3 text-sm2" style={{ background: "var(--raised)" }}>{a.statement}</p>}
            {a.status === "open" ? (
              a.issued_by_me ? (
                <p className="mt-2 text-sm2 text-muted">{t("You approved this challan, so another officer must decide.")}</p>
              ) : can(officer, "case:decide") ? (
                <div className="mt-3 flex flex-wrap gap-2">
                  <input className="input flex-1" placeholder={t("Reason, told to the owner")} maxLength={300}
                    value={notes[a.id] ?? ""} onChange={(e) => setNotes({ ...notes, [a.id]: e.target.value })} />
                  <button className="btn-secondary" disabled={!notes[a.id]?.trim()} onClick={() => decide(a.id, "upheld")}>{t("Uphold challan")}</button>
                  <button className="btn-primary" disabled={!notes[a.id]?.trim()} onClick={() => decide(a.id, "cancelled")}>{t("Cancel challan")}</button>
                </div>
              ) : null
            ) : (
              <p className="mt-2 text-sm2 text-muted">{t("By {officer}:", { officer: a.decided_by ?? "" })} {a.note}</p>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
