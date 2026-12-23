"use client";

import { Activity, BarChart3, BookOpen, CircleHelp, Gavel, Inbox, KeyRound, ListChecks, LogOut, MapPinned, Navigation, Settings, Shuffle, Truck, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { Mark } from "@/components/Logo";
import { PRODUCT_NAME, ROLE_NAME, adminApi, api, can, type Area, type Officer } from "@/lib/api";
import { LangSwitch, useT } from "@/lib/i18n";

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
  { href: "/health", label: "Camera health", icon: Activity, perm: "patrol:read" },
  { href: "/fleet", label: "Vehicles and cameras", icon: Truck, perm: "patrol:read" },
  { href: "/duty", label: "On duty", icon: Navigation, perm: "field:duty" },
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
  const t = useT();

  useEffect(() => {
    api
      .me()
      .then(async (o) => {
        setOfficer(o);
        if (o.must_change_password || o.must_set_up_two_step) {
          if (path !== "/account") router.replace("/account");
          return;
        }
        // Field staff have one screen; sign-in sends everyone to cases, which they cannot see.
        if (!can(o, "case:read") && can(o, "field:duty") && path !== "/duty" && path !== "/account") {
          router.replace("/duty");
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

  async function signOut(idle = false) {
    await api.logout().catch(() => {});
    sessionStorage.clear();
    router.replace(idle ? `/login?why=idle&next=${encodeURIComponent(path)}` : "/login");
  }

  if (!officer) return <div className="min-h-screen" />;
  const idleBanner = <IdleWatch onSignOut={() => signOut(true)} />;

  // Field staff: a phone in a vehicle, nobody touching it for hours. They can see no
  // cases or personal details, so the screen is not signed out for being left alone;
  // the server still ends the session if the phone stops sending.
  if (!can(officer, "case:read") && can(officer, "field:duty")) {
    return (
      <OfficerContext.Provider value={{ officer, areas, area, setArea }}>
        <div className="min-h-screen px-4 py-4">
          <header className="mx-auto mb-5 flex max-w-md items-center justify-between">
            <span className="flex items-center gap-2"><Mark size={26} />
              <span style={{ fontFamily: "var(--font-display)", fontWeight: 700 }}>{PRODUCT_NAME}</span></span>
            <span className="text-right text-xs2 text-muted">
              {officer.full_name} · {officer.badge_no}
              <HelpButton role={officer.role} inline />
              <button onClick={() => signOut()} className="ml-3 underline">{t("Sign out")}</button>
              <LangSwitch className="ml-3 align-middle" />
            </span>
          </header>
          <main className="mx-auto max-w-md">{children}</main>
        </div>
      </OfficerContext.Provider>
    );
  }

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
              <MapPinned size={12} /> {t("Your area")}
            </div>
            <div className="mt-0.5 text-sm2 font-medium">{own?.name ?? officer.jurisdiction_path}</div>
            {narrower.length > 0 && (
              <select
                aria-label={t("Show cases from")}
                className="mt-2 w-full rounded-md px-2 py-1.5 text-sm2"
                style={{ background: "var(--sidebar)", color: "var(--sidebar-fg)", border: "1px solid var(--sidebar-border)" }}
                value={area}
                onChange={(e) => setArea(e.target.value)}
              >
                <option value="">{t("All of {area}", { area: own?.name ?? t("my area") })}</option>
                {narrower.map((a) => (
                  <option key={a.path} value={a.path}>
                    {t(LEVEL[a.level] ?? a.level)}: {a.name}
                  </option>
                ))}
              </select>
            )}
          </div>

          <nav className="mt-4 flex flex-col gap-0.5 px-3">
            {NAV.filter((n) => !officer.must_change_password && !officer.must_set_up_two_step && (can(officer, n.perm) || (n.perm === "officer:read" && can(officer, "integration:write")))).map(({ href, label, icon: Icon }) => {
              const on = path.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  className="flex items-center gap-2.5 rounded-md px-3 py-2 text-sm2"
                  style={{ background: on ? "var(--sidebar-active)" : undefined, color: on ? "var(--sidebar-accent)" : "var(--sidebar-fg)" }}
                >
                  <Icon size={16} /> {t(label)}
                </Link>
              );
            })}
          </nav>

          <div className="mt-auto px-5 py-4 text-xs2" style={{ borderTop: "1px solid var(--sidebar-border)" }}>
            <div className="font-medium" style={{ color: "var(--sidebar-fg)" }}>{officer.full_name}</div>
            <div style={{ color: "var(--sidebar-muted)" }}>
              {officer.designation} · {officer.badge_no}
            </div>
            <div style={{ color: "var(--sidebar-muted)" }}>{t(ROLE_NAME[officer.role] ?? officer.role)}</div>
            <Link href="/account" className="mt-3 flex items-center gap-1.5" style={{ color: "var(--sidebar-muted)" }}>
              <KeyRound size={13} /> {t("Password")}
            </Link>
            <a href={guideFor(officer.role)} target="_blank" rel="noopener" className="mt-1.5 flex items-center gap-1.5" style={{ color: "var(--sidebar-muted)" }}>
              <BookOpen size={13} /> {t("Guide")}
            </a>
            <button onClick={() => signOut()} className="mt-1.5 flex items-center gap-1.5" style={{ color: "var(--sidebar-muted)" }}>
              <LogOut size={13} /> {t("Sign out")}
            </button>
            <LangSwitch className="mt-3" style={{ color: "var(--sidebar-muted)" }} />
          </div>
        </aside>
        <main className="relative min-w-0 flex-1 px-8 py-7">
            <HelpButton role={officer.role} />
            {can(officer, "patrol:read") && !officer.must_set_up_two_step && path !== "/health" && <SilentAlert />}
            {children}
            {idleBanner}</main>
      </div>
    </OfficerContext.Provider>
  );
}


/**
 * Signs out a screen nobody is using. The server also ends a session after the same
 * time without requests; this warns a minute before, so work in progress is not lost.
 */
function IdleWatch({ onSignOut }: { onSignOut: () => void }) {
  const [minutes, setMinutes] = useState(15);
  const [left, setLeft] = useState<number | null>(null);
  const tr = useT();
  const out = useRef(onSignOut);
  out.current = onSignOut;
  useEffect(() => {
    api.authConfig().then((c) => setMinutes(c.idle_minutes), () => {});
  }, []);
  useEffect(() => {
    let last = Date.now();
    let lastPing = Date.now();
    const touch = () => {
      last = Date.now();
      setLeft(null);
      // Activity on a page that makes no requests (reading evidence) still keeps the session alive.
      if (Date.now() - lastPing > 4 * 60_000) { lastPing = Date.now(); api.me().catch(() => {}); }
    };
    const events = ["pointerdown", "keydown", "wheel", "touchstart"] as const;
    events.forEach((e) => window.addEventListener(e, touch, { passive: true }));
    const t = setInterval(() => {
      const remaining = minutes * 60 - (Date.now() - last) / 1000;
      if (remaining <= 0) out.current();
      else setLeft(remaining <= 60 ? Math.ceil(remaining) : null);
    }, 1000);
    return () => { clearInterval(t); events.forEach((e) => window.removeEventListener(e, touch)); };
  }, [minutes]);
  if (left == null) return null;
  return (
    <div role="alertdialog" aria-live="assertive" className="card fixed bottom-6 left-1/2 z-50 -translate-x-1/2 p-4 shadow-lg" style={{ borderColor: "var(--warning)" }}>
      <p className="font-medium">{tr("You will be signed out in {n} seconds", { n: left })}</p>
      <p className="text-sm2 text-muted">{tr("The screen has not been used for a while. Unsaved work on this page would be lost.")}</p>
      <button className="btn-primary mt-2" onClick={() => api.me().catch(() => {})}>{tr("Stay signed in")}</button>
    </div>
  );
}


/** Supervisors see at once when a camera in their area stops reporting. */
function SilentAlert() {
  const [silent, setSilent] = useState<string[]>([]);
  const tr = useT();
  useEffect(() => {
    const load = () => adminApi.cameraHealth().then((r) => setSilent(r.filter((c) => c.state === "silent").map((c) => c.name)), () => {});
    load();
    const t = setInterval(load, 60_000);
    return () => clearInterval(t);
  }, []);
  if (!silent.length) return null;
  return (
    <Link href="/health" className="mb-5 mr-12 flex items-center gap-2 rounded px-3 py-2 text-sm2"
      style={{ background: "var(--danger-soft)", color: "var(--danger)" }} role="alert">
      <TriangleAlert size={15} />
      {silent.length === 1 ? tr("{name} has stopped reporting.", { name: silent[0] }) : tr("{n} cameras have stopped reporting.", { n: silent.length })} {tr("Open camera health.")}
    </Link>
  );
}

/** The printable guide for the officer's role (app/guide). */
/** The guide section for the screen in front of the officer (guide/*: Part id). */
export function helpFor(role: string, path: string, search: string): string {
  if (role === "field" || path.startsWith("/duty")) return "/guide/field#start";
  if (path.startsWith("/admin")) {
    const tab = new URLSearchParams(search).get("tab") ?? "officers";
    const part = { officers: "officers", cameras: "cameras", outbox: "nic", audit: "nic" }[tab] ?? "rules";
    return `/guide/admin#${part}`;
  }
  if (path.startsWith("/fleet") || path.startsWith("/health")) return "/guide/admin#cameras";
  if (path.startsWith("/reports") || path.startsWith("/appeals")) return "/guide/reviewer#reports";
  if (/^\/cases\/[^/]+/.test(path)) return "/guide/reviewer#plate";
  if (path.startsWith("/cases")) return "/guide/reviewer#open";
  if (path.startsWith("/account")) return "/guide/reviewer#sign-in";
  return guideFor(role);
}

/** "?" on every screen: opens the guide, in a new tab, at this screen's section. */
function HelpButton({ role, inline = false }: { role: string; inline?: boolean }) {
  const t = useT();
  const open = () => window.open(helpFor(role, window.location.pathname, window.location.search), "_blank", "noopener");
  return (
    <button type="button" onClick={open} title={t("Help for this screen")} aria-label={t("Help for this screen")}
      className={inline ? "ml-3 inline-flex items-center gap-1 align-middle underline" :
        "absolute right-6 top-5 z-10 flex h-9 w-9 items-center justify-center rounded-full"}
      style={inline ? undefined : { background: "var(--surface)", border: "1px solid var(--border)", color: "var(--muted)", boxShadow: "0 1px 3px rgba(0,0,0,.08)" }}>
      <CircleHelp size={inline ? 14 : 18} />
      {inline && t("Help")}
    </button>
  );
}

function guideFor(role: string): string {
  if (role === "admin" || role === "state_admin") return "/guide/admin";
  if (role === "field") return "/guide/field";
  return "/guide/reviewer";
}
