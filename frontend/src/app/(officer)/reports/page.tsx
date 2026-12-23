"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { REPORT_STATUS, VIOLATION_LABEL, reportsApi, type ReportSummary } from "@/lib/api";
import { when } from "@/lib/format";
import { useLang, useT } from "@/lib/i18n";

const TABS = [
  { key: "submitted", label: "New" },
  { key: "warning_prepared", label: "Warned" },
  { key: "not_actionable", label: "Not actionable" },
  { key: "", label: "All" },
];
const BADGE: Record<string, string> = { submitted: "badge-info", warning_prepared: "badge-success", not_actionable: "badge" };

export default function ReportsPage() {
  const { area } = useOfficer();
  const t = useT();
  const lang = useLang();
  const [tab, setTab] = useState("submitted");
  const [rows, setRows] = useState<ReportSummary[] | null>(null);

  useEffect(() => {
    setRows(null);
    reportsApi.list({ status: tab || undefined, area: area || undefined }).then(setRows, () => setRows([]));
  }, [tab, area]);

  return (
    <div className="animate-fade">
      <h1 className="h-page">{t("Citizen reports")}</h1>
      <p className="subtle mt-1">{t("Sent in by the public from their phones. The most you can do is send the owner a warning: these never become challans.")}</p>
      <div className="seg mt-5 inline-flex">
        {TABS.map((x) => (
          <button key={x.label} aria-pressed={tab === x.key} onClick={() => setTab(x.key)} className="filter-chip">{t(x.label)}</button>
        ))}
      </div>
      <div className="card mt-4 overflow-hidden p-0">
        <table className="w-full text-sm2">
          <thead>
            <tr className="text-left text-xs2 text-muted" style={{ borderBottom: "1px solid var(--border)" }}>
              {["Reference", "Violation", "Where", "Seen (IST)", "Plate", "Media", "Status"].map((h) => (
                <th key={h} className="px-4 py-2.5 font-medium">{t(h)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows?.map((r) => (
              <tr key={r.id} style={{ borderBottom: "1px solid var(--border)" }}>
                <td className="px-4 py-2.5"><Link href={`/reports/${r.id}`} className="mono font-medium" style={{ color: "var(--accent)" }}>{r.reference}</Link></td>
                <td className="px-4 py-2.5">{t(VIOLATION_LABEL[r.violation] ?? r.violation)}</td>
                <td className="px-4 py-2.5">{r.place}</td>
                <td className="px-4 py-2.5 tabular-nums">{when(r.observed_at, lang)}</td>
                <td className="mono px-4 py-2.5">{r.plate ?? <span className="text-muted">—</span>}</td>
                <td className="px-4 py-2.5">{r.frames} {t(r.media_kind === "video" ? "video frames" : r.frames === 1 ? "photo" : "photos")}</td>
                <td className="px-4 py-2.5"><span className={BADGE[r.status]}>{t(REPORT_STATUS[r.status] ?? r.status)}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows && rows.length === 0 && <p className="px-4 py-10 text-center subtle">{t("No reports here.")}</p>}
      </div>
    </div>
  );
}
