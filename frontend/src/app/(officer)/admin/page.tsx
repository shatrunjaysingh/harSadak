"use client";

import { Cable, Cctv, FileClock, MapPinned, Send, SlidersHorizontal, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { useOfficer } from "@/components/OfficerShell";
import { can } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { AreasTab, AuditTab, CamerasTab, ConnectionsTab, OfficersTab, OutboxTab, RulesTab } from "./tabs";

type Tab = "officers" | "cameras" | "connections" | "rules" | "areas" | "outbox" | "audit";

/** Administration, the Indicus /admin layout: one page, a tab per job, each tab shown
 *  to the people whose permission it needs. The server checks the same permissions. */
export default function AdminPage() {
  const { officer } = useOfficer();
  const t = useT();
  const TABS: { id: Tab; label: string; icon: typeof Users; allowed: boolean }[] = [
    { id: "officers", label: "Officers and roles", icon: Users, allowed: can(officer, "officer:read") },
    { id: "cameras", label: "Cameras and locations", icon: Cctv, allowed: can(officer, "camera:write") },
    { id: "connections", label: "Government connections", icon: Cable, allowed: can(officer, "integration:write") },
    { id: "rules", label: "Rules and modules", icon: SlidersHorizontal, allowed: can(officer, "feature:write") },
    { id: "areas", label: "Pilot and control areas", icon: MapPinned, allowed: can(officer, "feature:write") },
    { id: "outbox", label: "Outgoing messages", icon: Send, allowed: can(officer, "integration:write") },
    { id: "audit", label: "Audit log", icon: FileClock, allowed: can(officer, "audit:read") },
  ];
  const allowed = TABS.filter((x) => x.allowed);
  const [tab, setTab] = useState<Tab>(allowed[0]?.id ?? "officers");
  useEffect(() => {
    const wanted = new URLSearchParams(window.location.search).get("tab") as Tab | null;
    if (wanted && allowed.some((x) => x.id === wanted)) setTab(wanted);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="animate-fade max-w-6xl">
      <h1 className="h-page">{t("Administration")}</h1>
      <p className="subtle mt-1">{t("Everything here is limited to your area and recorded in the audit log.")}</p>
      <div className="mt-5 flex flex-wrap gap-1 border-b" style={{ borderColor: "var(--border)" }}>
        {allowed.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => {
              setTab(id);
              // Kept in the address, so a reload, a shared link and the help button know the tab.
              window.history.replaceState(null, "", `?tab=${id}`);
            }}
            className="flex items-center gap-1.5 px-3 py-2 text-sm2"
            style={{ borderBottom: `2px solid ${tab === id ? "var(--accent)" : "transparent"}`, color: tab === id ? "var(--fg)" : "var(--muted)", marginBottom: -1 }}
          >
            <Icon size={15} /> {t(label)}
          </button>
        ))}
      </div>
      <div className="mt-5">
        {tab === "officers" && <OfficersTab />}
        {tab === "cameras" && <CamerasTab />}
        {tab === "connections" && <ConnectionsTab />}
        {tab === "rules" && <RulesTab />}
        {tab === "areas" && <AreasTab />}
        {tab === "outbox" && <OutboxTab />}
        {tab === "audit" && <AuditTab />}
      </div>
    </div>
  );
}
