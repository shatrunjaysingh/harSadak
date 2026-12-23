"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { BAND_BADGE, STATUS_BADGE, when } from "@/lib/format";
import { STATUS_LABEL, VIOLATION_LABEL, api, type CaseSummary } from "@/lib/api";
import { useLang, useT } from "@/lib/i18n";

const TABS = [
  { key: "needs_plate,ready_for_review,more_evidence", label: "To review" },
  { key: "challan_issued,approved,warning_issued", label: "Approved" },
  { key: "rejected", label: "Rejected" },
  { key: "ai_cleared", label: "Cleared by AI" },
  { key: "", label: "All" },
];

export default function CasesPage() {
  const { area } = useOfficer();
  const t = useT();
  const lang = useLang();
  const [tab, setTab] = useState(TABS[0].key);
  const [rows, setRows] = useState<CaseSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setRows(null);
    api.cases({ status: tab || undefined, area: area || undefined }).then(setRows, (e) => setError(e.message));
  }, [tab, area]);

  return (
    <div className="animate-fade">
      <h1 className="h-page">{t("Cases")}</h1>
      <p className="subtle mt-1">{t("Each one was found by a camera and waits for an officer. Nothing is issued until you approve it.")}</p>

      <div className="seg mt-5 inline-flex">
        {TABS.map((x) => (
          <button key={x.label} aria-pressed={tab === x.key} onClick={() => setTab(x.key)} className="filter-chip">
            {t(x.label)}
          </button>
        ))}
      </div>

      {error && <p className="mt-4 text-danger">{error}</p>}

      <div className="card mt-4 overflow-hidden p-0">
        <table className="w-full text-sm2">
          <thead>
            <tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
              <th className="px-4 py-2.5 font-medium">{t("Case")}</th>
              <th className="px-4 py-2.5 font-medium">{t("Violation")}</th>
              <th className="px-4 py-2.5 font-medium">{t("Where")}</th>
              <th className="px-4 py-2.5 font-medium">{t("When (IST)")}</th>
              <th className="px-4 py-2.5 font-medium">{t("Plate")}</th>
              <th className="px-4 py-2.5 font-medium">{t("Confidence")}</th>
              <th className="px-4 py-2.5 font-medium">{t("Status")}</th>
            </tr>
          </thead>
          <tbody>
            {rows?.map((c) => (
              <tr key={c.id} className="hover:bg-[var(--raised)]" style={{ borderBottom: "1px solid var(--border)" }}>
                <td className="px-4 py-2.5">
                  <Link href={`/cases/${c.id}`} className="mono font-medium" style={{ color: "var(--accent)" }}>
                    {c.number}
                  </Link>
                </td>
                <td className="px-4 py-2.5">{t(VIOLATION_LABEL[c.violation] ?? c.violation)}</td>
                <td className="px-4 py-2.5">{c.place}</td>
                <td className="px-4 py-2.5 tabular-nums">{when(c.observed_at, lang)}</td>
                <td className="mono px-4 py-2.5">{c.plate ?? <span className="text-muted">—</span>}</td>
                <td className="px-4 py-2.5">
                  <span className={BAND_BADGE[c.confidence_band]}>{t(c.confidence_band)}</span>
                </td>
                <td className="px-4 py-2.5">
                  <span className={STATUS_BADGE[c.status] ?? "badge"}>{t(STATUS_LABEL[c.status] ?? c.status)}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows && rows.length === 0 && <p className="px-4 py-10 text-center subtle">{t("No cases here.")}</p>}
        {!rows && !error && <p className="px-4 py-10 text-center subtle">{t("Loading…")}</p>}
      </div>
    </div>
  );
}
