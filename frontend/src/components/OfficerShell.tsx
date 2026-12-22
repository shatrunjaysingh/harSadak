"use client";

import { BarChart3, Gavel, Inbox, KeyRound, ListChecks, LogOut, MapPinned, Settings, Shuffle } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";
import { Mark } from "@/components/Logo";
import { PRODUCT_NAME, ROLE_NAME, api, can, type Area, type Officer } from "@/lib/api";

type Ctx = { officer: Officer; areas: Area[]; area: string; setArea: (a: string) => void };
const OfficerContext = createContext<Ctx | null>(null);
export const useOfficer = () => useContext(OfficerContext)!;

// Shown by permission, never by role name: the Indicus pattern. The server enforces
// the same permissions; hiding a link is only so nobody is offered a closed door.
const NAV = [
  { href: "/cases", label: "Camera cases", icon: ListChecks, perm: "case:read" },
  { href: "/reports", label: "Citizen reports", icon: Inbox, perm: "report:read" },
  { href: "/appeals", label: "Appeals", icon: Gavel, perm: "case:read" },
  { href: "/patrol", label: "Patrol plan", icon: Shuffle, perm: "patrol:read" },
  { href: "/results", label: "Results", icon: BarChart3, perm: "results:read" },
  { href: "/admin", label: "Administration", icon: Settings, perm: "officer:read" },
];

const LEVEL: Record<string, string> = { state: "State", district: "District", zone: "Zone" };

/**
 * The signed-in frame: the Indicus ink sidebar, with the officer's area and a
 * narrowing filter. The filter only ever narrows inside the officer's own area; the
 * server enforces that, this only offers the choices the server returned.
 */
export function OfficerShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [officer, setOfficer] = useState<Officer | null>(null);
  const [areas, setAreas] = useState<Area[]>([]);
  const [area, setAreaState] = useState("");

  useEffect(() => {
    api
      .me()
      .then(async (o) => {
        setOfficer(o);
        if (o.must_change_password) {
          if (path !== "/account") router.replace("/account");
          return;
        }
        setAreas(await api.areas());
        // The filter is kept for this tab only, and holds an area code, nothing personal.
        setAreaState(sessionStorage.getItem("area") ?? "");
      })
      .catch(() => router.replace(`/login?next=${encodeURIComponent(path)}`));
  }, [router, path]);

  function setArea(a: string) {
    setAreaState(a);
    if (a) sessionStorage.setItem("area", a);
    else sessionStorage.removeItem("area");
  }

  async function signOut() {
    await api.logout().catch(() => {});
    sessionStorage.clear();
    router.replace("/login");
  }

  if (!officer) return <div className="min-h-screen" />;

  const own = areas.find((a) => a.path === officer.jurisdiction_path);
  const narrower = areas.filter((a) => a.path !== officer.jurisdiction_path);

  return (
    <OfficerContext.Provider value={{ officer, areas, area, setArea }}>
      <div className="flex min-h-screen">
        <aside
          className="sticky top-0 flex h-screen w-60 shrink-0 flex-col"
          style={{ background: "var(--sidebar)", color: "var(--sidebar-fg)", borderRight: "1px solid var(--sidebar-border)" }}
        >
          <div className="flex items-center gap-2.5 px-5 py-5">
            <Mark size={30} />
            <span style={{ fontFamily: "var(--font-display)", fontWeight: 700, fontSize: 18 }}>{PRODUCT_NAME}</span>
          </div>

          <div className="mx-3 rounded-lg p-3" style={{ background: "var(--sidebar-raised)", border: "1px solid var(--sidebar-border)" }}>
            <div className="flex items-center gap-1.5 text-xs2" style={{ color: "var(--sidebar-muted)" }}>
              <MapPinned size={12} /> Your area
            </div>
            <div className="mt-0.5 text-sm2 font-medium">{own?.name ?? officer.jurisdiction_path}</div>
            {narrower.length > 0 && (
              <select
                aria-label="Show cases from"
                className="mt-2 w-full rounded-md px-2 py-1.5 text-sm2"
                style={{ background: "var(--sidebar)", color: "var(--sidebar-fg)", border: "1px solid var(--sidebar-border)" }}
                value={area}
                onChange={(e) => setArea(e.target.value)}
              >
                <option value="">All of {own?.name ?? "my area"}</option>
                {narrower.map((a) => (
                  <option key={a.path} value={a.path}>
                    {LEVEL[a.level]}: {a.name}
                  </option>
                ))}
              </select>
            )}
          </div>

          <nav className="mt-4 flex flex-col gap-0.5 px-3">
            {NAV.filter((n) => !officer.must_change_password && (can(officer, n.perm) || (n.perm === "officer:read" && can(officer, "integration:write")))).map(({ href, label, icon: Icon }) => {
              const on = path.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  className="flex items-center gap-2.5 rounded-md px-3 py-2 text-sm2"
                  style={{ background: on ? "var(--sidebar-active)" : undefined, color: on ? "var(--sidebar-accent)" : "var(--sidebar-fg)" }}
                >
                  <Icon size={16} /> {label}
                </Link>
              );
            })}
          </nav>

          <div className="mt-auto px-5 py-4 text-xs2" style={{ borderTop: "1px solid var(--sidebar-border)" }}>
            <div className="font-medium" style={{ color: "var(--sidebar-fg)" }}>{officer.full_name}</div>
            <div style={{ color: "var(--sidebar-muted)" }}>
              {officer.designation} · {officer.badge_no}
            </div>
            <div style={{ color: "var(--sidebar-muted)" }}>{ROLE_NAME[officer.role] ?? officer.role}</div>
            <Link href="/account" className="mt-3 flex items-center gap-1.5" style={{ color: "var(--sidebar-muted)" }}>
              <KeyRound size={13} /> Password
            </Link>
            <button onClick={signOut} className="mt-1.5 flex items-center gap-1.5" style={{ color: "var(--sidebar-muted)" }}>
              <LogOut size={13} /> Sign out
            </button>
          </div>
        </aside>
        <main className="min-w-0 flex-1 px-8 py-7">{children}</main>
      </div>
    </OfficerContext.Provider>
  );
}
