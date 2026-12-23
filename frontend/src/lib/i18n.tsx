"use client";

/**
 * English or Hindi on the officer screens. Each officer picks a language on their own
 * device (kept in this browser only, nothing sent to the server). Text is written in
 * English and looked up in HI; anything not translated yet stays in English, so a
 * missing entry never blanks a screen. `npm run check:hi` lists the missing ones.
 */

import { useCallback, useEffect, useSyncExternalStore } from "react";
import { HI } from "@/lib/hi";

export type Lang = "en" | "hi";
const KEY = "lang";
const listeners = new Set<() => void>();

/** The language this browser chose, outside React (for messages made in lib/api.ts). */
export function currentLang(): Lang {
  return read();
}

function read(): Lang {
  if (typeof window === "undefined") return "en";
  return localStorage.getItem(KEY) === "hi" ? "hi" : "en";
}

export function setLang(l: Lang) {
  localStorage.setItem(KEY, l);
  document.documentElement.lang = l;
  listeners.forEach((f) => f());
}

function subscribe(f: () => void) {
  listeners.add(f);
  const onStorage = (e: StorageEvent) => e.key === KEY && f();
  window.addEventListener("storage", onStorage);
  return () => { listeners.delete(f); window.removeEventListener("storage", onStorage); };
}

export function useLang(): Lang {
  return useSyncExternalStore(subscribe, read, () => "en");
}

/** Translate one English string. `{name}` placeholders are filled from `vars` in either language. */
export function translate(lang: Lang, en: string, vars?: Record<string, string | number>): string {
  let s = lang === "hi" ? HI[en] ?? en : en;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(String(v));
  return s;
}

export function useT() {
  const lang = useLang();
  return useCallback((en: string, vars?: Record<string, string | number>) => translate(lang, en, vars), [lang]);
}

/** The switch, shown in the sidebar and on the field screen. */
export function LangSwitch({ className = "", style }: { className?: string; style?: React.CSSProperties }) {
  const lang = useLang();
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  return (
    <div className={`inline-flex overflow-hidden rounded-md text-xs2 ${className}`} style={{ border: "1px solid currentColor", ...style }} role="group" aria-label="Language / भाषा">
      {(["en", "hi"] as const).map((l) => (
        <button key={l} onClick={() => setLang(l)} aria-pressed={lang === l} lang={l}
          className="px-2 py-0.5" style={{ background: lang === l ? "currentColor" : undefined }}>
          <span style={{ color: lang === l ? "var(--sidebar, #111)" : undefined }}>{l === "en" ? "English" : "हिन्दी"}</span>
        </button>
      ))}
    </div>
  );
}
